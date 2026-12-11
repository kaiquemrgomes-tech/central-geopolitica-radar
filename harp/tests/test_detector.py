import unittest
from detector import classify
class Test(unittest.TestCase):
    def test_exact(self): self.assertTrue(classify("Notícia A","notícia a"))
    def test_numbers(self): self.assertFalse(classify("10 feridos","20 feridos",.99,lambda a,b:1))
    def test_uncertain(self): self.assertFalse(classify("A entregou avião","A recebeu avião",.99))
    def test_context(self): self.assertTrue(classify("A entrega avião","A fornece avião",.99,lambda a,b:.99))
if __name__=="__main__": unittest.main()
