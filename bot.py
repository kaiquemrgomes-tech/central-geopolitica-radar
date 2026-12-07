import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from html import unescape
from urllib.parse import urlsplit
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.request import build_opener, HTTPRedirectHandler, Request
from uuid import uuid4

from feeds import QUERIES, NORMAL_QUERIES, US_ATTACK_QUERIES, BRAZIL_QUERIES, PUBLISHERS, archive_ids, fetch, norm, parse_rss, rss_url, EXILENOVA_PUBLIC, exilenova_retrospective_count
from editorial import Claim, classify, render
from native_sources import collect_native, native_url
from fast_news import reviewed_fast

CHANNEL='@CentralGeopolitica'
STATE=Path('state.json')
DAY=86400
NORMAL_INTERVAL=30*60
class Stop(Exception): pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class Telegram:
    def __init__(self,chat=CHANNEL):
        token=os.environ.get('TELEGRAM_BOT_TOKEN','')
        if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+',token):
            raise Stop('Secret TELEGRAM_BOT_TOKEN ausente ou inválido.')
        self.base='https://api.telegram.org/bot'+token+'/'
        self.chat=chat
        self.http=build_opener(NoRedirect)

    def call(self,method,payload,media=None):
        if media:
            kind,path=media
            bound='tg'+uuid4().hex
            parts=[]
            for k,v in payload.items():
                v=v if isinstance(v,str) else json.dumps(v)
                parts.append(f'--{bound}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
            name,mime=('image.jpg','image/jpeg') if kind=='photo' else ('video.mp4','video/mp4')
            parts.extend([f'--{bound}\r\nContent-Disposition: form-data; name="{kind}"; filename="{name}"\r\nContent-Type: {mime}\r\n\r\n'.encode(),path.read_bytes(),f'\r\n--{bound}--\r\n'.encode()])
            data, content=b''.join(parts),'multipart/form-data; boundary='+bound
        else:
            data,content=json.dumps(payload).encode(),'application/json'
        try:
            req=Request(self.base+method,data=data,headers={'Content-Type':content})
            with self.http.open(req,timeout=25) as stream:
                answer=json.load(stream)
            if answer.get('ok') is True and isinstance(answer.get('result'),dict):
                return answer['result']
        except HTTPError as e:
            raise Stop(f'Telegram retornou HTTP {e.code}.') from None
        except (URLError,OSError,ValueError,TypeError,AttributeError):
            pass
        raise Stop('Sem confirmação do Telegram. Confira o canal antes de reenviar.') from None

    def validate(self):
        me=self.call('getMe',{})
        chat=self.call('getChat',{'chat_id':self.chat})
        m=self.call('getChatMember',{'chat_id':chat['id'],'user_id':me['id']})
        if chat.get('type')!='channel' or m.get('status')!='administrator' or m.get('can_post_messages') is not True:
            raise Stop('O bot precisa ser administrador do canal com permissão de publicar.')
        return me.get('username','bot')

    def publish(self,text,reply=None,media=None):
        payload={'chat_id':self.chat,'parse_mode':'HTML'}
        if reply is not None:
            if self.chat==CHANNEL:
                payload['chat_id']=self.call('getChat',{'chat_id':self.chat})['id']
            payload['reply_parameters']={'message_id':reply,'allow_sending_without_reply':False}
        method='sendMessage'
        if media:
            kind,_=media
            method='sendPhoto' if kind=='photo' else 'sendVideo'
            payload['caption']=text
        else:
            payload.update(text=text,link_preview_options={'is_disabled':True})
        result=self.call(method,payload,media)
        if not isinstance(result.get('message_id'),int):
            raise Stop('Resposta sem ID confirmado. Confira o canal antes de reenviar.')
        return result['message_id']

def collect(light=False):
    def one(pair):
        k,spec=pair
        try: return k,parse_rss(fetch(rss_url(spec)),k)
        except Exception:
            print(f'RSS indisponível: {k}.')
            return k,None
    with ThreadPoolExecutor(max_workers=3) as pool:
        specs={**QUERIES, **NORMAL_QUERIES, **US_ATTACK_QUERIES, **BRAZIL_QUERIES}
        feeds=dict(pool.map(one,specs.items()))
    feeds.update(collect_native(int(time.time())))
    for area in ('politica','economia','defesa'):
        available=[items for key,items in feeds.items() if key.startswith('br_'+area+'_') and items is not None]
        print(f'Brasil/{area}: {sum(len(items) for items in available)} resultados de busca em {len(available)} consultas; sujeitos a revisão.')
    if light: return feeds,None
    try: archive=archive_ids(fetch('https://sh1n.org/'))
    except Exception:
        archive=None
        print('Arquivo retrospectivo indisponível.')
    try:
        candidates=exilenova_retrospective_count(fetch(EXILENOVA_PUBLIC),time.time())
        print(f'Exilenova+: {candidates} notas retrospectivas potenciais, sem republicação automática.')
    except Exception:
        print('Exilenova+ indisponível para consulta retrospectiva.')
    return feeds,archive

def empty():
    return dict(version=1,baseline={},seen={},archive={},pool={},chains={},facts={},last_normal=0,pending=None,receipts=[])

def read_state():
    if not STATE.exists(): return empty()
    st=json.loads(STATE.read_text())
    st.setdefault('receipts',[])
    if set(st)!=set(empty()) or st.get('version')!=1:
        raise Stop('Estado inválido. Não foi reiniciado.')
    return st

def persist(st):
    raw=json.dumps(st,indent=2,sort_keys=True,ensure_ascii=False)+'\n'
    if STATE.exists() and STATE.read_text()==raw: return
    temp=STATE.with_suffix('.tmp')
    temp.write_text(raw)
    temp.replace(STATE)
    if os.environ.get('SAVE_TO_GIT')=='true':
        for args in (['add','--','state.json'],['commit','-m','Atualiza estado do radar'],['push','origin','HEAD']):
            r=subprocess.run(['git',*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            if r.returncode:
                raise Stop('Não foi possível gravar o estado no Git. Confira os conflitos e permissões da branch.')

# Não confundir publicação com data do fato. Se houver data explícita,
# ela permite excluir fatos antigos republicados em matérias recentes.
FACT_TIMESTAMP = re.compile(
    r'\b(?:ocorreu|aconteceu|foi assinad[oa]|foi aprovad[oa]|was signed|was approved|occurred|took place)'
    r'\s+(?:em |on )?(\d{4}-\d{2}-\d{2})[ t](\d{2}:\d{2})\s*(utc|brt)\b'
)
def event_time(title):
    m=FACT_TIMESTAMP.search(norm(title))
    if not m: return None
    try:
        date=datetime.fromisoformat(m[1]+'T'+m[2])
        return int(date.replace(tzinfo=timezone(timedelta(hours=-3) if m[3]=='brt' else timedelta())).timestamp())
    except ValueError:
        return None

def title_event_time(title,published):
    exact=event_time(title)
    if exact is not None: return exact
    # Date the event, not the publication. Accept explicit relative days only
    # if they qualify an action and the outlet's own calendar date agrees.
    s=norm(title)
    action=r'\b(?:ocorreu|aconteceu|assinou|assinaram|assinam|firmaram|firmam|impuseram|impos|impoe|aplica|aplicou|aprova|signed|approved|imposed|reduz|reduziu|corta|cortou|eleva|elevou|aumenta|aumentou|aprovou|aprovaram|condenou|absolveu|formou|forma|atingiu|atacou|atacaram|matou|fechou)\b'
    d=re.search(r'\b(?:(?:neste|nesta|nesse|nessa|na|no) )?(segunda(?:-feira)?|terca(?:-feira)?|quarta(?:-feira)?|quinta(?:-feira)?|sexta(?:-feira)?|sabado|domingo)\s*\((\d{1,2})\)',s)
    if not d or not re.search(action,s) or not published: return None
    local=datetime.fromtimestamp(published,timezone(timedelta(hours=-3)))
    weekday=['segunda','terca','quarta','quinta','sexta','sabado','domingo'].index(d[1].split('-')[0])
    if local.weekday()!=weekday or local.day!=int(d[2]): return None
    # Use the start of the day: reject when the whole possible interval is not recent.
    return int(local.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())

def article_evidence(a, claim):
    when = title_event_time(a.title,a.date)
    direct = native_url(a.feed, a.url)
    if not direct or claim.family == 'ataque':
        return when, False, False
    if a.feed == 'native_bcb' and a.group == 'bcb' and claim.family == 'br-economia':
        return a.stated_event, True, True
    confirmed = None
    for sentence in re.split(r'(?<=[.!?])\s+|\n', a.lead)[:8]:
        # Date must be attached to the matching fact in a single sentence,
        # not to a nearby press conference, article timestamp or older context.
        lead_claim = classify(replace(a,title=sentence.strip()))
        if not lead_claim or lead_claim.key != claim.key:
            continue
        dt = title_event_time(sentence,a.date)
        if dt is not None:
            confirmed = dt
            break
    # The Chamber is authoritative for its own plenary votes; an explicit
    # matching date still has to come from the original article's lead.
    official = a.feed == 'native_camara' and a.group == 'camara' and claim.family == 'br' and confirmed is not None
    return confirmed if confirmed is not None else when, True, official

def editorial_dates():
    path=Path('eventos-verificados.json')
    if not path.exists(): return {}
    data=json.loads(path.read_text())
    if not isinstance(data,dict):
        raise Stop('Arquivo de verificação editorial inválido.')
    return data

def is_us_attack(c):
    return c.family=='ataque' and bool(c.codes) and c.codes[0]=='US' and c.kind=='impacto'

def material_brazil(c):
    return c.family=='br-economia' or (
        c.family=='diplomacia' and c.kind=='acordo-defesa' and
        'BR' in c.codes and 'transferência de tecnologia' in c.sentence
    )

def bypass_interval(c):
    return is_us_attack(c) or (c.family=='br' and (c.urgent or c.kind.startswith(('orcamento-','pl-','plp-')))) or material_brazil(c)

def verified_link(url):
    try:
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.username or p.password: return None
        if p.hostname in {'www.gov.br','gov.br'}:
            for area, label in {'fazenda':'Ministério da Fazenda','defesa':'Ministério da Defesa','esg':'Escola Superior de Guerra'}.items():
                if p.path.startswith('/'+area+'/'):
                    return label
        return next((label for domain,(_,label) in PUBLISHERS.items() if p.hostname==domain or p.hostname.endswith('.'+domain)),None)
    except (TypeError,ValueError):
        return None

def impact_points(c,sources):
    h=' '.join(norm(s.get('title','')) for s in sources.values())
    strategic = c.family in {'br','br-economia'} or c.kind in {'cessar-fogo','acordo-defesa','acordo-comercial','rota-fechada','impacto','minerais-criticos','sancoes'}
    central = c.family in {'br','ataque'} or bool(set(c.codes)&{'BR','US','CN','RU','IN','GB','FR','DE','IR','UA','IL','TW','JP','KR','KP','SA'})
    concrete = bool(re.search(r'\b\d+\b|\b(?:danos significativos|extensive damage|critical infrastructure)\b',h))
    consequence = material_brazil(c) or c.kind in {'cessar-fogo','rota-fechada','impacto','sancoes','acordo-defesa','impeachment','condenacao','absolvicao'}
    return sum((True,strategic,central,concrete,consequence))  # fato novo, após verificar sua data

def ingest(st,feeds,archive,now,baseline=False):
    seen=st['seen']
    new_ids=set()
    for feed,items in feeds.items():
        if items is None: continue
        first=baseline or feed not in st['baseline']
        if first: st['baseline'][feed]=now
        for a in items:
            if a.uid not in seen:
                new_ids.add(a.uid)
            fresh=a.uid in new_ids
            seen.setdefault(a.uid,now)
            if not fresh or first or a.date<=st['baseline'][feed] or not now-DAY<=a.date<=now+300:
                continue
            c=classify(a)
            if c:
                row=st['pool'].setdefault(c.key,dict(first=now,claim=asdict(c),sources={}))
                if material_brazil(c):
                    if not material_brazil(Claim(**row['claim'])):
                        row.update(claim=asdict(c),sources={})
                elif material_brazil(Claim(**row['claim'])):
                    continue
                when,direct,primary = article_evidence(a,c)
                prior=row['sources'].get(a.group)
                priority = (primary, direct, when is not None, a.date)
                if prior is None or priority > (prior.get('primary',False), prior.get('direct',False), prior.get('event_at') is not None, prior['date']):
                    row['sources'][a.group]=dict(label=a.label,url=a.url,date=a.date,event_at=when,title=a.title,direct=direct,primary=primary)
    if archive is not None:
        count=len(set(archive)-st['archive'].keys())
        if count and not baseline and 'archive' in st['baseline']:
            print(f'Novas retrospectivas no arquivo: {count}. Nenhuma republicação OSINT.')
        st['archive'].update({key:now for key in archive})
        st['baseline'].setdefault('archive',now)
    for key,ttl in [('seen',14*DAY),('archive',14*DAY),('facts',2*DAY)]:
        st[key]={k:v for k,v in st[key].items() if now-v<ttl}
    st['chains']={k:v for k,v in st['chains'].items() if now-v['at']<DAY}
    st['pool']={k:v for k,v in st['pool'].items() if now-v['first']<DAY and k not in st['facts']}

def ready(st,now,checked=None,urgent_only=False,*,require_event_time=True,policy_v2=False):
    def order(kv):
        key,row=kv
        if not policy_v2:
            return (not row['claim']['urgent'],row['first'],key)
        claim=Claim(**row['claim'])
        record=(checked or {}).get(key)
        date=record.get('event_at') if isinstance(record,dict) else None
        if not isinstance(date,int):
            date=max((s.get('event_at') or 0 for s in row['sources'].values()),default=0)
        latest=max((s['date'] for s in row['sources'].values()),default=0)
        return (not bypass_interval(claim),-date,-latest,key)
    rows=sorted(st['pool'].items(),key=order)
    for key,row in rows:
        c=Claim(**row['claim'])
        exempt = bypass_interval(c) if policy_v2 else c.urgent
        if not exempt and (urgent_only or now-st['last_normal']<NORMAL_INTERVAL): continue
        if key in st['facts']: continue
        sources={group:src for group,src in row['sources'].items() if now-DAY<=src['date']<=now+300}
        officials=set()
        if c.family=='br':
            officials=({'stf'} if c.kind in {'condenacao','absolvicao','dosimetria-maioria'} else {'camara','senado'}) & sources.keys()
        domestic = material_brazil(c)
        domestic_time = None
        primary=[s for s in sources.values() if s.get('primary') and isinstance(s.get('event_at'),int)]
        if primary:
            src=max(primary,key=lambda s:s['date'])
        elif officials:
            src=sources[sorted(officials)[0]]
        elif domestic:
            # A separate group, a non-verbatim headline and the same explicit
            # event date must corroborate the same claim. Rank only sources
            # that participated in such a match.
            pairs=[(g,v) for g,v in sources.items() if any(
                other!=g and abs(v['date']-w['date'])<=6*3600 and
                v.get('event_at') is not None and v['event_at']==w.get('event_at') and
                norm(v.get('title',''))!=norm(w.get('title',''))
                for other,w in sources.items()
            )]
            if not pairs: continue
            _,src=max(pairs,key=lambda pair:pair[1]['date'])
            domestic_time=src['event_at']
        else:
            pairs=[(g,v) for g,v in sources.items() if any(
                other!=g and abs(v['date']-w['date'])<=6*3600
                and (c.family=='ataque' or not (v.get('direct') or w.get('direct')) or norm(v.get('title',''))!=norm(w.get('title','')))
                for other,w in sources.items()
            )]
            if not pairs: continue
            _,src=max(pairs,key=lambda pair:(bool(pair[1].get('direct') and pair[1].get('event_at') is not None),pair[1]['date']))
        if policy_v2 and impact_points(c,sources)<3: continue
        if checked is not None:
            if c.family=='ataque' and c.kind not in {'impacto','entrada','rota'}:
                continue
            times=[v['event_at'] for v in sources.values() if v.get('event_at') is not None]
            reliable_time = domestic_time if domestic else next((t for t in sorted(set(times),reverse=True) if times.count(t)>=2),None)
            if primary:
                reliable_time=src['event_at']
            elif c.family!='ataque' and not officials and not domestic:
                # Choose only dates on a matching pair of eligible origins,
                # never two copies of the same headline from different sites.
                reliable_time=next((v['event_at'] for g,v in pairs if v.get('event_at') is not None and any(
                    other!=g and w.get('event_at')==v['event_at'] and abs(v['date']-w['date'])<=6*3600
                    and norm(v.get('title',''))!=norm(w.get('title',''))
                    for other,w in sources.items()
                )),None)
            if reliable_time is None and officials:
                reliable_time=src.get('event_at')
            record=checked.get(key)
            if not primary and not domestic and isinstance(record,dict) and isinstance(record.get('event_at'),int) and record.get('source_url','').startswith('https://'):
                reliable_time=record['event_at']
            if reliable_time is None:
                if require_event_time: continue
            elif not now-DAY<=reliable_time<=now:
                continue
            if policy_v2:
                src=dict(src)
                reference=record.get('source_url','') if isinstance(record,dict) else ''
                label=verified_link(reference)
                if label:
                    src.update(url=reference,label=label)
                elif not src.get('direct'):
                    src['url']=''
        yield key,c,src

def reviewed_media(key):
    row=json.loads(Path('media/reviewed.json').read_text()).get(key)
    if not row or row.get('reviewed') is not True: return None,False
    if row.get('relation') not in {'event','landmark'}: raise Stop('Relação da mídia inválida.')
    parent=Path('media').resolve()
    path=(parent/row['file']).resolve()
    kind=row['kind']
    suffix,limit={'photo':('.jpg',9_500_000),'video':('.mp4',49_000_000)}.get(kind,('',0))
    if path.parent!=parent or not path.is_file() or path.suffix.lower()!=suffix or path.stat().st_size>limit:
        raise Stop('Arquivo de mídia inválido ou acima do limite.')
    return (kind,path),row['relation']=='landmark'

def publish_reviewed_fast(st, now):
    for key, body, duplicates in reviewed_fast(now, st['facts'], verified_link):
        media, landmark = reviewed_media(key)
        if landmark:
            body += ' Imagem de referência do local, não do ocorrido.'
        st['pending'] = dict(fact=key, chain=key, at=now, normal=False)
        persist(st)
        mid = Telegram().publish(body, media=media)
        for fact in (key, *duplicates):
            st['facts'][fact] = now
            st['pool'].pop(fact, None)
        st['receipts'] = [r for r in st['receipts'] if now-r['at']<7*DAY][-99:]
        st['receipts'].append(dict(message_id=mid,at=now,text=unescape(re.sub(r'<[^>]+>','',body))))
        st['pending'] = None
        persist(st)
        return True
    return False

def run(mode):
    if os.environ.get('GITHUB_EVENT_NAME')=='schedule':
        print('Publicação agendada direta desativada; o fluxo começa no chat.')
        return
    if mode=='validate':
        print('Permissão de publicação confirmada para @'+Telegram().validate()+'.')
        return
    if mode=='test':
        tg=Telegram(os.environ.get('TELEGRAM_TEST_CHAT') or CHANNEL)
        print('Teste confirmado; message_id='+str(tg.publish('🧪 <b>Teste técnico</b> do Central Geopolítica. Esta mensagem não é uma notícia.'))+'.')
        return
    st=read_state()
    if st['pending']:
        raise Stop('Há envio pendente. Confira o canal e resolva o estado antes de continuar.')
    now=int(time.time())
    light=mode=='watch'
    feeds,archive=collect(light=True) if light else collect()
    first=not any(k in st['baseline'] for k in (*QUERIES,*US_ATTACK_QUERIES))
    ingest(st,feeds,archive,now,baseline=(first or mode=='baseline'))
    if first or mode=='baseline':
        st['pool']={}
        persist(st)
        if not all(feeds.get(k) is not None for k in QUERIES):
            raise Stop('Baseline parcial: repita com os RSS disponíveis.')
        print('Baseline concluída sem publicar.')
        return
    persist(st)
    if publish_reviewed_fast(st, now):
        print('Publicadas: 1.')
        return
    if all(items is None for items in feeds.values()):
        raise Stop('Nenhum RSS acessível. Nenhuma publicação nesta execução.')
    telegram=None
    count=0
    eligible = ready(st,now,checked=editorial_dates(),urgent_only=light,policy_v2=True)
    print(f'Em avaliação: {len(st["pool"])} fatos classificados; não equivalem a notícias verificadas.')
    for key,c,source in eligible:
        if count>=1: break
        media,landmark=reviewed_media(key)
        body=render(c,source,landmark)
        telegram=telegram or Telegram()
        parent=st['chains'].get(c.chain,{}).get('message_id') if c.family=='ataque' and len(c.codes)>1 else None
        st['pending']=dict(fact=key,chain=c.chain,at=now,normal=not bypass_interval(c))
        persist(st)
        mid=telegram.publish(body,parent,media)
        st['chains'][c.chain]=dict(at=now,message_id=mid)
        st['facts'][key]=now
        st['pool'].pop(key,None)
        if not bypass_interval(c): st['last_normal']=now
        st['receipts']=[r for r in st['receipts'] if now-r['at']<7*DAY][-99:]
        st['receipts'].append(dict(message_id=mid,at=now,text=unescape(re.sub(r'<[^>]+>','',body))))
        st['pending']=None
        persist(st)
        count+=1
    # Uma notícia normal que não venceu a seleção não fica para a próxima rodada.
    if not light:
        st['pool']={k:v for k,v in st['pool'].items() if bypass_interval(Claim(**v['claim']))}
    persist(st)
    print(f'Publicadas: {count}.')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=['baseline','scan','watch','test','validate'])
    mode=p.parse_args().mode
    try: run(mode)
    except Stop as e:
        print(str(e))
        raise SystemExit(1) from None
    except Exception:
        print('Falha interna. Nenhum detalhe de credencial foi registrado.')
        raise SystemExit(1) from None

if __name__=='__main__': main()
