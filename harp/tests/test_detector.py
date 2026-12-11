import unittest
from detector import classify, is_advertisement
class Test(unittest.TestCase):
    def test_exact(self): self.assertTrue(classify("Notícia A","notícia a"))
    def test_numbers(self): self.assertFalse(classify("10 feridos","20 feridos",.99,lambda a,b:1))
    def test_uncertain(self): self.assertFalse(classify("A entregou avião","A recebeu avião",.99))
    def test_context(self): self.assertTrue(classify("A entrega avião","A fornece avião",.99,lambda a,b:.99))
    def test_magfi(self): self.assertTrue(is_advertisement({"text":"Campanha MAGFI"}))
    def test_hidden_link(self): self.assertTrue(is_advertisement({"text":"Confira aqui","entities":[{"type":"text_link","url":"https://magfi.example/campanha"}]}))
    def test_paid(self): self.assertTrue(is_advertisement({"caption":"Parceria paga"}))
    def test_custom(self): self.assertTrue(is_advertisement({"text":"Marca X"},("Marca X",)))
    def test_news(self): self.assertFalse(is_advertisement({"text":"FAB recebe nova aeronave"}))
    def test_manual(self): self.assertTrue(is_advertisement({"text":"#harp_proteger"}))
if __name__=="__main__": unittest.main()
