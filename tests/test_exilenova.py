from datetime import datetime, timezone
import unittest
from feeds import exilenova_retrospective_count

class ExilenovaTests(unittest.TestCase):
    def test_only_retrospective_and_aged(self):
        now=datetime(2026,12,6,20,tzinfo=timezone.utc).timestamp()
        def post(i, time, caption):
            return f'<div class="tgme_widget_message" data-post="exilenova_plus/{i}"><div class="tgme_widget_message_text js-message_text">{caption}</div><time datetime="{time}"></time></div>'
        raw=''.join([
            post(1,'2026-12-06T16:00:00+00:00','Наслідки після атаки'),
            post(2,'2026-12-06T19:59:00+00:00','Пошкодження'),
            post(3,'2026-12-06T16:00:00+00:00','Пошкодження, атака триває'),
            post(4,'2026-12-04T16:00:00+00:00','Пошкодження'),
            post(5,'2026-12-06T16:00:00+00:00','Notícia sem ligação'),
        ]).encode()
        self.assertEqual(exilenova_retrospective_count(raw,now),1)
