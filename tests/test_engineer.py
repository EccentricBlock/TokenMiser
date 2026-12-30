"""Engineer installation, handoff, scope and installation regression tests."""
import json
import shutil
import unittest
from unittest.mock import patch
from test_install import I, BASE, AGENT, RULE
import test_install as helpers
import test_shared_layout as layouts


class EngineerTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    shared = layouts.SharedLayoutTests.shared


    def test_engineer_exact_config_and_no_turn_cap(self):
        self.run_cli('install', '--all-mcp-tools')
        front = (self.root / I.ENGINEER).read_text().split('---')[1]
        for line in ('name: Engineer', 'model: claude-sonnet-5-6', 'effort: high', 'permissionMode: default',
                     'tools: Read, Grep, Glob, LSP, Edit, Write, Bash, Agent, ' + ', '.join(I.names({'server': 'codebase-memory-mcp', 'tools': list(I.MCP)}) + ['Skill','ToolSearch','ListSkills','SearchSkills'])):
            self.assertIn(line + '\n', front)
        for field in ('maxTurns:', 'memory:', 'hooks:', 'isolation:', 'mcpServers:', 'skills:'):
            self.assertNotIn(field, front)
        self.assertNotIn('maxTurns:', (self.root / AGENT).read_text().split('---')[1])
        self.assertIsNone(json.loads((self.root / I.STATE).read_text())['config']['turns'])
        self.run_cli('check')

    def test_handoff_contract_and_security_scope(self):
        self.run_cli('install', '--update-agents-md')
        rule = (self.root / 'AGENTS.md').read_text()
        for term in ('Handoff.', 'acceptance criteria', 'read/write/command scope', 'LSP', 'omit secrets', 'Investigator', 'Engineer', 'bounded units of work'):
            self.assertIn(term, rule)
        body = (self.root / I.ENGINEER).read_text()
        for term in ('Do not call task systems directly', 'do not delegate implementation', 'independent review', 'adversarial inputs', 'fail-safe defaults', 'Bash is powerful', 'test expectations', 'risk-acceptance'):
            self.assertIn(term.casefold(), body.casefold())
        self.assertFalse((self.root / RULE).exists())


    def test_unowned_engineer_and_duplicate_agent(self):
        for rel in (I.ENGINEER, '.claude/agents/custom.md'):
            p = self.write(rel, '---\nname: "Engineer"\n---\nother\n')
            before = self.snapshot()
            self.run_cli('install', expected=2)
            self.assertEqual(before, self.snapshot())
            p.unlink()

    def test_linked_layout_preserves_worker_and_settings(self):
        self.shared()
        worker = self.write('.agents/agents/unit-of-work.md', '---\nname: unit-of-work\n---\nexisting worker\n')
        settings = self.write('.claude/settings.json', '{"permissions":{"deny":["Bash"]}}')
        self.run_cli('install', '--update-agents-md')
        self.assertTrue((self.root / I.ENGINEER).samefile(self.root / '.agents/agents/engineer.md'))
        self.run_cli('check')
        self.run_cli('uninstall')
        self.assertIn('existing worker', worker.read_text())
        self.assertEqual('{"permissions":{"deny":["Bash"]}}', settings.read_text())
        self.assertTrue((self.root / '.claude/agents').is_symlink())


    def test_invalid_turn_options(self):
        self.run_cli('install', '--max-turns', '30', '--unlimited-turns', expected=2)
        self.run_cli('uninstall', '--unlimited-turns', expected=2)
        self.assertEqual({}, self.snapshot())
