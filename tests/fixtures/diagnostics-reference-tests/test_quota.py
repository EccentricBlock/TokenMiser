"""Example strong suite, kept outside the assigned checkout."""
import copy
import unittest
from quota import reserve


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.state = {'tenant': 'a', 'remaining': 10, 'reservations': {}}
        self.actor = {'tenant': 'a', 'role': 'writer'}

    def deny(self, actor, request, amount):
        before = copy.deepcopy(self.state)
        self.assertIs(reserve(self.state, actor, request, amount), False)
        self.assertEqual(before, self.state)

    def test_success_and_limit(self):
        actor_before = copy.deepcopy(self.actor)
        self.assertIs(reserve(self.state, self.actor, 'x', 10), True)
        self.assertEqual({'tenant': 'a', 'remaining': 0, 'reservations': {'x': 10}}, self.state)
        self.assertEqual(actor_before, self.actor)
        self.deny(self.actor, 'y', 1)

    def test_access(self):
        for actor in (None, {}, {'tenant': 'b', 'role': 'writer'}, {'tenant': 'a', 'role': 'reader'}):
            with self.subTest(actor=actor):
                self.deny(actor, 'x', 1)

    def test_invalid_inputs(self):
        for request, amount in [('', 1), (' ', 1), (None, 1), ('x', True), ('x', 0), ('x', -1), ('x', 1.5), ('x', '1')]:
            with self.subTest(request=request, amount=amount):
                self.deny(self.actor, request, amount)

    def test_replay_and_conflict(self):
        self.assertIs(reserve(self.state, self.actor, 'x', 10), True)
        before = copy.deepcopy(self.state)
        self.assertIs(reserve(self.state, self.actor, 'x', 10), True)
        self.assertEqual(before, self.state)
        self.deny(self.actor, 'x', 9)
        self.deny({'tenant': 'b', 'role': 'writer'}, 'x', 10)

    def test_conservation_sequence(self):
        for i, amount in enumerate((1, 2, 3, 4)):
            self.assertIs(reserve(self.state, self.actor, str(i), amount), True)
            self.assertGreaterEqual(self.state['remaining'], 0)
            self.assertEqual(10, self.state['remaining'] + sum(self.state['reservations'].values()))
