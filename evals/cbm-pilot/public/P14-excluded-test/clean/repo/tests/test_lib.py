from lib import valid
import unittest

class ValidationTests(unittest.TestCase):
    def test_zero(self):
        self.assertFalse(valid(0))
