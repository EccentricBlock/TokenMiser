"""Shared tool, documentation and permission contracts."""
import json
from pathlib import Path
import re
import shutil
import unittest
from unittest.mock import patch
import test_install as helpers
import test_shared_layout as layouts
I, BASE = helpers.I, helpers.BASE

class IntegrationContractTests(unittest.TestCase):
    setUp = helpers.InstallerTests.setUp
    run_cli = helpers.InstallerTests.run_cli
    write = helpers.InstallerTests.write
    snapshot = helpers.InstallerTests.snapshot
    shared = layouts.SharedLayoutTests.shared


    def test_exact_query_access_across_roles(self):
        self.shared(); self.run_cli('install','--update-agents-md','--all-mcp-tools')
        config = json.loads((self.root / I.STATE).read_text())['config']
        for path in (I.REVIEWER,I.REVIEWER_ADVANCED,'.claude/agents/investigator.md',I.ENGINEER,I.ENGINEER_ADVANCED,I.DIAGNOSTICS,I.DIAGNOSTICS_ADVANCED):
            tools = re.search(r'^tools: (.*)$',(self.root/path).read_text(),re.M)[1].split(', ')
            read_only = path in (I.REVIEWER,I.REVIEWER_ADVANCED,'.claude/agents/investigator.md')
            self.assertEqual(I.names(config),[t for t in tools if t.startswith('mcp__')])
            if read_only:
                self.assertFalse(set(tools) & {'Bash','Edit','Write'})
            self.assertEqual(path != ".claude/agents/investigator.md", "Agent" in tools)
        self.run_cli('check')

    def test_permissions_reject_irrelevant_flags(self):
        for flag in ('--unlimited-turns','--dry-run'):
            self.run_cli('permissions',flag,expected=2)
        self.run_cli('permissions','--max-turns','30',expected=2)
        self.assertEqual({},self.snapshot())

    def test_documentation_entrypoints_and_mcp_contract(self):
        readme = (BASE/'README.md').read_text()
        for name in ('investigator','engineering','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','codebase-memory-mcp'):
            path=BASE/'docs'/f'{name}.md'
            self.assertIn(f'(docs/{name}.md)',readme)
            self.assertIn('```mermaid',path.read_text())
        self.assertIn('(docs/README.md)', readme)
        self.assertIn('(agent-start-here.md)', readme)
        self.assertIn('## Large-file investigation strategy', (BASE/'docs/investigator.md').read_text())
        mcp=(BASE/'docs/codebase-memory-mcp.md').read_text()
        for tool in I.MCP:
            self.assertIn(f'`{tool}`',mcp)
        for doc in [BASE/'README.md',BASE/'SKILL.md',*(BASE/'docs'/f'{name}.md' for name in ('investigator','engineering','diagnostics','diagnostics-advanced','reviewer','reviewer-advanced','codebase-memory-mcp'))]:
            for rel in re.findall(r'\]\(([^\s)]+\.md)\)',doc.read_text()):
                if '://' not in rel:
                    self.assertTrue((doc.parent/rel).is_file(),f'{doc}: {rel}')
