import os, time, sqlite3, logging
import requests
from detector import classify,normalize,facts,is_advertisement
logging.basicConfig(level=logging.INFO)
TOKEN=os.environ["HARP_BOT_TOKEN"]
DRY=os.getenv("HARP_DRY_RUN","true").lower()!="false"
SEM=os.getenv("HARP_SEMANTIC_DELETE","false").lower()=="true"
AD_TERMS=tuple(x.strip() for x in os.getenv("HARP_PROTECTED_AD_TERMS","").split(",") if x.strip())
db=sqlite3.connect(os.getenv("HARP_DB","harp.sqlite"))
db.executescript("""
CREATE TABLE IF NOT EXISTS posts(chat INTEGER,id INTEGER,stamp INTEGER,body TEXT,protected INTEGER,PRIMARY KEY(chat,id));
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY,value INTEGER);
CREATE TABLE IF NOT EXISTS audit(chat INTEGER,id INTEGER,original INTEGER,stamp INTEGER,outcome TEXT);
""")
def api(method,**kwargs):
    try:
        response=requests.post("https://api.telegram.org/bot"+TOKEN+"/"+method,json=kwargs,timeout=65).json()
        if response.get("ok"): return response["result"]
    except Exception: pass
    raise RuntimeError("Telegram API failure: "+method)
model=nli=None
def semantic(old,new):
    global model,nli
    if facts(old)!=facts(new): return False
    if model is None:
        from sentence_transformers import SentenceTransformer
        model=SentenceTransformer("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",device="cpu")
    v=model.encode([old,new],normalize_embeddings=True)
    score=float(v[0]@v[1])
    if score<.92: return False
    if nli is None:
        from transformers import pipeline
        nli=pipeline("text-classification",model="MoritzLaurer/mDeBERTa-v3-base-mnli-xnli",device=-1)
    def entail(a,b):
        return next(float(x["score"]) for x in nli({"text":a,"text_pair":b},top_k=None,truncation=False) if x["label"].lower()=="entailment")
    return classify(old,new,score,entail)
def handle(update,bot_id):
    m=update.get("channel_post") or update.get("edited_channel_post")
    if not m: return
    chat=m["chat"]["id"]; mid=m["message_id"]; stamp=m["date"]; body=m.get("text","")
    if m["chat"]["type"]!="channel" or time.time()-stamp>43200: return
    # Only text-only posts; preserve replies, media, and explicitly protected posts.
    protected=int(is_advertisement(m,AD_TERMS) or not body or any(k in m for k in ("reply_to_message","external_reply","media_group_id","photo","video","document","animation","audio","voice","link_preview_options")) or "#harp_proteger" in body.casefold())
    if update.get("edited_channel_post"):
        db.execute("INSERT OR REPLACE INTO posts VALUES(?,?,?,?,?)",(chat,mid,stamp,body,1)); return
    member=api("getChatMember",chat_id=chat,user_id=bot_id)
    if member.get("status")!="administrator" or not member.get("can_delete_messages"): return
    rows=db.execute("SELECT id,body FROM posts WHERE chat=? AND stamp BETWEEN ? AND ? AND id<? AND protected=0 ORDER BY id",(chat,stamp-43200,stamp,mid)).fetchall()
    if not protected:
        for original,old in rows:
            if is_advertisement({"text":old},AD_TERMS): continue
            if not (normalize(old)==normalize(body) or (SEM and semantic(old,body))): continue
            # Bot API cannot reliably re-fetch arbitrary posts or inspect every pinned post.
            # Require manual review for all candidates; no deletion without explicit opt-in.
            outcome="simulated"
            if not DRY:
                info=api("getChat",chat_id=chat)
                if info.get("pinned_message",{}).get("message_id")==mid: break
                api("deleteMessage",chat_id=chat,message_id=mid)
                outcome="deleted"
            db.execute("INSERT INTO audit VALUES(?,?,?,?,?)",(chat,mid,original,int(time.time()),outcome))
            logging.info("Candidate %s",outcome)
            if outcome=="deleted": return
            break
    db.execute("INSERT OR REPLACE INTO posts VALUES(?,?,?,?,?)",(chat,mid,stamp,body,protected))
def main():
    bot_id=api("getMe")["id"]
    row=db.execute("SELECT value FROM state WHERE key='offset'").fetchone()
    offset=row[0] if row else 0
    while True:
        try:
            updates=api("getUpdates",offset=offset,timeout=50,allowed_updates=["channel_post","edited_channel_post","my_chat_member"])
            for u in updates:
                try: handle(u,bot_id)
                except Exception: logging.warning("Update skipped safely")
                offset=u["update_id"]+1
                db.execute("INSERT OR REPLACE INTO state VALUES('offset',?)",(offset,))
                db.commit()
            db.execute("DELETE FROM posts WHERE stamp<?",(int(time.time())-43200,))
            db.execute("DELETE FROM audit WHERE stamp<?",(int(time.time())-2592000,))
            db.commit()
        except Exception:
            logging.warning("Polling failed; retrying")
            time.sleep(15)
if __name__=="__main__": main()
