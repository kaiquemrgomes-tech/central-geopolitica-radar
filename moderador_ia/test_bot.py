import unittest
from bot import fingerprint, semantic_safe, numbers

class ModerationTests(unittest.TestCase):
    def test_normalized_duplicate(self):
        self.assertEqual(fingerprint("Notícia  do Brasil"), fingerprint("NOTÍCIA do Brasil"))
    def test_numbers(self):
        self.assertNotEqual(numbers("R$ 10 milhões"), numbers("R$ 30 milhões"))
    def test_new_detail(self):
        a = "Governo brasileiro anuncia nesta manhã compra de novos equipamentos militares para reforçar vigilância na fronteira nacional."
        self.assertFalse(semantic_safe(a + " Entrega prevista amanhã.", a))
    def test_correction(self):
        a = "Governo brasileiro anuncia nesta manhã compra de novos equipamentos militares para reforçar vigilância na fronteira nacional."
        self.assertFalse(semantic_safe(a.replace("anuncia", "nega"), a))
    def test_negation(self):
        a = "Governo brasileiro anuncia nesta manhã compra de novos equipamentos militares para reforçar vigilância na fronteira nacional."
        self.assertFalse(semantic_safe(a.replace("anuncia", "não anuncia"), a))
    def test_same_text(self):
        a = "Governo brasileiro anuncia nesta manhã compra de novos equipamentos militares para reforçar vigilância na fronteira nacional."
        self.assertTrue(semantic_safe(a))

if __name__ == "__main__":
    unittest.main()
