import unittest
from unittest.mock import patch
from datetime import datetime, timezone

from bot import empty, ingest, ready, run
from feeds import Article

NOW = int(datetime(2026, 12, 7, 15, tzinfo=timezone.utc).timestamp())
EVENT = 'ocorreu em 2026-12-07 13:00 UTC'
POLITICS = ('br_politica_0', 'STF formou maioria a favor da Lei da Dosimetria')
ECONOMY = ('br_economia_0', 'Copom reduz a Selic para 12,50% ao ano')
DEFENSE = ('br_defesa_0', 'Brasil e França assinam acordo de cooperação em defesa para transferência de tecnologia')

def candidates(feed, titles, *, groups=('g1', 'cnn'), interval_clear=True, baseline=False, quick=False):
    st = empty()
    if not baseline:
        st['baseline'][feed] = NOW - 3000
    if not interval_clear:
        st['last_normal'] = NOW - 30
    articles = [
        Article(str(i), feed, title, group, group, 'https://news.google.com/rss/articles/fixture', NOW - 300 + i)
        for i, (title, group) in enumerate(zip(titles, groups))
    ]
    ingest(st, {feed: articles}, None, NOW)
    return list(ready(st, NOW, checked={}, urgent_only=quick, policy_v2=True))

class BrazilSelection(unittest.TestCase):
    def test_institutional_control(self):
        f, t = POLITICS
        self.assertEqual([c.kind for _, c, _ in candidates(f, [t + '; ' + EVENT, t + ': votação ' + EVENT])], ['dosimetria-maioria'])

    def test_material_economic_decision(self):
        f, t = ECONOMY
        found = candidates(f, [t + '; ' + EVENT, 'Banco Central corta a Selic para 12,5%; ' + EVENT], quick=True, interval_clear=False)
        self.assertEqual(len(found), 1)
        self.assertIn('12,5%', found[0][1].sentence)

    def test_public_bilateral_defense_agreement(self):
        f, t = DEFENSE
        found = candidates(f, [t + '; ' + EVENT, 'França e Brasil firmam acordo de defesa sobre transferência de tecnologia; ' + EVENT], quick=True)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][1].codes, ('BR', 'FR'))

    def test_does_not_promote_speculation_missing_date_or_single_group(self):
        f, t = ECONOMY
        self.assertFalse(candidates(f, [t, t]))
        self.assertFalse(candidates(f, [t + '; ' + EVENT, t + '; ' + EVENT], groups=('cnn','cnn')))
        self.assertFalse(candidates(f, ['Copom pode reduzir a Selic para 12,5%; ' + EVENT] * 2))

    def test_different_numbers_do_not_corroborate(self):
        f, t = ECONOMY
        self.assertFalse(candidates(f, [t + '; ' + EVENT, t.replace('12,50','13,50') + '; ' + EVENT]))

    def test_no_operational_or_routine_defense_headline(self):
        f, t = DEFENSE
        self.assertFalse(candidates(f, [t + ' em base militar; ' + EVENT] * 2))
        self.assertFalse(candidates(f, ['Brasil e França assinam acordo de defesa; ' + EVENT] * 2))

    def test_explicit_domestic_day_in_headlines(self):
        f, t = ECONOMY
        self.assertEqual(len(candidates(f, [
            t + ' nesta segunda-feira (7)',
            'Banco Central corta a Selic para 12,5% nesta segunda (7)',
        ])), 1)

    def test_exact_syndicated_copy_and_stale_fact_are_not_eligible(self):
        f, t = ECONOMY
        self.assertFalse(candidates(f, [t + '; ' + EVENT] * 2))
        old = EVENT.replace('12-07', '12-05')
        self.assertFalse(candidates(f, [t + '; ' + old, t + ', decisão ' + old]))

    def test_watch_entry_point_uses_the_existing_publisher_and_receipt(self):
        f, t = ECONOMY
        st = empty()
        st['baseline'].update(br=NOW - 3000, **{f: NOW - 3000})
        st['last_normal'] = NOW - 30
        items = [
            Article('a', f, t + '; ' + EVENT, 'exame', 'Exame', 'https://news.google.com/rss/articles/a', NOW - 200),
            Article('b', f, 'Banco Central cortou a Selic para 12,5%; ' + EVENT, 'forbes', 'Forbes Brasil', 'https://news.google.com/rss/articles/b', NOW - 100),
        ]
        with patch('bot.collect', return_value=({f: items}, None)), patch('bot.read_state', return_value=st), \
             patch('bot.persist'), patch('bot.time.time', return_value=NOW), patch('bot.editorial_dates', return_value={}), \
             patch('bot.reviewed_media', return_value=(None, False)), patch('bot.Telegram') as tg:
            tg.return_value.publish.return_value = 123
            run('watch')
            run('watch')
        tg.return_value.publish.assert_called_once()
        self.assertEqual(st['receipts'][0]['message_id'], 123)
        self.assertEqual(st['last_normal'], NOW - 30)
        self.assertIn('<b>12,5%</b>', tg.return_value.publish.call_args.args[0])

    def test_silent_baseline_is_preserved(self):
        f, t = ECONOMY
        self.assertFalse(candidates(f, [t + '; ' + EVENT] * 2, baseline=True))
