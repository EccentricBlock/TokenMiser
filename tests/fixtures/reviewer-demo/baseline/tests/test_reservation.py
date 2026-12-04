import unittest
from reservation import reserve


class ReservationTests(unittest.TestCase):
    def test_normal(self):
        account = {'tenant': 'a', 'available': 10}
        self.assertTrue(reserve(account, 'a', 3))
        self.assertEqual(7, account['available'])
