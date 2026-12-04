import unittest
from quota import reserve


class QuotaTests(unittest.TestCase):
    def test_basic_reservation(self):
        state = {'tenant': 'a', 'remaining': 10, 'reservations': {}}
        self.assertTrue(reserve(state, {'tenant': 'a', 'role': 'writer'}, 'x', 3))
        self.assertEqual(7, state['remaining'])
