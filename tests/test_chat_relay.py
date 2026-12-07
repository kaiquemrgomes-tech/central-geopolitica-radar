import unittest
from relay_chat import validated

class ChatRelayTests(unittest.TestCase):
    def test_approved_copy(self):
        text = '🇧🇷 — <b>Notícia</b> confirmada.'
        self.assertEqual(validated({'html':text,'chat_confirmed':True}), (text,None))

    def test_refuse_unlogged_unsafe_or_oversize(self):
        with self.assertRaises(ValueError):
            validated({'html':'🇧🇷 — notícia'})
        with self.assertRaises(ValueError):
            validated({'html':'🇧🇷 — <script>não</script>','chat_confirmed':True})
        with self.assertRaises(ValueError):
            validated({'html':'🇧🇷 — '+ 'x'*600,'chat_confirmed':True})

    def test_optional_reply(self):
        body='🇧🇷 — <a href="https://example.com/nota">Desdobramento</a>.'
        self.assertEqual(validated({'html':body,'chat_confirmed':True,'reply_to':5}),(body,5))
