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
