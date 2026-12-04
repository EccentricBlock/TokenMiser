"""Independent Engineer fixture oracle."""
import io
import json
import shutil
import unittest
from unittest.mock import patch
import test_install as helpers
import engineer_oracle as oracle

I, BASE, AGENT, RULE = helpers.I, helpers.BASE, helpers.AGENT, helpers.RULE


class OracleTests(unittest.TestCase):
    def test_detects_deliberately_defective_fixture(self):
        candidate = oracle.load_candidate(BASE / 'tests/fixtures/engineer-demo')
        result = unittest.TextTestRunner(stream=io.StringIO()).run(oracle.suite_for(candidate))
        self.assertFalse(result.wasSuccessful())
        self.assertEqual(5, result.testsRun)
        self.assertTrue(result.failures)
        self.assertTrue(result.errors)

    def test_accepts_reference_behaviour(self):
        def reference(actor, record):
            if not isinstance(actor, dict) or not isinstance(record, dict):
                return False
            a, b = actor.get('tenant'), record.get('tenant')
            return (actor.get('role') == 'reader' and isinstance(a, str) and isinstance(b, str)
                    and bool(a.strip()) and bool(b.strip()) and a == b)
        result = unittest.TextTestRunner(stream=io.StringIO()).run(oracle.suite_for(reference))
        self.assertTrue(result.wasSuccessful(), result.errors + result.failures)

    def test_rejects_fail_closed_but_broken_function(self):
        result = unittest.TextTestRunner(stream=io.StringIO()).run(oracle.suite_for(lambda a, b: False))
        self.assertFalse(result.wasSuccessful())
