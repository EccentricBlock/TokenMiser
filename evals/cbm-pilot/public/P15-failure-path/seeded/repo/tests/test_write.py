from write import apply
import unittest

class DenialTests(unittest.TestCase):
    def test_denied(self):
        state = []
        self.assertFalse(apply(state, False))
        self.assertEqual([], state)
