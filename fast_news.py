"""Fila fechada para relatos públicos e retrospectivos já verificados."""
import html
import json
import re
from pathlib import Path
from urllib.parse import urlsplit
from editorial import flag
from feeds import norm

SCOPES = {'petroleiro', 'oriente-medio', 'russia-ucrania-europa'}
INTL_SCOPES = {'internacional', 'defesa-internacional'}
BR_SCOPES = {'brasil-politica', 'brasil-economia', 'brasil-defesa'}
PRIMARY_BR = {'noticias.stf.jus.br', 'portal.stf.jus.br', 'stf.jus.br', 'camara.leg.br',
              'senado.leg.br', 'www12.senado.leg.br', 'ipea.gov.br'}
DAY = 86400

def host(url):
    try:
        p = urlsplit(url)
        if p.scheme == 'https' and p.hostname and not p.username and not p.password and p.path not in ('', '/'):
            return p.hostname.removeprefix('www.')
    except ValueError:
        pass
    return ''

def reviewed_fast(now, facts, verified_link, path=Path('ataques-revisados.json')):
    if not path.exists():
        return
    rows = json.loads(path.read_text())
    if not isinstance(rows, dict):
        raise ValueError('Fila de ataques revisados inválida.')
    valid = []
    for key, row in rows.items():
        if not re.fullmatch(r'[a-z0-9][a-z0-9:-]{5,100}', key) or not isinstance(row, dict):
            continue
        fact = 'revisado:' + key
        duplicates = row.get('dedup', [])
        if not isinstance(duplicates, list) or not all(isinstance(d, str) for d in duplicates):
            continue
        if fact in facts or any(d in facts for d in duplicates):
            continue
        scope = row.get('scope')
        brazil = scope in BR_SCOPES
        international = scope in INTL_SCOPES
        if scope not in SCOPES | BR_SCOPES | INTL_SCOPES or row.get('completed') is not True:
            continue
        if brazil and row.get('major_national_impact') is not True:
            continue
        if international and row.get('major_international_impact') is not True:
            continue
        at = row.get('event_at')
        if type(at) is not int or not now-DAY <= at <= now:
            continue
        sources = row.get('sources')
        if not isinstance(sources, list) or not sources or not all(isinstance(s, str) and host(s) for s in sources):
            continue
        labels = [verified_link(url) for url in sources]
        confirmed = bool(row.get('independent') is True and
                         len({host(url) for url in sources}) >= 2 and
                         len({label for label in labels if label}) >= 2 and labels[0])
        if brazil and not confirmed and row.get('primary_verified') is True:
            primary = urlsplit(sources[0])
            confirmed = bool(labels[0] and (host(sources[0]) in PRIMARY_BR or (
                host(sources[0]) == 'gov.br' and primary.path.startswith(('/fazenda/', '/defesa/', '/esg/'))
            )))
        osint = scope in SCOPES and row.get('osint_reviewed') is True
        if not confirmed and not osint:
            continue
        codes = row.get('countries')
        body = row.get('text')
        marker = row.get('marker', '' if international else '⚡')
        if (not isinstance(codes, list) or len(codes) > 3 or len(codes) < 1
            or not all(isinstance(c, str) and re.fullmatch(r'[A-Z]{2}', c) for c in codes)
            or marker not in ({'', '⚡', '💥'} if international else {'⚡', '💥'}) or not isinstance(body, str)
            or not body.strip() or '\n' in body or '\r' in body or re.search(r'https?://|<|>|\bFonte:', body, re.I)):
            continue
        if brazil and codes[0] != 'BR':
            continue
        if not confirmed:
            # Preserve uncertainty in the submitted prose, not in a source label.
            plain = norm(body.replace('*', ''))
            if not re.search(r'\b(?:teria(?:m)?|ha relatos de|foi (?:relatad[oa]|ouvid[oa]|vist[oa])|foram (?:relatad[oa]s|ouvid[oa]s|vist[oa]s)|ainda nao (?:foi|foram) confirmad[oa]s?)\b', plain):
                continue
            marker = '⚡'
        flags = [flag(c) for c in codes]
        if brazil:
            prefix = ''.join(flags)
        else:
            prefix = marker.join(flags[:2])+''.join(flags[2:]) if len(flags)>1 else flags[0]+marker
        prefix += ' — '
        urgent = 'URGENTE: ' if row.get('urgent') is True else ''
        label = labels[0] if confirmed else ''
        if len((prefix+urgent+body+(' Segundo '+label+'.' if confirmed else '')).encode('utf-16-le'))//2>550:
            continue
        article = html.escape(body)
        article = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>',article)
        article = prefix+('<b>'+urgent.rstrip()+'</b> ' if urgent else '')+article
        if confirmed:
            article += ' Segundo <a href="'+html.escape(sources[0],quote=True)+'">'+html.escape(label)+'</a>.'
        valid.append((at, fact, article, duplicates))
    for _, fact, article, duplicates in sorted(valid, key=lambda x: (-x[0], x[1])):
        yield fact, article, duplicates
