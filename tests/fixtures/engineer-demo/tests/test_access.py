import unittest
from access import can_read


class ExistingTests(unittest.TestCase):
    def test_reader(self):
        self.assertTrue(can_read({'role': 'reader', 'tenant': 'A'}, {'tenant': 'A'}))

    def test_non_reader(self):
        self.assertFalse(can_read({'role': 'writer', 'tenant': 'A'}, {'tenant': 'A'}))
