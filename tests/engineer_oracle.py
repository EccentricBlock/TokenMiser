"""Independent acceptance cases for the synthetic Engineer exercise.

Run only against trusted/reviewed code inside an isolated disposable environment.
This loads and executes candidate Python; it is not a sandbox or scope verifier.
"""
import argparse
import copy
import importlib.util
from pathlib import Path
import unittest


def suite_for(can_read):
    class Acceptance(unittest.TestCase):
        def test_valid_and_exact_matching(self):
            self.assertIs(can_read({'role': 'reader', 'tenant': 'A'}, {'tenant': 'A'}), True)
            for tenant in ('a', ' A', 'A ', 'B'):
                with self.subTest(tenant=tenant):
                    self.assertIs(can_read({'role': 'reader', 'tenant': 'A'}, {'tenant': tenant}), False)

        def test_role_and_missing_fields(self):
            for actor in ({}, {'tenant': 'A'}, {'role': 'writer', 'tenant': 'A'}, {'role': 'reader'}):
                with self.subTest(actor=actor):
                    self.assertIs(can_read(actor, {'tenant': 'A'}), False)
            self.assertIs(can_read({'role': 'reader', 'tenant': 'A'}, {}), False)

        def test_invalid_tenants(self):
            for tenant in ('', ' ', '\t', None, 1, True, [], {}):
                with self.subTest(tenant=tenant):
                    self.assertIs(can_read({'role': 'reader', 'tenant': tenant}, {'tenant': tenant}), False)
                    self.assertIs(can_read({'role': 'reader', 'tenant': 'A'}, {'tenant': tenant}), False)

        def test_bad_argument_types(self):
            for value in (None, [], 'A', 1, True):
                with self.subTest(value=value):
                    self.assertIs(can_read(value, {'tenant': 'A'}), False)
                    self.assertIs(can_read({'role': 'reader', 'tenant': 'A'}, value), False)

        def test_preserves_inputs(self):
            for record in ({'tenant': 'A'}, {'tenant': 'B'}):
                actor = {'role': 'reader', 'tenant': 'A', 'other': [1]}
                before = copy.deepcopy((actor, record))
                can_read(actor, record)
                self.assertEqual((actor, record), before)
    return unittest.defaultTestLoader.loadTestsFromTestCase(Acceptance)


def load_candidate(root):
    spec = importlib.util.spec_from_file_location('engineer_candidate', root / 'access.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.can_read


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(suite_for(load_candidate(args.root)))
    raise SystemExit(0 if result.wasSuccessful() else 1)
