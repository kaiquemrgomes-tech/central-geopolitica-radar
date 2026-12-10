"""Moderador de duplicatas do Telegram. Python 3.11+."""
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
import unicodedata
from collections import Counter

import requests
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
STOP = set("a o as os um uma uns umas de do da dos das em no na nos nas e ou com por para ao aos que se foi foram ser é são segundo informou afirmou disse sobre pelo pela pelos pelas nesta neste nesta nesta".split())
RISK = re.compile(r"\b(não|nunca|nega\w*|desment\w*|contest\w*|corrig\w*|retific\w*|atualiza\w*|confirm\w*|reivindic\w*|supost\w*|aleg\w*|preliminar\w*|possív\w*|prováv\w*|poderá|poderia|morre\w*|ferid\w*|retom\w*|recu\w*)\b", re.I)

def normalize(s):
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())

def words(s):
    return {w for w in re.findall(r"\b[^\W\d_]+\b", normalize(s)) if w not in STOP and len(w) > 2}

def numbers(s):
    return Counter(re.findall(r"[+-]?\d+(?:[.,:/-]\d+)*\s*%?", normalize(s)))

def risk_terms(s):
    return Counter(RISK.findall(normalize(s)))

def links(s):
    return set(re.findall(r"https?://\S+", s))

def semantic_safe(new, old):
    """Heurística conservadora, não uma garantia de equivalência factual."""
    a, b = words(new), words(old)
    if not a or not b or len(a) < 8 or len(b) < 8:
        return False
    return (numbers(new) == numbers(old) and risk_terms(new) == risk_terms(old)
            and links(new) == links(old)
            and len(a & b) / len(a | b) >= .85
            and not (a - b)  # qualquer termo relevante novo impede exclusão
            and len(normalize(new)) >= .8 * len(normalize(old)))

def fingerprint(s):
    return hashlib.sha256(normalize(s).encode()).hexdigest()

class TelegramError(RuntimeError):
    pass

class Telegram:
    def __init__(self, token):
        self.base = "https://api.telegram.org/bot" + token + "/"
        self.session = requests.Session()

    def call(self, method, **params):
        try:
            r = self.session.post(self.base + method, json=params, timeout=55)
            data = r.json()
        except (requests.RequestException, ValueError):
            # Nunca registrar a URL, que contém o token.
            raise TelegramError(method + ": falha de conexão/resposta") from None
        if not data.get("ok"):
            raise TelegramError(f"{method}: código {data.get('error_code', r.status_code)}")
        return data["result"]

class Moderator:
    def __init__(self):
        token = os.environ["BOT_TOKEN"].strip()
        self.target = os.environ["CHANNEL_ID"].strip()
        self.mode = os.getenv("MODE", "audit").lower()
        if self.mode not in {"audit", "exact", "semantic"}:
            raise ValueError("MODE precisa ser audit, exact ou semantic")
        self.days = int(os.getenv("HISTORY_DAYS", "7"))
        self.threshold = float(os.getenv("SIMILARITY_THRESHOLD", ".97"))
        if not (1 <= self.days <= 30 and .95 <= self.threshold <= 1):
            raise ValueError("Histórico ou limiar fora dos limites seguros")
        self.protected = {int(x) for x in os.getenv("PROTECTED_IDS", "").split(",") if x.strip()}
        self.log_chat = os.getenv("LOG_CHAT_ID", "").strip()
        self.api = Telegram(token)
        self.db = sqlite3.connect(os.getenv("DB_PATH", "moderator.sqlite3"))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS posts (
            chat INTEGER, id INTEGER, ts INTEGER, body TEXT, hash TEXT,
            vector TEXT, status TEXT, kind TEXT,
            PRIMARY KEY(chat,id));
        CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value INTEGER);
        """)
        self.db.commit()
        self.model = None
        self.me = self.api.call("getMe")
        chat = self.api.call("getChat", chat_id=self.target)
        if chat["type"] != "channel":
            raise ValueError("CHANNEL_ID precisa identificar um canal")
        self.chat = chat["id"]
        member = self.api.call("getChatMember", chat_id=self.chat, user_id=self.me["id"])
        if member["status"] not in {"administrator", "creator"}:
            raise ValueError("Adicione o bot como administrador do canal")
        if self.mode != "audit" and not (member["status"] == "creator" or member.get("can_delete_messages")):
            raise ValueError("Falta a permissão de excluir mensagens")
        if self.api.call("getWebhookInfo").get("url"):
            raise ValueError("Bot já usa webhook; utilize um token exclusivo para o moderador")
        logging.info("Canal %s; modo %s", self.chat, self.mode)

    def vector(self, text):
        if self.model is None:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(MODEL, device="cpu", trust_remote_code=False)
        # Divisão simples para evitar perder a parte final de notícias longas.
        import numpy as np
        tokens = text.split()
        chunks = [" ".join(tokens[i:i+60]) for i in range(0, len(tokens), 60)]
        v = np.asarray(self.model.encode(chunks, normalize_embeddings=True)).mean(axis=0)
        return (v / max(float(np.linalg.norm(v)), 1e-12)).tolist()

    def report(self, status, mid, old, score):
        msg = f"Moderador: {status}\nPublicação: {mid}\nOriginal: {old}\nSimilaridade: {score:.3f}"
        logging.info("%s", msg.replace("\n", " | "))
        if self.log_chat and self.log_chat != str(self.chat) and self.log_chat != self.target:
            try:
                self.api.call("sendMessage", chat_id=self.log_chat, text=msg)
            except TelegramError:
                logging.warning("Relatório privado não entregue")

    def process(self, msg, edited=False):
        if msg["chat"]["id"] != self.chat:
            return
        mid, ts = msg["message_id"], msg["date"]
        if msg.get("pinned_message"):
            self.protected.add(msg["pinned_message"]["message_id"])
            return
        raw = (msg.get("text") or msg.get("caption") or "").strip()
        if not raw:
            return
        # Álbum, respostas, encaminhamentos e posts com mídia nunca são autoexcluídos.
        kind = "text" if msg.get("text") and not any(msg.get(k) for k in
            ("media_group_id", "reply_to_message", "forward_origin", "external_reply", "link_preview_options")) else "protected"
        existing = self.db.execute("SELECT status,hash FROM posts WHERE chat=? AND id=?", (self.chat, mid)).fetchone()
        if existing and not edited:
            return
        h = fingerprint(raw)
        cutoff = int(time.time()) - self.days * 86400
        self.db.execute("DELETE FROM posts WHERE ts < ?", (cutoff,))
        rows = self.db.execute("""SELECT id,body,hash,vector,kind FROM posts
          WHERE chat=? AND id<? AND ts>=? AND status='kept' ORDER BY id DESC""",
          (self.chat, mid, cutoff)).fetchall()
        original, score, eligible = None, 0., False
        v = None
        if not edited and len(raw) >= 100:
            for oid, body, oh, ov, okind in rows:
                if h == oh:
                    original, score, eligible = oid, 1., kind == okind == "text"
                    break
            if original is None and rows and self.mode != "exact":
                import numpy as np
                v = self.vector(raw)
                for oid, body, oh, ov, okind in rows:
                    if not semantic_safe(raw, body):
                        continue
                    other = json.loads(ov) if ov else self.vector(body)
                    if not ov:
                        self.db.execute("UPDATE posts SET vector=? WHERE chat=? AND id=?",
                                        (json.dumps(other), self.chat, oid))
                    sim = float(np.dot(v, other))
                    if sim >= self.threshold and sim > score:
                        original, score, eligible = oid, sim, kind == okind == "text"
        status = "kept"
        if original is not None:
            delete = eligible and self.mode in {"exact", "semantic"} and mid not in self.protected
            if self.mode == "exact" and score != 1.:
                delete = False
            if time.time() - ts >= 47 * 3600:
                delete = False
            if delete:
                try:
                    # getChat expõe somente a fixação mais recente; PROTECTED_IDS cobre as demais conhecidas.
                    pinned = self.api.call("getChat", chat_id=self.chat).get("pinned_message") or {}
                    if pinned.get("message_id") != mid:
                        self.api.call("deleteMessage", chat_id=self.chat, message_id=mid)
                        status = "deleted"
                except TelegramError:
                    logging.warning("Exclusão não confirmada; publicação %s preservada no histórico", mid)
            self.report("excluída" if status == "deleted" else "possível duplicata (sem exclusão)", mid, original, score)
        self.db.execute("""INSERT OR REPLACE INTO posts(chat,id,ts,body,hash,vector,status,kind)
            VALUES(?,?,?,?,?,?,?,?)""", (self.chat, mid, ts, raw, h, json.dumps(v) if v else None, status, kind))
        self.db.commit()

    def run(self):
        row = self.db.execute("SELECT value FROM state WHERE key='offset'").fetchone()
        offset = row[0] if row else 0
        while True:
            try:
                updates = self.api.call("getUpdates", offset=offset, timeout=40,
                    allowed_updates=["channel_post", "edited_channel_post"])
                for upd in updates:
                    post = upd.get("channel_post") or upd.get("edited_channel_post")
                    if post:
                        self.process(post, "edited_channel_post" in upd)
                    offset = upd["update_id"] + 1
                    self.db.execute("INSERT OR REPLACE INTO state VALUES('offset',?)", (offset,))
                    self.db.commit()
            except Exception as exc:
                # Não incluir o conteúdo da exceção: bibliotecas podem expor credenciais.
                logging.error("Falha (%s); nova tentativa em 15s", type(exc).__name__)
                time.sleep(15)

if __name__ == "__main__":
    Moderator().run()
