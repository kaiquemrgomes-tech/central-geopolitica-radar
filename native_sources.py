"""First-party public feeds for evidence, not new Telegram publishers."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import json
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

from feeds import Article, digest, fetch, norm

DAY = 86400
BRT = timezone(timedelta(hours=-3))
COPOM_API = 'https://www.bcb.gov.br/api/servico/sitebcb/copom/comunicados?quantidade=5'
NATIVE = {
    'native_camara': ('https://www.camara.leg.br/noticias/rss/ultimas-noticias', 'www.camara.leg.br', r'/noticias/\d+-[^/]+/?', 'camara', 'Agência Câmara'),
    'native_globo_politica': ('https://g1.globo.com/rss/g1/politica/', 'g1.globo.com', r'/(?:politica|economia)/noticia/[^/]+/.+\.ghtml', 'globo', 'g1'),
    'native_globo_economia': ('https://g1.globo.com/rss/g1/economia/', 'g1.globo.com', r'/economia/(?:[^/]+/)?noticia/[^/]+/.+\.ghtml', 'globo', 'g1'),
    'native_globo_mundo': ('https://g1.globo.com/rss/g1/mundo/', 'g1.globo.com', r'/mundo/noticia/[^/]+/.+\.ghtml', 'globo', 'g1'),
    'native_aj': ('https://www.aljazeera.com/xml/rss/all.xml', 'www.aljazeera.com', r'/news/\d{4}/\d{1,2}/\d{1,2}/[^/]+/?', 'aj', 'Al Jazeera'),
}
WIRE = re.compile(r'\b(reuters|afp|associated press|agencia efe|agencia estado|via ap)\b')

class LeadHTML(HTMLParser):
    """Extract prose only; ignore links, image captions and nested markup."""
    def __init__(self, paragraphs_only):
        super().__init__()
        self.paragraphs_only = paragraphs_only
        self.paragraph = False
        self.skip = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip = True
        if tag == 'p':
            self.paragraph = True

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip = False
        if tag == 'p':
            self.paragraph = False
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip and (self.paragraph or not self.paragraphs_only):
            self.parts.append(data)

def native_url(feed, url):
    try:
        p = urlsplit(url)
        if p.scheme != 'https' or p.username or p.password or p.port not in (None, 443) or p.query or p.fragment:
            return False
        if feed == 'native_bcb':
            return p.hostname == 'www.bcb.gov.br' and p.path == '/controleinflacao/comunicadoscopom/cronologicos'
        _, host, path, _, _ = NATIVE[feed]
        return p.hostname == host and bool(re.fullmatch(path, p.path))
    except (ValueError, KeyError, TypeError):
        return False

def parse_native(raw, feed, now):
    if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValueError('DTD não aceito')
    _, _, _, group, label = NATIVE[feed]
    channel = ElementTree.fromstring(raw).find('channel')
    if channel is None:
        raise ValueError('RSS inválido')
    articles = []
    for item in channel.findall('item')[:60]:
        url = (item.findtext('link') or '').strip()
        title = ' '.join((item.findtext('title') or '').split())
        if not title or not native_url(feed, url):
            continue
        try:
            published = parsedate_to_datetime(item.findtext('pubDate'))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)  # RSS -0000 denotes UTC
            stamp = int(published.timestamp())
        except (ValueError, TypeError, OverflowError, AttributeError):
            continue
        if not now-DAY <= stamp <= now:
            continue
        paragraphs = feed == 'native_camara'
        element = '{http://purl.org/rss/1.0/modules/content/}encoded' if paragraphs else 'description'
        parser = LeadHTML(paragraphs)
        parser.feed((item.findtext(element) or '')[:14000])
        lead = ''.join(parser.parts).strip()[:1400]
        if not lead or WIRE.search(norm(title + ' ' + lead)):
            continue
        articles.append(Article(digest(url), feed, title[:350], group, label, url, stamp, lead=lead))
    return articles

def parse_copom(raw, now):
    records = json.loads(raw)['conteudo']
    if not isinstance(records, list):
        raise ValueError('Comunicados inválidos')
    result = []
    for row in records[:5]:
        try:
            meeting = row['nro_reuniao']
            if type(meeting) is not int or not 1 <= meeting <= 1000:
                continue
            dt = datetime.strptime(row['dataReferencia'], '%Y-%m-%d').replace(tzinfo=BRT)
            event = int(dt.timestamp())
            if not now-DAY <= event <= now:
                continue
            text = row['titulo'].split(' - ', 1)[-1]
            if not re.match(r'^Copom (?:reduz|eleva|aumenta) a taxa Selic para ', text):
                continue
            result.append(Article(digest(f'bcb-copom:{meeting}'), 'native_bcb', text, 'bcb',
                                  'Banco Central', 'https://www.bcb.gov.br/controleinflacao/comunicadoscopom/cronologicos',
                                  now, stated_event=event))
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return result

def collect_native(now):
    targets = [('native_bcb', COPOM_API), *((key, row[0]) for key,row in NATIVE.items())]
    def one(job):
        feed, url = job
        try:
            body = fetch(url)
            return feed, parse_copom(body, now) if feed == 'native_bcb' else parse_native(body, feed, now)
        except Exception:
            print(f'Fonte direta indisponível: {feed}.')
            return feed,None
    # Limit concurrent requests; providers can throttle burst traffic.
    with ThreadPoolExecutor(max_workers=2) as pool:
        return dict(pool.map(one, targets))
