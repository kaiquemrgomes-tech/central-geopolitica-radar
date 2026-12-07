import html
import re
from dataclasses import dataclass
from feeds import norm

NAMES = {
 'BR':('Brasil','brasil|brazil'), 'US':('Estados Unidos','estados unidos|eua|united states'),
 'IR':('Irã','ira|iran'), 'IL':('Israel','israel'), 'UA':('Ucrânia','ucrania|ukraine'),
 'RU':('Rússia','russia'), 'CN':('China','china'), 'TW':('Taiwan','taiwan'),
 'PK':('Paquistão','paquistao|pakistan'), 'IN':('Índia','india'),
 'CO':('Colômbia','colombia'), 'VE':('Venezuela','venezuela'), 'GY':('Guiana','guyana|guiana'),
 'GB':('Reino Unido','reino unido|united kingdom|britain'), 'FR':('França','franca|france'),
 'SY':('Síria','siria|syria'), 'LB':('Líbano','libano|lebanon'), 'IQ':('Iraque','iraq|iraque'),
 'OM':('Omã','oman|oma'), 'YE':('Iêmen','yemen|iemen'), 'QA':('Catar','qatar|catar'),
 'BH':('Bahrein','bahrain|bahrein'), 'SA':('Arábia Saudita','saudi arabia|arabia saudita'),
 'AE':('Emirados Árabes Unidos','united arab emirates|uae|emirados arabes unidos'),
 'JP':('Japão','japan|japao'), 'KR':('Coreia do Sul','south korea|coreia do sul'),
 'KP':('Coreia do Norte','north korea|coreia do norte'), 'TR':('Turquia','turkey|turquia|turkiye'),
 'EG':('Egito','egito|egypt'), 'DE':('Alemanha','germany|alemanha'), 'AR':('Argentina','argentina'),
 'UY':('Uruguai','uruguay|uruguai'), 'PY':('Paraguai','paraguay|paraguai'), 'PE':('Peru','peru'),
 'EC':('Equador','ecuador|equador'), 'BO':('Bolívia','bolivia'), 'CL':('Chile','chile'),
 'MX':('México','mexico'),
}
DOUBT=r'\b(pode|poderia|propoe|nega\w*|rumor\w*|supost\w*|possivel|ameaca\w*|threat\w*|could|might|may|alleged\w*|reportedly|unconfirmed|denies|not|nao|planeja|planning|expected|exercicio|drill)\b'
LIVE=r'\b(ao vivo|live|ongoing|em andamento|em curso|neste momento|em tempo real|intercept\w*|launch\w*|lancamento\w*|sirene\w*|sirens?|radar\w*|air defen[sc]es?|defesa aerea|fighter jets?|uavs?|rotas?|coordenadas?|base\w*)\b'

def has(regex,s): return bool(re.search(regex,s))
def word(regex): return r'(?<!\w)(?:'+regex+r')(?!\w)'
def flag(code): return ''.join(chr(127397+ord(c)) for c in code)

@dataclass(frozen=True)
class Claim:
    family: str
    kind: str
    codes: tuple
    sentence: str
    urgent: bool=False
    marker: str=''
    @property
    def chain(self): return ':'.join([self.family,*self.codes])
    @property
    def key(self): return self.chain+':'+self.kind

def classify_brazil(s):
    if has(r'\b(projec\w*|previs\w*|expectativ\w*|esperad\w*|se reduzir|simula\w*)\b',s):
        return None
    # Publish only definite rate changes with the same direction and rate in
    # both headlines; expectations, unchanged decisions and bare rate mentions
    # go through the reviewed queue instead.
    econ = re.match(
        r'(?:copom|banco central)(?: (?:do brasil|brasileiro))?\s+'
        r'(reduz|reduziu|corta|cortou|eleva|elevou|aumenta|aumentou)\s+(?:a )?'
        r'(?:taxa )?selic\s+para\s+(\d{1,2}(?:[,.]\d{1,2})?)\s*%', s,
    )
    if econ:
        change, value = econ.groups()
        parts = value.replace('.', ',').split(',')
        rate = str(int(parts[0]))
        decimals = parts[1].rstrip('0') if len(parts) > 1 else ''
        if decimals:
            rate += ',' + decimals
        lower = change in {'reduz', 'reduziu', 'corta', 'cortou'}
        direction, verb = ('reducao','reduziu') if lower else ('alta','elevou')
        return Claim('br-economia', f'selic-{direction}-{rate}', ('BR',),
                     f'O Banco Central {verb} a taxa Selic para {rate}% ao ano.')
    if has(LIVE,s) or has(r'\b(ataques?|bombardeio|mis(?:sil|seis)|alvos?|destacamento|tropas?|operacao militar)\b',s):
        return None
    codes = tuple(k for k,(_,pat) in NAMES.items() if has(word(pat),s))
    if len(codes) != 2 or 'BR' not in codes:
        return None
    partner = next(code for code in codes if code != 'BR')
    br, other = word(NAMES['BR'][1]), word(NAMES[partner][1])
    sign = r'\s+(?:assinam|assinaram|firmam|firmaram)\s+(?:um )?acordo (?:de cooperacao em defesa|de defesa|militar)\b'
    if has(r'^(?:'+br+' e '+other+'|'+other+' e '+br+')'+sign,s) and has(r'\btransferencia de tecnologia\b',s):
        return Claim('diplomacia','acordo-defesa',('BR',partner),
                     'Os dois países assinaram um acordo de defesa sobre transferência de tecnologia.')
    return None


def national_vote(title):
    """Material plenary decisions, not first-stage committee or pending proposals."""
    s=norm(title)
    if has(DOUBT,s) or has(r'\b(comissao|relator|deve|devera|pretende|votara|agenda|pauta|previsao)\b',s):
        return None
    congress=re.match(r'^(?:o )?congresso(?: nacional)? aprov(?:a|ou)\b',s)
    chamber=re.match(r'^(?:a )?camara(?: dos deputados)? aprov(?:a|ou)\b',s)
    if congress:
        match=re.search(r'\b(?:orcamento(?: geral)?(?: da uniao)?|lei orcamentaria anual) (?:de |para )?(20\d{2})\b',s)
        if match:
            year=match.group(1)
            return Claim('br',f'orcamento-{year}',('BR',),f'O Congresso Nacional aprovou o Orçamento da União de {year}.')
    if chamber:
        category = next((label for pattern,label in (
            (r'\b(?:reforma tributaria|tributacao de altas rendas)\b', 'tributação'),
            (r'\b(?:regra|arcabouco|meta) fiscal\b', 'regras fiscais'),
        ) if has(pattern,s)), None)
        match=re.search(r'\b(?:plp|pl|projeto de lei(?: complementar)?)(?: n[ºo.]*)?\s*(\d{1,6})\s*/\s*(20\d{2})\b',s)
        if category and match:
            ident=match.group(1)+'/'+match.group(2)
            kind='plp' if has(r'\b(?:plp|projeto de lei complementar)\b',s) else 'pl'
            pretty='projeto de lei complementar' if kind=='plp' else 'projeto de lei'
            return Claim('br',f'{kind}-{ident}',('BR',),f'A Câmara dos Deputados aprovou o {pretty} {ident}, sobre {category}.')
    return None

def classify(a):
    s=norm(a.title)
    if not a.group or not a.url or has(DOUBT,s): return None
    if c := national_vote(s):
        return c
    if c := classify_brazil(s):
        return c
    if a.feed.startswith(('br_economia_', 'br_defesa_')):
        return None  # Other domestic leads require the existing reviewed queue.
    if a.feed=='br' or a.feed.startswith('br_politica_'):
        if has(r'\b(stf|supremo)\b.*\b(formou|forma|atinge|atingiu)\b.*\bmaioria\b.*\b(dosimetria)\b',s) and has(r'\b(valida\w*|favor|constitucionalidade)\b',s):
            return Claim('br','dosimetria-maioria',('BR',),'O STF formou maioria a favor da Lei da Dosimetria.',False)
        if has(r'\b(stf|supremo)\b.*\bconden(?:a|ou)\b.*\b(golpe|trama golpista)\b',s):
            return Claim('br','condenacao',('BR',),'O STF anunciou uma condenação relacionada a uma tentativa de golpe.',True)
        if has(r'\b(stf|supremo)\b.*\babsolv(?:e|eu)\b.*\b(golpe|trama golpista)\b',s):
            return Claim('br','absolvicao',('BR',),'O STF anunciou uma absolvição em processo relacionado a uma tentativa de golpe.',True)
        if has(r'\b(camara|congresso|senado)\b.*\b(aprovou|aprova|abre|abriu|instaura|instaurou)\b.*\bimpeachment\b.*\bpresidente (da republica|do brasil|lula)\b',s):
            return Claim('br','impeachment',('BR',),'O Legislativo aprovou a abertura de um processo de impeachment contra o presidente da República.',True)
        for topic,pretty in [('dosimetria','dosimetria de penas'),('anistia','anistia')]:
            for verb,pattern in [('aprovou','aprova|aprovou'),('rejeitou','rejeita|rejeitou')]:
                if has(r'\b(camara|congresso|senado)\b.*'+word(pattern)+r'.*'+word(topic),s):
                    return Claim('br',topic+'-'+verb,('BR',),f'O Legislativo brasileiro {verb} uma proposta sobre {pretty}.')
        return None
    if has(LIVE,s): return None
    us = word(NAMES['US'][1])
    if has(us+r'\s+(?:(?:military|forces|militares)\s+)?(?:struck|attacked|atacam|ataca|atacaram|atacou|atinge|atingiu|bombardeou)\b|\b(?:ataque|bombardeio) (?:dos?|de) '+us,s) and has(r'\b(significant damage|extensive damage|critical infrastructure|large.scale|destroyed|danos significativos|danos extensos|infraestrutura critica|larga escala|destruiu|deixou mortos|killing|killed|mata|matou)\b',s):
        target = next((k for k,(_,pat) in NAMES.items() if k!='US' and has(r'\b(?:contra|em|no|na|on|in|against) '+word(pat),s)),None)
        return Claim('ataque','impacto',('US',target) if target else ('US',),'Foi reportado um ataque dos Estados Unidos com consequências significativas.',True,'⚡')
    codes=tuple(k for k,(_,pattern) in NAMES.items() if has(word(pattern),s))
    # Somente ataques já ocorridos, com papéis explícitos e fatos reportados publicamente.
    if len(codes)==2 and has(r'\b(apos|depois de|after|following|aftermath)\b',s):
        for actor,target in [codes,codes[::-1]]:
            ap,tp=word(NAMES[actor][1]),word(NAMES[target][1])
            if not has(r'\b(?:ataque|bombardeio) (?:de |do |da |dos )?'+ap+r' (?:contra |em |no |na |ao )'+tp+'|'+ap+r' (?:attack|strike|airstrike) (?:on|against) '+tp,s):
                continue
            for kind,pattern,desc,urgent,marker in [
                ('resgate','resgatad[oa]s?|rescued','O resgate de pessoas foi confirmado.',True,'⚡'),
                ('reabertura','reabriu|reabertura|reopened','Houve reabertura de serviços ou instalações.',False,'⚡'),
                ('evacuacao','evacuad[oa]s?|evacuation|evacuated','Houve evacuação.',True,'⚡'),
                ('balanco','balanco|relatorio oficial|official report','Foi divulgado um balanço sobre o ataque.',False,'⚡'),
                ('impacto','atingiu|struck|danificou|damaged|destruiu|destroyed','Um impacto foi confirmado.',True,'💥'),
            ]:
                if has(word(pattern),s):
                    if kind=='impacto' and not has(r'\b(grande escala|larga escala|danos significativos|danos extensos|massive|large.scale|significant damage|extensive damage|infraestrutura critica|critical infrastructure)\b',s):
                        continue
                    return Claim('ataque',kind,(actor,target),desc,urgent,marker)
    if len(codes)==2 and not has(r'\b(ataques?|attack\w*|bombardeio|strikes?|airstrikes?)\b',s):
        codes=tuple(sorted(codes))
        if has(r'\b(assinam|assinou|firmam|firmou|signed|agree|agreed)\b',s) and has(r'\b(cessar-fogo|ceasefire|cease-fire)\b',s):
            return Claim('diplomacia','cessar-fogo',codes,'Foi anunciado um acordo de cessar-fogo.')
        if has(r'\b(impoe|impos|imp[od]ses?|aplica|aplicou)\b',s) and has(r'\b(sancoes|sanctions)\b',s):
            return Claim('diplomacia','sancoes',codes,'Foram anunciadas sanções envolvendo os dois países.',False,'⚡')
    if len(codes)==2 and not has(r'\b(ataques?|attack\w*|bombardeio|strikes?)\b',s):
        codes=tuple(sorted(codes))
        signed=has(r'\b(assina|assinam|assinou|assinaram|firmam|firmou|firmaram|signed|approve[ds]|aprovam|aprovou|aprovaram)\b',s)
        if signed and has(r'\b(acordo militar|defence pact|defense pact|military agreement)\b',s):
            return Claim('diplomacia','acordo-defesa',codes,'Foi anunciado um acordo de defesa entre os dois países.')
        if signed and has(r'\b(acordo comercial|trade agreement|trade deal)\b',s):
            return Claim('diplomacia','acordo-comercial',codes,'Os dois países anunciaram um acordo comercial.')
        if signed and has(r'\b(minerais criticos|critical minerals|terras raras|rare earths)\b',s):
            return Claim('diplomacia','minerais-criticos',codes,'Os dois países anunciaram um acordo sobre minerais críticos.')
        if has(r'\b(fecha|fechou|fechamento|closed|closes|closure)\b',s) and has(r'\b(estreito|strait|espaco aereo|airspace)\b',s):
            return Claim('diplomacia','rota-fechada',codes,'Foi anunciado o fechamento de uma rota estratégica no contexto da crise entre os dois países.',True,'⚡')
    return None

def render(c,source,landmark=False):
    flags=[flag(code) for code in c.codes]
    prefix=c.marker.join(flags[:2])+''.join(flags[2:]) if len(flags)>1 else flags[0]+c.marker
    names=[html.escape(NAMES[k][0]) for k in c.codes]
    out=prefix+' — '+('<b>URGENTE:</b> ' if c.urgent else '')
    if c.family=='ataque' and c.sentence.startswith('Foi reportado'):
        out+=html.escape(c.sentence).replace('Estados Unidos','<b>Estados Unidos</b>')
    elif c.family=='ataque':
        out+=f'Após ataque de <b>{names[0]}</b> contra <b>{names[1]}</b>: '+html.escape(c.sentence)
    elif c.family=='br':
        out+=html.escape(c.sentence).replace('STF','<b>STF</b>').replace('presidente da República','<b>presidente da República</b>').replace('Legislativo brasileiro','<b>Legislativo brasileiro</b>').replace('Congresso Nacional','<b>Congresso Nacional</b>').replace('Câmara dos Deputados','<b>Câmara dos Deputados</b>')
    elif c.family=='br-economia':
        out+=re.sub(r'(Banco Central|\d+(?:,\d+)?%)',r'<b>\1</b>',html.escape(c.sentence))
    else:
        out+='<b>'+' e '.join(names)+'</b>: '+html.escape(c.sentence)
    if not source.get('url'):
        if source.get('label'): out+=' Segundo '+html.escape(source['label'])+'.'
    else:
        out+=' Segundo <a href="'+html.escape(source['url'],quote=True)+'">'+html.escape(source['label'])+'</a>.'
    if landmark: out+=' Imagem de referência do local, não do ocorrido.'
    if len(html.unescape(re.sub(r'<[^>]+>','',out)).encode('utf-16-le'))//2>600:
        raise ValueError('texto acima de 600 caracteres')
    return out
