import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import URLError

import bot
from editorial import classify,render
from feeds import Article,archive_ids,parse_rss,rss_url,QUERIES
NOW=2_000_000
URL='https://news.google.com/rss/articles/example'
IMPACT='Após ataque do Irã contra Israel, explosão atingiu infraestrutura crítica e causou danos significativos'
RESCUE='Após ataque do Irã contra Israel, civis foram resgatados'
NORMAL='Irã e Israel assinam um acordo de cessar-fogo'
def a(uid,title=IMPACT,group='ap',date=NOW,feed='pt'):
    return Article(uid,feed,title,group,group.upper(),URL,date)
def pair(title=IMPACT,tag='x',date=NOW):
    return [a(tag+'1',title,date=date),a(tag+'2',title,'reuters',date)]
def state():
    st=bot.empty()
    st['baseline']['pt']=NOW-100
    return st

class Tests(unittest.TestCase):
    def test_feeds(self):
        xml=b'<rss><channel><item><guid>a</guid><title>Example - Reuters</title><source url="https://www.reuters.com">Reuters</source><link>https://news.google.com/rss/articles/a</link><pubDate>Sun, 06 Dec 2026 15:00:00 GMT</pubDate></item></channel></rss>'
        x=parse_rss(xml,'en')[0]
        self.assertEqual((x.group,x.title),('reuters','Example'))
        self.assertIn('ceid=BR%3Apt-419',rss_url(QUERIES['br']))
        self.assertIn('hl=en-US',rss_url(QUERIES['en']))
    def test_archive_does_not_keep_live_items(self):
        ids=archive_ids(b'<a href="/tweets/one">Missile launch ongoing</a><a href="/tweets/two">Weekly summary: explosions</a>')
        self.assertEqual(len(ids),1)
        self.assertRegex(next(iter(ids)),r'^[a-f0-9]{64}$')
    def test_baseline_and_dates(self):
        st=bot.empty()
        bot.ingest(st,{'pt':pair()},None,NOW,True)
        self.assertEqual(len(st['seen']),2)
        self.assertEqual(list(bot.ready(st,NOW)),[])
        bot.ingest(st,{'pt':pair(tag='old',date=NOW-1)},None,NOW+30)
        self.assertFalse(st['pool'])
    def test_independence_and_rate_limit(self):
        st=state()
        bot.ingest(st,{'pt':[a('a',NORMAL),a('b',NORMAL)]},None,NOW)
        self.assertEqual(list(bot.ready(st,NOW)),[])
        bot.ingest(st,{'pt':[a('c',NORMAL,'reuters')]},None,NOW)
        self.assertEqual(len(list(bot.ready(st,NOW))),1)
        st['last_normal']=NOW-1
        self.assertEqual(list(bot.ready(st,NOW)),[])
        self.assertEqual(list(bot.ready(st,NOW+1798)),[])
        self.assertEqual(len(list(bot.ready(st,NOW+1799))),1)
    def test_excludes_speculation_and_operational_posts(self):
        for title in ['Missile launch ongoing', 'Após ataque do Irã contra Israel, suposta explosão atingiu edifício','Após ataque do Irã contra Israel, explosão atingiu base militar']:
            self.assertIsNone(classify(a('a',title)))
    def test_format(self):
        c=classify(a('x'))
        self.assertEqual(c.codes,('IR','IL'))
        msg=render(c,dict(url=URL,label='<Reuters>'),True)
        self.assertTrue(msg.startswith('🇮🇷💥🇮🇱 — <b>URGENTE:</b>'))
        self.assertIn('&lt;Reuters&gt;',msg)
        self.assertEqual(msg.count('<a '),1)
        self.assertNotIn('edifício',msg)
        self.assertIn('não do ocorrido',msg)
    def test_official_and_disagreement(self):
        st=state()
        st['baseline']['br']=NOW-100
        bot.ingest(st,{'br':[a('s','STF condena réu por tentativa de golpe','stf',feed='br')]},None,NOW)
        self.assertEqual(len(list(bot.ready(st,NOW))),1)
        st=state()
        bot.ingest(st,{'pt':[a('i'),a('j',RESCUE,'reuters')]},None,NOW)
        self.assertEqual(list(bot.ready(st,NOW)),[])
    def test_full_scan_dedup_and_reply(self):
        with TemporaryDirectory() as d, patch.object(bot,'STATE',Path(d)/'state.json'), patch.object(bot,'Telegram') as tg, patch.object(bot,'reviewed_media',return_value=(None,False)), patch.object(bot,'editorial_dates',return_value={'ataque:IR:IL:impacto':{'event_at':NOW,'source_url':URL}}):
            bot.persist(state())
            tg.return_value.publish.side_effect=[10,11]
            with patch.object(bot,'collect',return_value=({'pt':pair()},None)), patch.object(bot.time,'time',return_value=NOW):
                bot.run('scan')
                bot.run('scan')
            with patch.object(bot,'collect',return_value=({'pt':pair(RESCUE,'r',NOW+10)},None)), patch.object(bot.time,'time',return_value=NOW+10):
                bot.run('scan')
            self.assertEqual(tg.return_value.publish.call_count,1)
            self.assertEqual(bot.read_state()['chains']['ataque:IR:IL']['message_id'],10)
    def test_ambiguous_delivery_halts(self):
        with TemporaryDirectory() as d, patch.object(bot,'STATE',Path(d)/'state.json'), patch.object(bot,'Telegram') as tg, patch.object(bot,'reviewed_media',return_value=(None,False)), patch.object(bot,'editorial_dates',return_value={'ataque:IR:IL:impacto':{'event_at':NOW,'source_url':URL}}), patch.object(bot,'collect',return_value=({'pt':pair()},None)),patch.object(bot.time,'time',return_value=NOW):
            bot.persist(state())
            tg.return_value.publish.side_effect=bot.Stop('timeout')
            with self.assertRaises(bot.Stop): bot.run('scan')
            self.assertIsNotNone(bot.read_state()['pending'])
            with self.assertRaisesRegex(bot.Stop,'pendente'): bot.run('scan')
            self.assertEqual(tg.return_value.publish.call_count,1)
    def test_news_requires_event_date_and_urgent_mode(self):
        st=state()
        bot.ingest(st,{'pt':pair()},None,NOW)
        self.assertEqual(list(bot.ready(st,NOW,checked={})),[])
        self.assertEqual(list(bot.ready(st,NOW,checked={'ataque:IR:IL:impacto':{'event_at':NOW-90000,'source_url':URL}})),[])
        self.assertEqual(len(list(bot.ready(st,NOW,checked={'ataque:IR:IL:impacto':{'event_at':NOW-60,'source_url':URL}},urgent_only=True))),1)
        st=state()
        bot.ingest(st,{'pt':pair(NORMAL)},None,NOW)
        c=classify(a('n',NORMAL))
        self.assertEqual(list(bot.ready(st,NOW,checked={c.key:{'event_at':NOW-60,'source_url':URL}},urgent_only=True)),[])
        self.assertIsNone(bot.event_time('Publicado em 2026-12-06 13:00 UTC'))
        self.assertEqual(bot.event_time('Aconteceu em 2026-12-06 13:00 UTC'),bot.event_time('Aconteceu em 2026-12-06 10:00 BRT'))

    def test_scheduled_scan_uses_publication_time_when_event_time_missing(self):
        st=state()
        bot.ingest(st,{'pt':pair(NORMAL)},None,NOW)
        c=classify(a('n',NORMAL))
        rows=lambda now, checked: list(bot.ready(st,now,checked=checked,require_event_time=False))
        self.assertEqual(len(rows(NOW,{})),1)
        self.assertEqual(rows(NOW+bot.DAY+1,{}),[])
        self.assertEqual(rows(NOW,{c.key:{'event_at':NOW-bot.DAY-1,'source_url':URL}}),[])

    def test_v2_date_and_us_only_exception(self):
        st=state()
        bot.ingest(st,{'pt':pair()},None,NOW)
        self.assertEqual(list(bot.ready(st,NOW,checked={},policy_v2=True)),[])
        grant={'ataque:IR:IL:impacto': {'event_at':NOW,'source_url':'https://www.reuters.com/world/example/'}}
        self.assertEqual(list(bot.ready(st,NOW,checked=grant,urgent_only=True,policy_v2=True)),[])
        rows=list(bot.ready(st,NOW,checked=grant,policy_v2=True))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][2]['label'],'Reuters')
        self.assertNotIn('\n',render(rows[0][1],rows[0][2],True))

    def test_explicit_day_of_event(self):
        stamp=1796572800  # 6 Dec 2026, 13h BRT
        self.assertIsNotNone(bot.title_event_time('STF formou maioria neste domingo (6)',stamp))
        self.assertIsNone(bot.title_event_time('Publicado neste domingo (6)',stamp))
        self.assertIsNone(bot.title_event_time('STF formou maioria neste domingo (13)',stamp))

    def test_telegram_requests(self):
        api=bot.Telegram.__new__(bot.Telegram)
        api.base='https://example.invalid/'
        api.chat=bot.CHANNEL
        class Http:
            req=None
            def open(self,request,timeout):
                self.req=request
                return io.BytesIO(b'{"ok":true,"result":{"message_id":99}}')
        api.http=Http()
        api.chat='@fixture'
        self.assertEqual(api.publish('texto',12),99)
        data=json.loads(api.http.req.data)
        self.assertEqual(data['reply_parameters']['message_id'],12)
        self.assertEqual(data['parse_mode'],'HTML')
        with TemporaryDirectory() as d:
            for kind,suffix,method in [('photo','.jpg','sendPhoto'),('video','.mp4','sendVideo')]:
                media=Path(d)/('synthetic'+suffix)
                media.write_bytes(b'fixture')
                self.assertEqual(api.publish('legenda',media=(kind,media)),99)
                self.assertTrue(api.http.req.full_url.endswith(method))
                self.assertIn(b'name="caption"',api.http.req.data)
    def test_credentials_not_printed_in_error(self):
        api=bot.Telegram.__new__(bot.Telegram)
        api.base='https://example.invalid/a-fake-credential/'
        api.chat=bot.CHANNEL
        class Fail:
            def open(self,req,timeout):
                raise URLError(req.full_url)
        api.http=Fail()
        with self.assertRaises(bot.Stop) as e: api.publish('teste')
        self.assertNotIn('fake-credential',str(e.exception))
    def test_validate_read_only(self):
        api=bot.Telegram.__new__(bot.Telegram)
        api.chat=bot.CHANNEL
        with patch.object(api,'call',side_effect=[{'id':7,'username':'ExampleBot'},{'id':-100,'type':'channel'},{'status':'administrator','can_post_messages':True}]) as mocked:
            self.assertEqual(api.validate(),'ExampleBot')
            self.assertEqual([call.args[0] for call in mocked.call_args_list],['getMe','getChat','getChatMember'])

if __name__=='__main__': unittest.main()
