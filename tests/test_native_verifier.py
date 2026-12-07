import json
from datetime import datetime, timezone
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape

from bot import empty, ingest, ready, run
from editorial import classify, render
from feeds import Article
from native_sources import parse_copom, parse_native

NOW=int(datetime(2026, 12, 7, 15, tzinfo=timezone.utc).timestamp())
STAMP='Mon, 07 Dec 2026 14:45:00 -0000'
CAM='https://www.camara.leg.br/noticias/12345-orcamento-aprovado'
G1='https://g1.globo.com/mundo/noticia/2026/12/07/paises-assinam-acordo.ghtml'
T='Congresso aprova Orçamento de 2027'
L='O Congresso Nacional aprovou nesta segunda-feira (7) o Orçamento da União de 2027.'
D='Brasil e Japão assinam acordo comercial'
D_LEAD='Brasil e Japão assinaram nesta segunda-feira (7) um acordo comercial.'

def rss(url,title,text,stamp=STAMP,field='content:encoded'):
    return (f'<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item>'
            f'<title>{escape(title)}</title><link>{escape(url)}</link><pubDate>{stamp}</pubDate>'
            f'<{field}>{escape(text)}</{field}></item></channel></rss>').encode()

def copom(title='283ª reunião - Copom reduz a taxa Selic para 12,50% a.a.', date='2026-12-07'):
    return json.dumps({'conteudo':[{'nro_reuniao':283, 'dataReferencia':date, 'titulo':title}]}).encode()

def staged(*a):
    st=empty()
    st['baseline'].update(br=NOW-3500)
    fs={}
    for article in a:
        fs.setdefault(article.feed,[]).append(article)
        st['baseline'][article.feed]=NOW-3500
    ingest(st,fs,None,NOW)
    return st

def eligible(st, fast=True):
    return list(ready(st,NOW,checked={},urgent_only=fast,policy_v2=True))

class NativeVerificationTests(unittest.TestCase):
    def test_camara_has_original_link_and_no_manual_queue(self):
        a,=parse_native(rss(CAM,T,f'<p>{L}</p>'),'native_camara',NOW)
        key,c,src=eligible(staged(a))[0]
        self.assertEqual(key,'br:BR:orcamento-2027')
        self.assertEqual(src['url'],CAM)
        self.assertIn('Congresso Nacional',render(c,src))

    def test_publication_date_or_unrelated_date_is_not_evidence(self):
        for text in [
            'O Congresso Nacional aprovou o Orçamento da União de 2027.',
            'O Congresso Nacional aprovou o Orçamento da União de 2027. Um deputado falou na segunda-feira (7).',
            'O Congresso Nacional aprovou nesta segunda-feira (7) o Orçamento da União de 2026.',
            'O Congresso Nacional aprovou na quinta-feira (3) o Orçamento da União de 2027.',
        ]:
            with self.subTest(text=text):
                a,=parse_native(rss(CAM,T,f'<p>{text}</p>'),'native_camara',NOW)
                self.assertFalse(eligible(staged(a)))

    def test_committee_and_hypothetical_votes_are_not_eligible(self):
        for title in ['Comissão aprova Orçamento de 2027',
                      'Congresso deve aprovar Orçamento de 2027',
                      'Congresso pode aprovar Orçamento de 2027']:
            a,=parse_native(rss(CAM,title,f'<p>{L}</p>'),'native_camara',NOW)
            self.assertIsNone(classify(a))

    def test_reject_unapproved_destination_and_wire_reprint(self):
        for url in ['http://www.camara.leg.br/noticias/12345-abc','https://www.camara.leg.br.evil.example/noticias/12345-abc','https://www.camara.leg.br/redirect?url=evil','https://bad@www.camara.leg.br/noticias/12345-abc']:
            self.assertFalse(parse_native(rss(url,T,f'<p>{L}</p>'),'native_camara',NOW))
        self.assertFalse(parse_native(rss(CAM,T,f'<p>{L} Reuters.</p>'),'native_camara',NOW))

    def test_international_civilian_story_requires_two_origins(self):
        a,=parse_native(rss(G1,D,D_LEAD,field='description'),'native_globo_mundo',NOW)
        self.assertFalse(eligible(staged(a),fast=False))
        b=Article('b','pt','Japão e Brasil firmaram acordo comercial nesta segunda-feira (7)','reuters','Reuters','https://news.google.com/rss/articles/b',NOW-120)
        _,c,src=eligible(staged(a,b),fast=False)[0]
        self.assertEqual(c.kind,'acordo-comercial')
        self.assertEqual(src['url'],G1)

    def test_copom_checked_through_same_watch_and_receipt(self):
        a,=parse_copom(copom(),NOW)
        st=empty()
        st['baseline'].update(br=NOW-3500,native_bcb=NOW-3500)
        st['last_normal']=NOW-10
        with patch('bot.collect',return_value=({'native_bcb':[a]},None)),patch('bot.read_state',return_value=st),patch('bot.persist'),patch('bot.time.time',return_value=NOW),patch('bot.editorial_dates',return_value={}),patch('bot.reviewed_media',return_value=(None,False)),patch('bot.Telegram') as tg:
            tg.return_value.publish.return_value=321
            run('watch')
            run('watch')
        tg.return_value.publish.assert_called_once()
        self.assertIn('<b>12,5%</b>',tg.return_value.publish.call_args.args[0])
        self.assertEqual(st['receipts'][0]['message_id'],321)
        self.assertEqual(st['last_normal'],NOW-10)

    def test_copom_omits_old_future_or_unchanged(self):
        self.assertFalse(parse_copom(copom(date='2026-12-05'),NOW))
        self.assertFalse(parse_copom(copom(date='2026-12-08'),NOW))
        self.assertFalse(parse_copom(copom(title='Copom mantém a taxa Selic em 12,50% a.a.'),NOW))

    def test_new_native_feed_gets_silent_baseline(self):
        a,=parse_copom(copom(),NOW)
        st=empty()
        ingest(st,{'native_bcb':[a]},None,NOW)
        self.assertFalse(eligible(st))
        self.assertIn(a.uid,st['seen'])
