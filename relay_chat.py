"""Relay a single approved-in-chat news item; no arbitrary code from the queue."""
from datetime import datetime
from html import unescape
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from zoneinfo import ZoneInfo

from bot import NoRedirect, Telegram

QUEUE_PATH = re.compile(r'editorial/chat-telegram/\d{8}T\d{4}Z\.json')
MEDIA_HOSTS = {
    'www.whitehouse.gov', 'media.defense.gov', 'media.dvidshub.net',
    'd1ldvf68ux039x.cloudfront.net', 'd34w7g4gy10iej.cloudfront.net',
}


def added_queue_file():
    before = os.environ.get('BEFORE', '')
    if not re.fullmatch(r'[a-f0-9]{40}', before):
        raise ValueError('Referência de origem inválida.')
    changed = subprocess.check_output(
        ['git', 'diff', '--name-status', '--no-renames', before, 'HEAD', '--', 'editorial/chat-telegram/'],
        text=True,
    ).splitlines()
    if len(changed) != 1 or not changed[0].startswith('A\t'):
        raise ValueError('A execução exige exatamente uma notícia nova.')
    name = changed[0][2:]
    if not QUEUE_PATH.fullmatch(name):
        raise ValueError('Identificador de notícia inválido.')
    path = Path(name)
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 8192:
        raise ValueError('Arquivo de notícia inválido.')
    return path


def validated(data):
    if not isinstance(data, dict) or set(data) - {'html','chat_confirmed','reply_to','media'}:
        raise ValueError('Notícia inválida.')
    identifier = data.get('chat_confirmed')
    if identifier is not True:
        raise ValueError('Sem comprovante de entrega no chat.')
    body = data.get('html')
    if not isinstance(body, str) or '\r' in body or not re.match(r'^[\U0001F1E6-\U0001F1FF]{2}',body):
        raise ValueError('Formato de notícia inválido.')
    links = re.findall(r'<a href="([^"<>]+)">', body)
    if len(links) > 1 or any(urlsplit(unescape(url)).scheme != 'https' or not urlsplit(unescape(url)).netloc for url in links):
        raise ValueError('Link inválido.')
    visible = re.sub(r'</?(?:b|a)>|<a href="[^"<>]+">', '', body)
    if '<' in visible or '>' in visible or len(unescape(visible).encode('utf-16-le'))//2 > (1000 if data.get('media') else 4000):
        raise ValueError('Texto fora do formato.')
    reply = data.get('reply_to')
    if reply is not None and (type(reply) is not int or reply < 1):
        raise ValueError('Referência de resposta inválida.')
    return body, reply


def media_attachment(media, tmp):
    if not isinstance(media, dict):
        return None
    kind, url = media.get('kind'), media.get('url')
    if kind not in ('photo','video') or not isinstance(url,str):
        return None
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname not in MEDIA_HOSTS or p.username or p.password or p.port not in (443,None):
        return None
    limit = 9_500_000 if kind == 'photo' else 49_000_000
    try:
        with build_opener(NoRedirect).open(Request(url,headers={'User-Agent':'CentralGeopolitica/1.0'}), timeout=20) as stream:
            content = stream.read(limit+1)
    except (OSError, URLError, ValueError):
        return None
    if len(content) > limit or (kind == 'photo' and not content.startswith(b'\xff\xd8\xff')) or (kind == 'video' and content[4:8] != b'ftyp'):
        return None
    target = Path(tmp) / ('original.jpg' if kind == 'photo' else 'original.mp4')
    target.write_bytes(content)
    return kind,target


def publication_open(now):
    local = now.astimezone(ZoneInfo('America/Sao_Paulo'))
    minutes = local.hour * 60 + local.minute
    return 8 * 60 + 1 <= minutes < 23 * 60


def main():
    data = json.loads(added_queue_file().read_text(encoding='utf-8'))
    body, reply = validated(data)
    with TemporaryDirectory() as tmp:
        media = media_attachment(data.get('media'), tmp)
        if not publication_open(datetime.now(ZoneInfo('UTC'))):
            print('RELAY_SKIPPED=quiet_hours_brasilia')
            return
        mid = Telegram().publish(body,reply,media)
    if type(mid) is not int or mid < 1:
        raise ValueError('Sem confirmação do Telegram.')
    print('RELAY_MEDIA=' + (media[0] if media else 'none'))
    print(f'CHAT_TELEGRAM_ID={mid}')


if __name__ == '__main__':
    main()
