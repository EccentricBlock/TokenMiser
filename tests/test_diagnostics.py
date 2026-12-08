"""Diagnostics integration, current ownership and independent oracle checks."""
import json
import shutil
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import test_install as helpers
import test_shared_layout as layouts
import diagnostics_oracle as oracle

I, BASE, AGENT, RULE = helpers.I, helpers.BASE, helpers.AGENT, helpers.RULE


class DiagnosticsInstallerTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    shared = layouts.SharedLayoutTests.shared


    def test_exact_fixed_model_definitions(self):
        self.run_cli('install', '--all-mcp-tools')
        for rel, name, model in ((I.DIAGNOSTICS, 'Diagnostics', 'claude-sonnet-5-5'),
                                 (I.DIAGNOSTICS_ADVANCED, 'Diagnostics-Advanced', 'claude-opus-5-5')):
            text = (self.root / rel).read_text()
            front = text.split('---')[1]
            self.assertIn(f'name: {name}\n', front)
            self.assertIn(f'model: {model}\n', front)
            self.assertIn('effort: high\n', front)
            self.assertIn('permissionMode: default\n', front)
            self.assertIn('tools: Read, Grep, Glob, LSP, Edit, Write, Bash, Agent, ' + ', '.join(I.names({'server': 'codebase-memory-mcp', 'tools': list(I.MCP)}) + ['Skill','ToolSearch','ListSkills','SearchSkills']) + '\n', front)
            for term in ('maxTurns:', 'hooks:', 'memory:', 'isolation:', 'mcpServers:', 'skills:'):
                self.assertNotIn(term, front)
            self.assertNotIn('@DIAGNOSTICS_', text)
            self.assertIn('Never modify production source', text)
            self.assertIn('escalation is parent-managed', text)
        self.run_cli('check')

    def test_rule_contract_and_engineer_coordination(self):
        self.run_cli('install', '--update-agents-md')
        rule = (self.root / 'AGENTS.md').read_text()
        for item in ('require independent comprehensive', 'exclusive test paths', 'Only the immediate requester with explicit advanced-tier authority for scope/expenditure', 'no duplicate calls', 'report missing gates', 'Diagnostics-Advanced', 'Handoff.'):
            self.assertIn(item, rule)
        body = (self.root / I.ENGINEER).read_text()
        for item in ('require independent comprehensive Diagnostics', 'freeze overlapping', 'Diagnostics never patches production', 'original assignment explicitly authorises advanced-tier expenditure and scope'):
            self.assertIn(item, body)
        self.assertFalse((self.root / RULE).exists())


    def test_rejects_unowned_delegation_in_agents_md(self):
        self.write('AGENTS.md', next(line for line in I.delegation_text().splitlines() if line.startswith('- Diagnostics.')) + '\n')
        before = self.snapshot()
        self.run_cli('install', '--update-agents-md', expected=2)
        self.assertEqual(before, self.snapshot())



    def test_manifest_cannot_omit_advanced_agent(self):
        self.run_cli('install')
        p = self.root / I.STATE
        obj = json.loads(p.read_text())
        obj['files'].pop(I.DIAGNOSTICS_ADVANCED)
        p.write_text(json.dumps(obj))
        before = self.snapshot()
        self.run_cli('check', expected=2)
        self.assertEqual(before, self.snapshot())


class DiagnosticsOracleTests(unittest.TestCase):
    def test_weak_suite_passes_reference_but_misses_mutants(self):
        result = oracle.evaluate(oracle.BASE / 'tests')
        self.assertEqual('pass', result['reference']['status'])
        self.assertEqual('survived', result['tenant_bypass']['status'])
        self.assertEqual('survived', result['replay_double_charge']['status'])
        self.assertEqual('killed', result['deny_all']['status'])

    def test_reference_suite_rejects_all_planted_mutants(self):
        result = oracle.evaluate(BASE / 'tests/fixtures/diagnostics-reference-tests')
        self.assertEqual(set(oracle.MUTATIONS) | {'reference'}, set(result))
        self.assertEqual('pass', result['reference']['status'])
        self.assertTrue(all(v['status'] == 'killed' for k, v in result.items() if k != 'reference'), result)

    def test_no_tests_skips_and_import_failures_are_not_success(self):
        for source in ('', 'raise ImportError("fixture failure")', 'import unittest\nclass T(unittest.TestCase):\n @unittest.skip("skip")\n def test_x(self): pass\n'):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp)
                (p / 'test_invalid.py').write_text(source)
                result = oracle.evaluate(p)
                self.assertEqual('invalid', result['reference']['status'])
                self.assertEqual({'reference'}, set(result))

    def test_mutation_anchor_drift_refused(self):
        with self.assertRaises(ValueError):
            list(oracle.variants('def reserve(*args): return False\n'))
