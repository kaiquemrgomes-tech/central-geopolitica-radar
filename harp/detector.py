import re, unicodedata
def normalize(text):
    return ' '.join(unicodedata.normalize('NFKC',text).casefold().split())
def facts(text):
    t=normalize(text)
    return (set(re.findall(r'\d+(?:[.,:/-]\d+)*',t)),set(re.findall(r'\b(?:não|nega|negou|desmente|confirmou|confirma|suposto|suposta|teria|alega|alegou|reivindica|corrigiu|atualização|segundo)\b',t)))
def classify(old,new,score=0,entail=None):
    if normalize(old)==normalize(new) and normalize(new): return True
    if facts(old)!=facts(new) or score<.92 or entail is None: return False
    return min(entail(old,new),entail(new,old))>=.97

def is_advertisement(message, extra_terms=()):
    # Inspect visible text and hidden hyperlinks, including captions and buttons.
    parts=[message.get("text",""),message.get("caption","")]
    for field in ("entities","caption_entities"):
        for entity in message.get(field,[]):
            parts.append(entity.get("url",""))
    for row in message.get("reply_markup",{}).get("inline_keyboard",[]):
        for button in row:
            parts.extend([button.get("text",""),button.get("url","")])
    t=unicodedata.normalize("NFKD"," ".join(parts).casefold())
    t="".join(c for c in t if not unicodedata.combining(c))
    terms=("magfi","mag.fi","#publi","#ad","#publicidade","#patrocinado","#patrocinada","#harp_proteger","publicidade paga","conteudo patrocinado","post patrocinado","parceria paga","informe publicitario","link de afiliado","cupom de desconto","use o cupom","link patrocinado","advertisement","sponsored","paid partnership","oferta exclusiva","compre agora","apoie o canal","anuncie conosco","utm_campaign=","utm_medium=affiliate","referral=","affiliate=")
    for term in (*terms,*extra_terms):
        term="".join(c for c in unicodedata.normalize("NFKD",term.casefold().strip()) if not unicodedata.combining(c))
        if term and term in t: return True
    return False
