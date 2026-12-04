"""Regression checks for agent failure reporting and lifecycle."""
import json
import shutil
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import test_install as helpers
import diagnostics_oracle as oracle

I, BASE = helpers.I, helpers.BASE


class IncidentInstallerTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot


    def test_rule_available_in_both_locations_and_all_agent_bodies(self):
        for option, rule_path in (('--update-agents-md', 'AGENTS.md'), ('--claude-rule', I.RULE)):
            self.run_cli('install', option)
            text = (self.root / rule_path).read_text()
            self.assertEqual(1, text.count('- Agent diagnostics and debugging.'))
            for term in ('including the orchestrator', 'including recovered failures', 'minimal redacted reproduction', 'missing/invalid/aborted child results', 'persistence unconfirmed'):
                self.assertIn(term, text)
            for rel in (helpers.AGENT, I.ENGINEER, I.DIAGNOSTICS, I.DIAGNOSTICS_ADVANCED):
                body = (self.root / rel).read_text().split('---', 2)[2]
                self.assertIn('## Agent/runtime incidents', body)
                self.assertIn('minimal redacted reproduc', body)
                self.assertIn('Parent' if rel == helpers.AGENT else 'requester', body)
            self.run_cli('check')
        self.assertFalse((self.root / 'AGENTS.md').exists())


class OracleIdentityTests(unittest.TestCase):
    def test_same_count_changed_test_identity_is_invalid(self):
        # A candidate suite may select a different test depending on subject behaviour.
        # The same count and assertion failure are not sufficient to credit a kill.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'test_identity.py').write_text('''import inspect, unittest, quota
class T(unittest.TestCase):
    def test_reference(self): pass
    def test_changed(self): self.fail('not the same test')
def load_tests(loader, tests, pattern):
    mutated = 'or False' in inspect.getsource(quota.reserve)
    return unittest.TestSuite([T('test_changed' if mutated else 'test_reference')])
''')
            result = oracle.evaluate(p)
            self.assertEqual('pass', result['reference']['status'])
            self.assertEqual('invalid', result['tenant_bypass']['status'])
            self.assertEqual(result['reference']['count'], result['tenant_bypass']['count'])
            self.assertNotEqual(result['reference']['ids'], result['tenant_bypass']['ids'])

    def test_reject_linked_fixture_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'suite').mkdir()
            (p / 'outside.py').write_text('raise RuntimeError("must not execute")')
            (p / 'suite/test_link.py').symlink_to(p / 'outside.py')
            with self.assertRaises(ValueError):
                oracle.evaluate(p / 'suite')
            (p / 'alias').symlink_to(p / 'suite', target_is_directory=True)
            with self.assertRaises(ValueError):
                oracle.evaluate(p / 'alias')

    def test_duplicate_test_ids_are_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'test_duplicate.py').write_text('''import unittest
class T(unittest.TestCase):
    def test_x(self): pass
def load_tests(loader, tests, pattern):
    return unittest.TestSuite([T('test_x'), T('test_x')])
''')
            self.assertEqual('invalid', oracle.evaluate(p)['reference']['status'])
