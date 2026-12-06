import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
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

from feeds import QUERIES, NORMAL_QUERIES, archive_ids, fetch, norm, parse_rss, rss_url
from editorial import Claim, classify, render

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
            payload['reply_parameters']={'message_id':reply,'allow_sending_without_reply':True}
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
        specs=QUERIES if light else {**QUERIES, **NORMAL_QUERIES}
        feeds=dict(pool.map(one,specs.items()))
    try: archive=archive_ids(fetch('https://sh1n.org/'))
    except Exception:
        archive=None
        print('Arquivo retrospectivo indisponível.')
    return feeds,archive

def empty():
    return dict(version=1,baseline={},seen={},archive={},pool={},chains={},facts={},last_normal=0,pending=None)

def read_state():
    if not STATE.exists(): return empty()
    st=json.loads(STATE.read_text())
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

def editorial_dates():
    path=Path('eventos-verificados.json')
    if not path.exists(): return {}
    data=json.loads(path.read_text())
    if not isinstance(data,dict):
        raise Stop('Arquivo de verificação editorial inválido.')
    return data

def ingest(st,feeds,archive,now,baseline=False):
    seen=st['seen']
    for feed,items in feeds.items():
        if items is None: continue
        first=baseline or feed not in st['baseline']
        if first: st['baseline'][feed]=now
        for a in items:
            fresh=a.uid not in seen
            seen.setdefault(a.uid,now)
            if not fresh or first or a.date<=st['baseline'][feed] or not now-DAY<=a.date<=now+300:
                continue
            c=classify(a)
            if c:
                row=st['pool'].setdefault(c.key,dict(first=now,claim=asdict(c),sources={}))
                prior=row['sources'].get(a.group)
                if prior is None or a.date>prior['date']:
                    row['sources'][a.group]=dict(label=a.label,url=a.url,date=a.date,event_at=event_time(a.title))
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

def ready(st,now,checked=None,urgent_only=False,*,require_event_time=True):
    rows=sorted(st['pool'].items(),key=lambda kv:(not kv[1]['claim']['urgent'],kv[1]['first'],kv[0]))
    for key,row in rows:
        c=Claim(**row['claim'])
        if not c.urgent and (urgent_only or now-st['last_normal']<NORMAL_INTERVAL): continue
        if key in st['facts']: continue
        sources={group:src for group,src in row['sources'].items() if now-DAY<=src['date']<=now+300}
        officials=set()
        if c.family=='br':
            officials=({'stf'} if c.kind in {'condenacao','absolvicao'} else {'camara','senado'}) & sources.keys()
        if officials:
            src=sources[sorted(officials)[0]]
        else:
            pairs=[(g,v) for g,v in sources.items() if any(other!=g and abs(v['date']-w['date'])<=6*3600 for other,w in sources.items())]
            if not pairs: continue
            _,src=max(pairs,key=lambda pair:pair[1]['date'])
        if checked is not None:
            if c.family=='ataque' and c.kind not in {'impacto','entrada','rota'}:
                continue
            times=[v['event_at'] for v in sources.values() if v.get('event_at') is not None]
            reliable_time = next((t for t in times if times.count(t)>=2),None)
            record=checked.get(key)
            if isinstance(record,dict) and isinstance(record.get('event_at'),int) and record.get('source_url','').startswith('https://'):
                reliable_time=record['event_at']
            if reliable_time is None:
                if require_event_time: continue
            elif not now-DAY<=reliable_time<=now:
                continue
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

def run(mode):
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
    first=not any(k in st['baseline'] for k in QUERIES)
    ingest(st,feeds,archive,now,baseline=(first or mode=='baseline'))
    if first or mode=='baseline':
        st['pool']={}
        persist(st)
        if not all(feeds.get(k) is not None for k in QUERIES):
            raise Stop('Baseline parcial: repita com os três RSS disponíveis.')
        print('Baseline concluída sem publicar.')
        return
    persist(st)
    if all(items is None for items in feeds.values()):
        raise Stop('Nenhum RSS acessível. Nenhuma publicação nesta execução.')
    telegram=None
    count=0
    for key,c,source in ready(st,now,checked=editorial_dates(),urgent_only=light,require_event_time=False):
        if count>=1: break
        media,landmark=reviewed_media(key)
        body=render(c,source,landmark)
        telegram=telegram or Telegram()
        parent=st['chains'].get(c.chain,{}).get('message_id') if c.family=='ataque' else None
        st['pending']=dict(fact=key,chain=c.chain,at=now,normal=not c.urgent)
        persist(st)
        mid=telegram.publish(body,parent,media)
        st['chains'][c.chain]=dict(at=now,message_id=mid)
        st['facts'][key]=now
        st['pool'].pop(key,None)
        if not c.urgent: st['last_normal']=now
        st['pending']=None
        persist(st)
        count+=1
    # Uma notícia normal que não venceu a seleção não fica para a próxima rodada.
    if not light:
        st['pool']={k:v for k,v in st['pool'].items() if v['claim']['urgent']}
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
