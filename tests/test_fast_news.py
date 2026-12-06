import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from bot import verified_link
from fast_news import reviewed_fast

class FastNewsTests(unittest.TestCase):
    def setUp(self):
        self.now=1800000000
        self.row=dict(scope='petroleiro',completed=True,independent=True,event_at=self.now-300,
                      countries=['OM'],marker='⚡',text='Um **petroleiro** foi atacado.',
                      sources=['https://www.reuters.com/world/example','https://apnews.com/article/example'],
                      dedup=['ataque:OM:impacto'])

    def queue(self,row,facts=None):
        with TemporaryDirectory() as td:
            p=Path(td)/'queue.json'
            p.write_text(json.dumps({'petroleiro-exemplo':row}))
            return list(reviewed_fast(self.now,facts or {},verified_link,p))

    def test_verified_categories(self):
        for category in ('petroleiro','oriente-medio','russia-ucrania-europa'):
            out=self.queue(dict(self.row,scope=category))
            self.assertEqual(len(out),1)
            self.assertIn('<b>petroleiro</b>',out[0][1])

    def test_never_publish_unverified_or_outside_scope(self):
        for patch in (dict(completed=False),dict(independent=False),dict(scope='outro'),
                      dict(event_at=self.now-90000),dict(event_at=self.now+60),
                      dict(sources=['https://www.reuters.com/world/a','https://www.reuters.com/world/b']),
                      dict(sources=['https://www.reuters.com/world/a','https://sh1n.org/tweets/1']),
                      dict(text='Em andamento\nassim')):
            self.assertEqual(self.queue(dict(self.row,**patch)),[])

    def test_dedup_across_lanes(self):
        for key in ('revisado:petroleiro-exemplo','ataque:OM:impacto'):
            self.assertEqual(self.queue(self.row,{key:self.now}),[])

    def test_osint_reviewed_report_stays_unconfirmed_and_has_no_link(self):
        row=dict(self.row,independent=False,osint_reviewed=True,marker='💥',
                 sources=['https://sh1n.org/tweets/example'],
                 text='Um petroleiro **teria sido atingido**.')
        result=self.queue(row)
        self.assertEqual(len(result),1)
        self.assertIn('⚡',result[0][1])
        self.assertIn('teria sido atingido',result[0][1])
        self.assertNotIn('OSINT',result[0][1])
        self.assertEqual(self.queue(dict(row,text='Um petroleiro foi atingido.')),[])
        self.assertNotIn('href',result[0][1])
        self.assertEqual(self.queue(dict(row,completed=False)),[])
        self.assertEqual(self.queue(dict(row,osint_reviewed=False)),[])

    def test_high_impact_brazil_only(self):
        row=dict(self.row,scope='brasil-economia',countries=['BR'],major_national_impact=True,
                 independent=False,primary_verified=True,text='A Fazenda anunciou uma nova medida fiscal.',
                 sources=['https://www.gov.br/fazenda/pt-br/noticias/exemplo'])
        case=self.queue(row)
        self.assertEqual(len(case),1)
        self.assertTrue(case[0][1].startswith('🇧🇷 — '))
        self.assertIn('Ministério da Fazenda',case[0][1])
        self.assertEqual(self.queue(dict(row,major_national_impact=False)),[])
        self.assertEqual(self.queue(dict(row,primary_verified=False,osint_reviewed=True)),[])
        self.assertEqual(self.queue(dict(row,countries=['US'])),[])

    def test_verified_international_fast_news_only_if_high_impact(self):
        row=dict(self.row,scope='defesa-internacional',countries=['FR','DE'],marker='',
                 text='França e Alemanha assinaram um acordo de defesa.',
                 major_international_impact=True)
        case=self.queue(row)
        self.assertEqual(len(case),1)
        self.assertTrue(case[0][1].startswith('🇫🇷🇩🇪 — '))
        self.assertEqual(self.queue(dict(row,major_international_impact=False)),[])
        self.assertEqual(self.queue(dict(row,independent=False,osint_reviewed=True)),[])
