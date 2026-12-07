import unittest
from bot import verified_link
from feeds import PUBLISHERS

class AxiosSourceTests(unittest.TestCase):
    def test_axios_original_domain(self):
        self.assertEqual(PUBLISHERS['axios.com'], ('axios', 'Axios'))
        self.assertEqual(verified_link('https://www.axios.com/2026/12/06/example'), 'Axios')
        self.assertIsNone(verified_link('https://axios.com.example.net/article'))
