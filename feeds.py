from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html.parser import HTMLParser
from urllib.parse import urlencode, urlsplit, urljoin
from urllib.request import Request, urlopen
from xml.etree import ElementTree
import re
import unicodedata

QUERIES = {
    'br': ('Brasil (STF OR Congresso OR Presidência OR dosimetria OR anistia OR impeachment OR golpe) when:1d', 'pt-BR', 'BR', 'BR:pt-419'),
    'pt': ('("ataque aéreo" OR mísseis OR invasão OR "ataque de drone" OR sirenes OR "defesa aérea" OR retaliação OR sanções OR cessar-fogo) when:1d', 'pt-BR', 'BR', 'BR:pt-419'),
    'en': ('(airstrike OR "missile strike" OR invasion OR "drone attack" OR "ballistic missiles" OR sirens OR "air defenses" OR retaliation OR sanctions OR ceasefire) when:1d', 'en-US', 'US', 'US:en'),
}
US_ATTACK_QUERIES = {
    'us_pt': ('("EUA atacaram" OR "ataque dos EUA" OR SOUTHCOM OR CENTCOM) when:1d', 'pt-BR', 'BR', 'BR:pt-419'),
    'us_en': ('("US struck" OR "US military strike" OR "US airstrike" OR SOUTHCOM OR CENTCOM) when:1d', 'en-US', 'US', 'US:en'),
}
NORMAL_QUERIES = {
    'global_pt': ('(sanções OR "acordo militar" OR "crise diplomática" OR bloqueio OR "minerais críticos" OR OTAN OR BRICS OR ONU OR "compra de armamentos" OR "disputa territorial") when:1d', 'pt-BR', 'BR', 'BR:pt-419'),
    'global_en': ('(sanctions OR coup OR "military agreement" OR "critical minerals" OR blockade OR NATO OR BRICS OR "UN Security Council" OR "arms deal" OR "trade agreement" OR "territorial dispute") when:1d', 'en-US', 'US', 'US:en'),
}
# Editoria nacional: restrições por seção onde o portal possui URL dedicada.
BRAZIL_SECTIONS = {
    'politica': (
        'noticias.uol.com.br/colunas', 'noticias.uol.com.br/politica',
        'g1.globo.com/politica', 'metropoles.com', 'cnnbrasil.com.br/politica',
        'gazetadopovo.com.br', 'cartacapital.com.br', 'piaui.folha.uol.com.br',
        'revistaoeste.com', 'camara.leg.br/noticias', 'senado.leg.br',
        'noticias.stf.jus.br', 'portal.stf.jus.br',
    ),
    'economia': (
        'bloomberglinea.com.br', 'forbes.com.br', 'exame.com',
        'seudinheiro.com', 'einvestidor.estadao.com.br', 'oglobo.globo.com/economia',
        'folha.uol.com.br/mercado', 'investnews.com.br', 'ipea.gov.br/portal/noticias',
        'gov.br/fazenda',
    ),
    'defesa': (
        'tecnodefesa.com.br', 'defesaaereanaval.com.br',
        'zona-militar.com/pt/category/paises-pt/brasil',
        'infodefensa.com/portada-brasil.php', 'infodefensa.com',
        'gov.br/defesa', 'gov.br/esg',
    ),
}
BRAZIL_TERMS = {
    'politica': '(Brasil OR Brasília OR STF OR Congresso OR governo OR Senado OR Câmara)',
    'economia': '(Brasil OR Selic OR IPCA OR PIB OR Tesouro OR dívida OR Fazenda OR tarifas)',
    'defesa': '(Brasil OR brasileiro OR FAB OR Marinha OR Exército OR Embraer OR ESG)',
}
BRAZIL_QUERIES = {
    f'br_{area}_{start//5}': (
        BRAZIL_TERMS[area]+' ('+' OR '.join('site:'+s for s in sites[start:start+5])+') when:1d',
        'pt-BR', 'BR', 'BR:pt-419',
    )
    for area, sites in BRAZIL_SECTIONS.items() for start in range(0,len(sites),5)
}
# Caiafa Master: descoberta nominal; não tratar reuploads de terceiros como originais.
BRAZIL_QUERIES['br_defesa_caiafa'] = ('"Caiafa Master" (Brasil OR defesa) when:1d','pt-BR','BR','BR:pt-419')

PUBLISHERS = {
 'axios.com':('axios','Axios'),
 'piaui.folha.uol.com.br':('piaui','Revista Piauí'),
 'einvestidor.estadao.com.br':('estadao','Estadão E-Investidor'),
 'metropoles.com':('metropoles','Metrópoles'), 'gazetadopovo.com.br':('gazeta','Gazeta do Povo'),
 'cartacapital.com.br':('carta','CartaCapital'), 'revistaoeste.com':('oeste','Revista Oeste'),
 'bloomberglinea.com.br':('bloomberg','Bloomberg Línea Brasil'), 'forbes.com.br':('forbes','Forbes Brasil'),
 'exame.com':('exame','Exame'), 'seudinheiro.com':('seu','Seu Dinheiro'),
 'investnews.com.br':('investnews','InvestNews'), 'ipea.gov.br':('ipea','Ipea'),
 'tecnodefesa.com.br':('td','Tecnologia & Defesa'), 'defesaaereanaval.com.br':('dan','Defesa Aérea & Naval'),
 'zona-militar.com':('zona','Zona Militar'), 'infodefensa.com':('info','Infodefensa'),

 'reuters.com':('reuters','Reuters'), 'apnews.com':('ap','Associated Press'), 'bbc.com':('bbc','BBC'),
 'bbc.co.uk':('bbc','BBC'), 'afp.com':('afp','AFP'), 'efe.com':('efe','EFE'),
 'aljazeera.com':('aj','Al Jazeera'), 'dw.com':('dw','DW'), 'france24.com':('f24','France 24'),
 'folha.uol.com.br':('folha','Folha de S.Paulo'), 'estadao.com.br':('estadao','Estadão'),
 'g1.globo.com':('globo','g1'), 'oglobo.globo.com':('globo','O Globo'),
 'agenciabrasil.ebc.com.br':('ebc','Agência Brasil'), 'cnnbrasil.com.br':('cnn','CNN Brasil'),
 'stf.jus.br':('stf','STF'), 'camara.leg.br':('camara','Câmara dos Deputados'),
 'senado.leg.br':('senado','Senado Federal'),
 'bloomberg.com':('bloomberg','Bloomberg'), 'cnn.com':('cnn','CNN International'),
 'tass.com':('tass','TASS'), 'ria.ru':('ria','RIA Novosti'), 'news.cn':('xinhua','Xinhua'),
 'xinhuanet.com':('xinhua','Xinhua'), 'globaltimes.cn':('globaltimes','Global Times'),
 'aa.com.tr':('anadolu','Anadolu'), 'timesofisrael.com':('toi','The Times of Israel'),
 'jpost.com':('jpost','The Jerusalem Post'), 'mehrnews.com':('mehr','Mehr News Agency'),
 'alarabiya.net':('alarabiya','Al Arabiya'), 'yna.co.kr':('yonhap','Yonhap'),
 'kyodonews.net':('kyodo','Kyodo News'), 'ukrinform.net':('ukrinform','Ukrinform'),
 'politico.com':('politico','Politico'), 'politico.eu':('politico','Politico'),
 'ft.com':('ft','Financial Times'), 'washingtonpost.com':('wp','The Washington Post'),
 'scmp.com':('scmp','South China Morning Post'), 'janes.com':('janes','Janes'),
 'twz.com':('twz','The War Zone'), 'navalnews.com':('navalnews','Naval News'),
 'defensenews.com':('dn','Defense News'), 'breakingdefense.com':('bd','Breaking Defense'),
 'armyrecognition.com':('ar','Army Recognition'), 'news.usni.org':('usni','USNI News'),
 'defenseone.com':('do','Defense One'), 'militarytimes.com':('dn','Military Times'),
 'theaviationist.com':('aviationist','The Aviationist'), 'noticias.uol.com.br':('uol','UOL'),
 'poder360.com.br':('poder360','Poder360'), 'uol.com.br':('uol','UOL'), 'gov.br':('govbr','Governo do Brasil'), 'planalto.gov.br':('planalto','Presidência da República'),
}

def norm(value):
    raw = unicodedata.normalize('NFKD', value.casefold())
    return re.sub(r'\s+', ' ', ''.join(c for c in raw if not unicodedata.combining(c))).strip()

def digest(value):
    return sha256(value.encode()).hexdigest()

def rss_url(spec):
    q, hl, gl, ceid = spec
    return 'https://news.google.com/rss/search?' + urlencode(dict(q=q,hl=hl,gl=gl,ceid=ceid))

def fetch(url):
    req = Request(url, headers={'User-Agent':'CentralGeopolitica/1.0','Accept':'application/rss+xml,text/html'})
    with urlopen(req,timeout=10) as response:
        data = response.read(2_000_001)
    if len(data)>2_000_000:
        raise ValueError('resposta grande demais')
    return data

@dataclass(frozen=True)
class Article:
    uid: str
    feed: str
    title: str
    group: str
    label: str
    url: str
    date: int
    lead: str = ''
    stated_event: int | None = None

def parse_rss(raw,feed):
    if b'<!DOCTYPE' in raw.upper():
        raise ValueError('DTD não aceito')
    channel = ElementTree.fromstring(raw).find('channel')
    if channel is None:
        raise ValueError('RSS inválido')
    out=[]
    for el in channel.findall('item'):
        url=(el.findtext('link') or '').strip()
        guid=(el.findtext('guid') or url).strip()
        if not guid: continue
        source=el.find('source')
        label=''.join(source.itertext()).strip() if source is not None else ''
        domain=urlsplit(source.get('url','')).hostname if source is not None else None
        group,name=next((row for host,row in PUBLISHERS.items() if domain and (domain==host or domain.endswith('.'+host))), ('',''))
        title=(el.findtext('title') or '').strip()
        if label and title.endswith(' - '+label):
            title=title[:-len(label)-3]
        if re.search(r'\b(reuters|afp|associated press|agencia efe)\b',norm(title)):
            group=''
        try:
            date=int(parsedate_to_datetime(el.findtext('pubDate')).timestamp())
        except (ValueError,TypeError,OverflowError):
            date=0
        parts=urlsplit(url)
        if parts.scheme!='https' or parts.netloc!='news.google.com' or not parts.path.startswith('/rss/articles/'):
            url=''
        out.append(Article(digest(guid),feed,title,group,name,url,date))
    return out

class Archive(HTMLParser):
    def __init__(self):
        super().__init__()
        self.path=None
        self.words=[]
        self.ids=set()
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            p=urlsplit(urljoin('https://sh1n.org/',dict(attrs).get('href') or ''))
            self.path=p.path if p.hostname=='sh1n.org' and re.fullmatch(r'/tweets/[\w/-]+',p.path) else None
            self.words=[]
    def handle_data(self,data):
        if self.path: self.words.append(data)
    def handle_endtag(self,tag):
        if tag!='a' or not self.path: return
        s=norm(' '.join(self.words))
        if re.search(r'\b(recap|roundup|retrospective|weekly summary|balanco retrospectivo)\b',s) and re.search(r'\b(missiles?|explosions?|air[- ]defen[sc]es?|fighter[- ]jets?|uavs?|launch\w*|sirens?|intercept\w*)\b',s):
            self.ids.add(digest('shin:'+self.path.rstrip('/')))
        self.path=None
        self.words=[]

def archive_ids(raw):
    p=Archive()
    p.feed(raw.decode('utf-8',errors='replace'))
    return p.ids

# Canal público usado só em revisão retrospectiva. Não extrair vídeo, texto
# ou dados de localização para o estado, os logs ou o canal de destino.
EXILENOVA_PUBLIC = 'https://t.me/s/exilenova_plus'
EXILE_POST = re.compile(r'<div\b[^>]*\bdata-post=["\x27]exilenova_plus/\d+["\x27]', re.I)
EXILE_DATE = re.compile(r'<time\b[^>]*\bdatetime=["\x27]([^"\x27]+)["\x27]', re.I)
EXILE_BODY = re.compile(r'<div\b[^>]*\bclass=["\x27][^"\x27]*\bjs-message_text\b[^"\x27]*["\x27][^>]*>(.*?)</div>', re.I | re.S)
EXILE_AFTER = re.compile(r'наслідк|пошкодж|зруйнован|після (?:атаки|удару)|aftermath|damage(?:d)? after|danos ap[oó]s', re.I)
EXILE_LIVE = re.compile(r'прямо зараз|у реальному часі|атака триває|em andamento|em tempo real|ongoing|live tracking', re.I)

def exilenova_retrospective_count(raw, now):
    from datetime import datetime
    from html import unescape
    total = 0
    for block in EXILE_POST.split(raw.decode('utf-8', errors='replace'))[1:]:
        date = EXILE_DATE.search(block)
        body = EXILE_BODY.search(block)
        if not date or not body:
            continue
        try:
            ts = datetime.fromisoformat(date[1])
            if ts.tzinfo is None or not 3*3600 <= now-ts.timestamp() <= 24*3600:
                continue
        except (ValueError, OverflowError):
            continue
        caption = unescape(re.sub(r'<[^>]+>', ' ', body[1]))
        if EXILE_AFTER.search(caption) and not EXILE_LIVE.search(caption):
            total += 1
    return total
