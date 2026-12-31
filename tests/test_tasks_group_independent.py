"""Independent checks of the `tasks` agent group, written from the acceptance criteria and the hand-written
spawn table, not from what the code under test produces.

Every expectation is a literal in this file: the dependency table, the files each group owns, the spawn
rights, the models and the exact tool lists. The only things read from the repository are inputs (the
templates and skill files whose bytes an installation must reproduce) and the pinned baseline commit used to
prove that frozen historical tables did not move.

Areas: pure selection functions over all 127 non-empty subsets of the seven groups; rendering under four tool
modes; the installer lifecycle in-process against disposable directories; adversarial manifests and
collisions; the evaluator edges and depth limit; the other role lists; the Task-Clerk template against the
Taskmaster command cards (skipped when the cards are absent).
"""
import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401

BASE = Path(__file__).resolve().parents[1]
for sub in ('scripts', 'evals', 'evals/harness', 'tests'):
    if str(BASE / sub) not in sys.path:
        sys.path.insert(0, str(BASE / sub))
_spec = importlib.util.spec_from_file_location('independent_installer', BASE / 'scripts/install.py')
I = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(I)
import cbm_utilisation as U
import delegation_graph as G
import observability as OBS
import operation_routing as audit
import readonly_policy as P
import recorder as R
import routing_enforcement as RE
import routing_policy as RP

BASELINE = '03f5346'

# -- hand-written design tables ------------------------------------------------------------------------------

GROUPS = ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk', 'tasks')
SIX = GROUPS[:6]
DEPENDS = {'investigator': (), 'diagnostics': ('investigator',), 'engineer': ('investigator', 'diagnostics'),
           'reviewer': ('investigator',), 'documentarian': ('investigator',), 'task-clerk': (),
           'tasks': ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk')}
A = '.claude/agents/'
RULE = '.claude/rules/tokenmiser-delegation.md'
STATE = '.claude/tokenmiser-install.json'
TASK_SKILL = tuple('.claude/skills/tokenmiser-tasks/' + n for n in ('SKILL.md', 'references/planning.md',
                                                                    'references/plan-review.md', 'references/execution.md'))
PLAN_TOOL = '.claude/tokenmiser/plan_tool.py'
PLANNING_AGENTS = (A + 'coordinator.md', A + 'create-plan.md', A + 'build-plan.md')
GROUP_FILES = {
    'investigator': {A + 'investigator.md', '.claude/skills/investigate-codebase/SKILL.md', '.claude/skills/investigate/SKILL.md',
                     '.claude/tokenmiser/corpus.py', '.claude/tokenmiser/verify_evidence.py'},
    'diagnostics': {A + 'diagnostics.md', A + 'diagnostics-advanced.md'},
    'engineer': {A + 'engineer.md', A + 'engineer-advanced.md'},
    'reviewer': {A + 'reviewer.md', A + 'reviewer-advanced.md'},
    'documentarian': {A + 'documentarian.md'},
    'task-clerk': {A + 'task-clerk.md'},
    'tasks': {*PLANNING_AGENTS, PLAN_TOOL, *TASK_SKILL},
}
PREFIX = {'- Investigation.': 'investigator', '- Engineering.': 'engineer', '- Diagnostics.': 'diagnostics',
          '- Review.': 'reviewer', '- Documentation.': 'documentarian', '- Task administration.': 'task-clerk',
          '- Task workflow.': 'tasks'}
PLANNING = ('coordinator', 'create-plan', 'build-plan')
NINE = ('investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced',
        'documentarian', 'task-clerk')
EVERY = NINE + PLANNING

# Who may start whom. The main thread is `parent`. `-advanced` targets additionally need explicit authority.
SPAWN = {
    'parent': set(EVERY),
    'coordinator': set(NINE),
    'create-plan': {'investigator', 'task-clerk'}, 'build-plan': {'investigator', 'task-clerk'},
    'investigator': set(), 'task-clerk': set(),
    'engineer': {'investigator', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'documentarian', 'task-clerk'},
    'engineer-advanced': {'investigator', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'documentarian', 'task-clerk'},
    'diagnostics': {'investigator', 'task-clerk'}, 'diagnostics-advanced': {'investigator', 'task-clerk'},
    'documentarian': {'investigator', 'reviewer', 'task-clerk'},
    'reviewer': {'investigator', 'task-clerk'}, 'reviewer-advanced': {'investigator', 'task-clerk'},
}
# The inverse, for the audit's parent table (the main thread is not listed; a role nobody but it starts is absent).
PARENTS = {
    'investigator': {'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced',
                     'documentarian', 'coordinator', 'create-plan', 'build-plan'},
    'task-clerk': {'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced',
                   'documentarian', 'coordinator', 'create-plan', 'build-plan'},
    'engineer': {'coordinator'}, 'engineer-advanced': {'coordinator'},
    'diagnostics': {'engineer', 'engineer-advanced', 'coordinator'}, 'diagnostics-advanced': {'engineer', 'engineer-advanced', 'coordinator'},
    'reviewer': {'engineer', 'engineer-advanced', 'documentarian', 'coordinator'}, 'reviewer-advanced': {'coordinator'},
    'documentarian': {'engineer', 'engineer-advanced', 'coordinator'},
}


def closure(selection):
    chosen, pending = set(selection), list(selection)
    while pending:
        for d in DEPENDS[pending.pop()]:
            if d not in chosen:
                chosen.add(d)
                pending.append(d)
    return [g for g in GROUPS if g in chosen]


def expected_files(selection, agents_md=False):
    files = set().union(*(GROUP_FILES[g] for g in closure(selection)))
    if not agents_md:
        files.add(RULE)
    return files


def all_subsets():
    for n in range(1, len(GROUPS) + 1):
        yield from itertools.combinations(GROUPS, n)


CFG_LEGACY = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': True, 'legacy_inherit': True}
CFG_NAMED = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': True, 'mcp_servers': ['codebase-memory-mcp']}
CFG_NATIVE = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': [], 'inherit_mcp': False}
CFG_EXPLICIT = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP), 'inherit_mcp': False}


def front(data):
    return data.decode().split('---')[1]


def field(text, name):
    m = re.search(r'(?m)^' + name + r': (.*)$', text)
    return m[1] if m else None


# -- pure functions over every selection ------------------------------------------------------------------------

class SelectionFunctionTests(unittest.TestCase):
    def test_group_registration(self):
        self.assertEqual(GROUPS, I.ROLES)
        self.assertEqual(DEPENDS, {k: tuple(v) for k, v in I.DEPENDENCIES.items()})
        # No existing group gained a dependency; nothing depends on tasks.
        for g in SIX:
            self.assertNotIn('tasks', I.DEPENDENCIES[g])
        self.assertEqual(set(GROUPS), set(I.ROLE_FILES))

    def test_resolve_roles_every_subset(self):
        seen = 0
        for sel in all_subsets():
            with self.subTest(sel=sel):
                self.assertEqual(closure(sel), I.resolve_roles(list(sel)))
                self.assertEqual(closure(sel), I.resolve_roles(list(reversed(sel))))
                seen += 1
        self.assertEqual(127, seen)
        self.assertEqual(list(GROUPS), I.resolve_roles(None))
        self.assertEqual(list(GROUPS), I.resolve_roles(['all']))

    def test_resolve_roles_rejects_junk(self):
        for bad in ([], ['nope'], ['tasks', 'tasks'], ['all', 'tasks'], 'tasks', [None], ['Tasks'], ['coordinator']):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    I.resolve_roles(bad)

    def test_selected_files_every_subset_both_delegation_locations(self):
        for sel in all_subsets():
            for md in (False, True):
                with self.subTest(sel=sel, md=md):
                    self.assertEqual(expected_files(sel, md), set(I.selected_files(list(sel), md)))

    def test_agent_names_per_selection(self):
        for sel in all_subsets():
            names = {Path(p).stem for p in expected_files(sel) if p.startswith(A)}
            with self.subTest(sel=sel):
                self.assertEqual(sorted(names), I.selected_agent_names(list(sel)))
        self.assertEqual(12, len(I.selected_agent_names(None)))
        self.assertEqual(9, len(I.selected_agent_names(list(SIX))))

    def test_delegation_text_every_subset(self):
        template = (BASE / 'templates/delegation.md').read_text(encoding='utf-8').splitlines(keepends=True)
        for prefix in PREFIX:
            self.assertEqual(1, sum(l.startswith(prefix) for l in template), prefix)
        self.assertEqual(1, sum(l.startswith('- Source precedence.') for l in template))
        self.assertEqual(1, sum(l.startswith('- Task workflow.') for l in template))
        for sel in all_subsets():
            chosen = closure(sel)
            text = I.delegation_text(list(sel))
            lines = text.splitlines(keepends=True)
            with self.subTest(sel=sel):
                # Source precedence is not role-filtered: present exactly once in every selection.
                self.assertEqual(1, sum(l.startswith('- Source precedence.') for l in lines))
                self.assertEqual(1 if 'tasks' in chosen else 0, sum(l.startswith('- Task workflow.') for l in lines))
                for prefix, group in PREFIX.items():
                    self.assertEqual(1 if group in chosen else 0, sum(l.startswith(prefix) for l in lines), prefix)
                self.assertEqual(1, text.count('- Specialist routing.'))
                # The task-workflow line names the Coordinator and the skill; no rule line names the two planners.
                for word in ('Coordinator', 'tokenmiser-tasks'):
                    self.assertEqual('tasks' in chosen, word in text, word)
                for word in ('Create-Plan', 'Build-Plan', 'Import-Plan'):
                    self.assertNotIn(word, text)
                # Nothing else is dropped or altered.
                kept = [l for l in template if not any(l.startswith(p) and g not in chosen for p, g in PREFIX.items())]
                self.assertEqual(kept, lines)
        self.assertEqual(I.delegation_text(None), I.delegation_text(['all']))

    def test_render_every_subset_file_set_markers_and_bytes(self):
        skill_bytes = {rel: (BASE / rel.replace('.claude/skills/', 'skills/', 1)).read_bytes() for rel in TASK_SKILL}
        plan_tool = (BASE / 'templates/plan_tool.py').read_bytes()
        for sel in all_subsets():
            for md in (False, True):
                rendered = I.render(CFG_LEGACY, md, list(sel))
                with self.subTest(sel=sel, md=md):
                    self.assertEqual(expected_files(sel, md), set(rendered))
                    for rel, data in rendered.items():
                        self.assertIsNone(re.search(rb'@[A-Z][A-Z_]*@', data), rel)
                    if 'tasks' in closure(sel):
                        for rel, data in skill_bytes.items():
                            self.assertEqual(data, rendered[rel], rel)
                        self.assertEqual(plan_tool, rendered[PLAN_TOOL])
                    else:
                        for rel in (*TASK_SKILL, PLAN_TOOL, *PLANNING_AGENTS):
                            self.assertNotIn(rel, rendered)

    def test_rule_file_is_the_filtered_text_for_every_subset(self):
        for sel in all_subsets():
            rendered = I.render(CFG_LEGACY, False, list(sel))
            self.assertEqual(I.delegation_text(list(sel)).encode(), rendered[RULE], sel)

    def test_agents_md_block_follows_the_filter(self):
        for sel in all_subsets():
            block = I.block_bytes({'created': False, 'newline': 'LF', 'separator': 0}, roles=list(sel)).decode()
            chosen = closure(sel)
            with self.subTest(sel=sel):
                self.assertEqual(1, block.count('- Source precedence.'))
                self.assertEqual('tasks' in chosen, '- Task workflow.' in block)


class TemplateShapeTests(unittest.TestCase):
    def test_three_planning_templates(self):
        for name in ('coordinator', 'create-plan', 'build-plan'):
            text = (BASE / 'templates' / (name + '.md')).read_text(encoding='utf-8')
            with self.subTest(name=name):
                self.assertEqual(1, text.count('@RETRIEVAL_CONTRACT@'))
                self.assertEqual(1, text.count('@CAPABILITY_CONTRACT@'))
                self.assertEqual(1, len(re.findall(r'(?m)^tools: @WORKER_TOOLS@$', text)))
                self.assertEqual({'@RETRIEVAL_CONTRACT@', '@CAPABILITY_CONTRACT@', '@WORKER_TOOLS@'}, set(re.findall(r'@[A-Z][A-Z_]*@', text)))
                for marker in ('@SHELL_AUTHORITY@', '@SHELL_FALLBACK@', '@TASK_TOOLS@', '@REVIEWER_TOOLS@'):
                    self.assertNotIn(marker, text)

    def test_models_and_effort(self):
        want = {'coordinator': ('Coordinator', 'claude-opus-5-6', 'medium'), 'create-plan': ('Create-Plan', 'claude-opus-5-6', 'high'),
                'build-plan': ('Build-Plan', 'claude-opus-5-6', 'high')}
        for cfg in (CFG_LEGACY, CFG_NAMED, CFG_NATIVE, CFG_EXPLICIT):
            rendered = I.render(cfg, False, ['tasks'])
            for role, (name, model, effort) in want.items():
                f = front(rendered[A + role + '.md'])
                with self.subTest(role=role):
                    self.assertEqual(name, field(f, 'name'))
                    self.assertEqual(model, field(f, 'model'))
                    self.assertEqual(effort, field(f, 'effort'))
                    self.assertEqual('default', field(f, 'permissionMode'))

    def test_tools_per_mcp_mode_exact(self):
        native = 'Read, Grep, Glob, LSP, Edit, Write, Bash, Agent'
        ext = 'Skill, ToolSearch, ListSkills, SearchSkills'
        explicit = ', '.join('mcp__codebase-memory-mcp__' + t for t in I.MCP)
        expected = {
            'named': (CFG_NAMED, f'{native}, mcp__codebase-memory-mcp__*, {ext}', 'mcp__ide__executeCode'),
            'native': (CFG_NATIVE, f'{native}, {ext}', 'mcp__ide__executeCode'),
            'explicit': (CFG_EXPLICIT, f'{native}, {explicit}, {ext}', 'mcp__ide__executeCode'),
        }
        for label, (cfg, tools, denied) in expected.items():
            rendered = I.render(cfg, False, ['tasks'])
            for rel in PLANNING_AGENTS:
                f = front(rendered[rel])
                with self.subTest(mode=label, rel=rel):
                    self.assertEqual(tools, field(f, 'tools'))
                    self.assertEqual(denied, field(f, 'disallowedTools'))
        # Default host inheritance has no allow-list: Bash, Edit, Write and Agent are not denied, the IDE runner is.
        rendered = I.render(CFG_LEGACY, False, ['tasks'])
        for rel in PLANNING_AGENTS:
            f = front(rendered[rel])
            self.assertIsNone(field(f, 'tools'))
            denied = field(f, 'disallowedTools').split(', ')
            self.assertIn('mcp__ide__executeCode', denied)
            for tool in ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent', 'Task', 'Skill', 'ToolSearch', 'ListSkills', 'SearchSkills'):
                self.assertNotIn(tool, denied, (rel, tool))
            self.assertIn('NotebookEdit', denied)

    def test_planning_agents_ignore_task_clerk_and_shell_profile_settings(self):
        for profile in ('disabled', 'inherited'):
            cfg = {**CFG_EXPLICIT, 'shell_profiles': {'task-clerk': profile, 'documentarian': 'disabled', 'reviewer': 'disabled'}}
            for rel in PLANNING_AGENTS:
                f = front(I.render(cfg, False, ['tasks'])[rel])
                self.assertIn('Bash', field(f, 'tools').split(', '), (profile, rel))

    def test_existing_agents_unchanged_by_the_new_group(self):
        """An agent of the six existing groups renders the same bytes whether or not tasks is installed."""
        for cfg in (CFG_LEGACY, CFG_EXPLICIT):
            six = I.render(cfg, False, list(SIX))
            seven = I.render(cfg, False, list(GROUPS))
            for rel, data in six.items():
                if rel == RULE:
                    continue
                self.assertEqual(data, seven[rel], rel)


# -- installer lifecycle, in-process -------------------------------------------------------------------------------

class Lab(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.top = Path(self.temp.name)
        self.root = self.top / 'harness'
        self.root.mkdir()

    def run_cli(self, *args, root=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = I.main([*args, '--target', str(root or self.root)])
            except SystemExit as exc:
                rc = exc.code
        return rc, out.getvalue(), err.getvalue()

    def ok(self, *args, **kw):
        rc, out, err = self.run_cli(*args, **kw)
        self.assertEqual(0, rc, out + err)
        return out

    def refused(self, *args, **kw):
        rc, out, err = self.run_cli(*args, **kw)
        self.assertNotEqual(0, rc, out + err)
        return out + err

    def snapshot(self, root=None):
        root = root or self.root
        return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mode & 0o7777)
                for p in sorted(root.rglob('*')) if p.is_file()}

    def files(self):
        return set(self.snapshot())

    def manifest(self):
        return json.loads((self.root / STATE).read_text())

    def write(self, rel, text, mode=None):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        if mode is not None:
            p.chmod(mode)
        return p


class LifecycleTests(Lab):
    def test_install_check_list_uninstall_every_subset(self):
        for sel in all_subsets():
            with self.subTest(sel=sel):
                root = self.top / ('h-' + '-'.join(sel))
                root.mkdir()
                self.ok('install', '--agents', *sel, root=root)
                self.assertEqual(expected_files(sel) | {STATE}, set(self.snapshot(root)))
                self.ok('check', root=root)
                listed = json.loads(self.ok('list', root=root))
                self.assertEqual(closure(sel), listed['installed'])
                self.assertEqual(sorted({Path(p).stem for p in expected_files(sel) if p.startswith(A)}), sorted(listed['definitions']))
                self.assertEqual(sorted(expected_files(sel)), sorted(o['logical'] for o in listed['owned_files']))
                self.ok('uninstall', root=root)
                self.assertEqual({}, self.snapshot(root))

    def test_default_install_is_all_seven_groups_and_twelve_agents(self):
        self.ok('install')
        self.assertEqual(expected_files(GROUPS) | {STATE}, self.files())
        self.assertEqual(list(GROUPS), self.manifest()['roles'])
        self.assertEqual(12, sum(p.startswith(A) for p in self.files()))
        self.ok('uninstall')
        self.assertEqual(set(), self.files())
        self.ok('install', '--agents', 'all')
        self.assertEqual(list(GROUPS), self.manifest()['roles'])

    def test_installed_bytes_equal_the_source_files(self):
        self.ok('install', '--agents', 'tasks')
        for rel in TASK_SKILL:
            src = BASE / rel.replace('.claude/skills/', 'skills/', 1)
            self.assertEqual(src.read_bytes(), (self.root / rel).read_bytes(), rel)
        self.assertEqual((BASE / 'templates/plan_tool.py').read_bytes(), (self.root / PLAN_TOOL).read_bytes())
        m = self.manifest()['files']
        for rel in (*TASK_SKILL, PLAN_TOOL, *PLANNING_AGENTS):
            self.assertEqual(hashlib.sha256((self.root / rel).read_bytes()).hexdigest(), m[rel])

    def test_task_clerk_alone_installs_no_tasks_file(self):
        self.ok('install', '--agents', 'task-clerk')
        files = self.files()
        self.assertEqual({A + 'task-clerk.md', RULE, STATE}, files)
        self.assertFalse(any('tokenmiser-tasks' in p or p == PLAN_TOOL for p in files))
        rule = (self.root / RULE).read_text()
        self.assertNotIn('Task workflow', rule)
        self.assertIn('- Source precedence.', rule)

    def test_update_agents_md_round_trip_with_and_without_tasks(self):
        for sel in (['tasks'], ['task-clerk'], ['reviewer']):
            with self.subTest(sel=sel):
                root = self.top / ('md-' + '-'.join(sel))
                root.mkdir()
                original = b'# Existing rules\n\nKeep me.\n'
                (root / 'AGENTS.md').write_bytes(original)
                self.ok('install', '--agents', *sel, '--update-agents-md', root=root)
                text = (root / 'AGENTS.md').read_text()
                self.assertEqual(1, text.count('- Source precedence.'))
                self.assertEqual('tasks' in closure(sel), '- Task workflow.' in text)
                self.assertNotIn(RULE, set(self.snapshot(root)))
                self.ok('check', root=root)
                self.ok('uninstall', root=root)
                self.assertEqual(original, (root / 'AGENTS.md').read_bytes())

    def test_upgrade_never_adds_tasks_unless_named(self):
        for sel in all_subsets():
            if 'tasks' in closure(sel):
                continue
            with self.subTest(sel=sel):
                root = self.top / ('up-' + '-'.join(sel))
                root.mkdir()
                self.ok('install', '--agents', *sel, root=root)
                before = self.snapshot(root)
                self.ok('upgrade', '--backup-dir', str(self.top / ('bk-' + '-'.join(sel))), root=root)
                after = self.snapshot(root)
                self.assertEqual(before, after)
                self.assertFalse(any('tokenmiser-tasks' in p or p == PLAN_TOOL or '/coordinator' in p for p in after))
                self.assertEqual(closure(sel), json.loads((root / STATE).read_text())['roles'])

    def test_upgrade_with_tasks_installed_keeps_it(self):
        for sel in (('tasks',), ('engineer', 'tasks'), GROUPS):
            root = self.top / ('keep-' + '-'.join(sel))
            root.mkdir()
            self.ok('install', '--agents', *sel, root=root)
            before = self.snapshot(root)
            self.ok('upgrade', '--backup-dir', str(self.top / ('kbk-' + '-'.join(sel))), root=root)
            self.assertEqual(before, self.snapshot(root), sel)

    def test_upgrade_adds_tasks_only_when_named_and_rollback_restores_bytes_and_modes(self):
        for naming in (['tasks'], ['all']):
            with self.subTest(naming=naming):
                root = self.top / ('add-' + naming[0])
                root.mkdir()
                (root / 'user.txt').write_text('mine')
                self.ok('install', '--agents', *SIX, root=root)
                before = self.snapshot(root)
                bk = self.top / ('add-bk-' + naming[0])
                self.ok('upgrade', '--agents', *naming, '--backup-dir', str(bk), root=root)
                self.assertEqual(expected_files(GROUPS) | {STATE, 'user.txt'}, set(self.snapshot(root)))
                self.ok('check', root=root)
                self.ok('rollback', '--backup-dir', str(bk), root=root)
                self.assertEqual(before, self.snapshot(root))
                self.ok('check', root=root)

    def test_upgrade_from_earlier_releases_never_adds_tasks_unless_named(self):
        import upgrade_fixtures as F
        for version in ('1.5.7.2', '1.5.7.3', '1.5.7.4', '1.5.7.5'):
            for flags in ((), ('--ignore-hashes',)):
                with self.subTest(version=version, flags=flags):
                    root = self.top / ('rel-' + version + str(len(flags)))
                    root.mkdir()
                    F.install_as(root, version, renderer=version if version in ('1.5.7.2', '1.5.7.3') else '1.5.7.5')  # the six groups every earlier release offered ('all' then)
                    six_files = set(self.snapshot(root))
                    self.assertFalse(any('tokenmiser-tasks' in p or p == PLAN_TOOL for p in six_files))
                    bk = self.top / ('relbk-' + version + str(len(flags)))
                    out = self.ok('upgrade', *flags, '--backup-dir', str(bk), root=root)
                    self.assertEqual(list(SIX), json.loads((root / STATE).read_text())['roles'], out)
                    self.assertFalse(any('tokenmiser-tasks' in p or p == PLAN_TOOL or p.endswith(('/coordinator.md', '/create-plan.md', '/build-plan.md'))
                                         for p in self.snapshot(root)))
                    self.ok('check', root=root)
                    self.ok('rollback', '--backup-dir', str(bk), root=root)
                    self.assertEqual(six_files, set(self.snapshot(root)))
                    bk2 = self.top / ('relbk2-' + version + str(len(flags)))
                    self.ok('upgrade', *flags, '--agents', 'all', '--backup-dir', str(bk2), root=root)
                    self.assertEqual(list(GROUPS), json.loads((root / STATE).read_text())['roles'])
                    self.assertTrue(set(PLANNING_AGENTS) | {PLAN_TOOL, *TASK_SKILL} <= set(self.snapshot(root)))
                    self.ok('check', root=root)

    def test_selection_change_by_upgrade_and_rollback_restores_every_byte(self):
        pairs = ((GROUPS, SIX), (SIX, GROUPS), (('engineer',), ('tasks',)), (('tasks',), ('reviewer',)), (('reviewer',), GROUPS),
                 (('task-clerk', 'tasks'), ('task-clerk',)), (GROUPS, ('investigator',)))
        for n, (start, target) in enumerate(pairs):
            with self.subTest(start=start, target=target):
                root = self.top / f'sw{n}'
                root.mkdir()
                (root / 'AGENTS.md').write_text('# mine\n')
                self.ok('install', '--agents', *start, '--update-agents-md', root=root)
                before = self.snapshot(root)
                bk = self.top / f'swbk{n}'
                self.ok('upgrade', '--agents', *target, '--backup-dir', str(bk), root=root)
                self.assertEqual(expected_files(target, True) | {STATE, 'AGENTS.md'}, set(self.snapshot(root)))
                self.assertEqual(closure(target), json.loads((root / STATE).read_text())['roles'])
                self.ok('check', root=root)
                self.ok('rollback', '--backup-dir', str(bk), root=root)
                self.assertEqual(before, self.snapshot(root))
                self.ok('check', root=root)
                self.ok('uninstall', root=root)
                self.assertEqual({'AGENTS.md': (b'# mine\n', before['AGENTS.md'][1])}, self.snapshot(root))

    def test_shared_directory_layout_and_alias_collision(self):
        (self.root / '.claude').mkdir()
        for name in ('agents', 'skills'):
            (self.root / '.agents' / name).mkdir(parents=True)
            (self.root / '.claude' / name).symlink_to('../.agents/' + name, target_is_directory=True)
        user = self.root / '.agents/agents/coordinator.md'
        user.write_text('mine\n')
        before = self.snapshot()
        self.refused('install', '--agents', 'tasks')
        self.assertEqual(before, self.snapshot())
        user.unlink()
        self.ok('install', '--agents', 'tasks')
        self.assertTrue((self.root / '.agents/skills/tokenmiser-tasks/references/execution.md').is_file())
        self.assertTrue((self.root / '.agents/agents/build-plan.md').is_file())
        self.ok('check')
        self.ok('uninstall')
        self.assertEqual({}, self.snapshot())

    def test_add_and_remove_respect_dependencies(self):
        self.ok('install', '--agents', *GROUPS)
        before = self.snapshot()
        for victim in ('engineer', 'diagnostics', 'investigator', 'reviewer', 'documentarian', 'task-clerk'):
            with self.subTest(victim=victim):
                self.refused('remove', '--agents', victim)
                self.assertEqual(before, self.snapshot())
        self.ok('remove', '--agents', 'tasks')
        self.assertEqual(expected_files(SIX) | {STATE}, self.files())
        self.assertEqual(list(SIX), self.manifest()['roles'])
        self.ok('add', '--agents', 'tasks')
        self.assertEqual(expected_files(GROUPS) | {STATE}, self.files())
        self.ok('check')
        # Removing a group and tasks together is allowed; the remainder stays closed.
        self.ok('remove', '--agents', 'tasks', 'engineer')
        self.assertEqual(['investigator', 'diagnostics', 'reviewer', 'documentarian', 'task-clerk'], self.manifest()['roles'])

    def test_add_tasks_to_a_partial_selection_pulls_in_dependencies(self):
        self.ok('install', '--agents', 'reviewer')
        self.ok('add', '--agents', 'tasks')
        self.assertEqual(list(GROUPS), self.manifest()['roles'])

    def test_modified_managed_file_refused_on_uninstall_check_and_upgrade(self):
        self.ok('install', '--agents', 'tasks')
        for rel in (*PLANNING_AGENTS, PLAN_TOOL, *TASK_SKILL):
            with self.subTest(rel=rel):
                path = self.root / rel
                original = path.read_bytes()
                path.write_bytes(original + b'\n# local edit\n')
                before = self.snapshot()
                self.assertNotEqual(0, self.run_cli('check')[0])
                self.refused('uninstall')
                self.refused('upgrade', '--backup-dir', str(self.top / ('mod-' + hashlib.sha1(rel.encode()).hexdigest())))
                self.assertEqual(before, self.snapshot())
                path.write_bytes(original)
                self.ok('check')
        self.ok('uninstall')
        self.assertEqual(set(), self.files())

    def test_deleted_managed_file_is_reported_by_check(self):
        self.ok('install', '--agents', 'tasks')
        (self.root / PLAN_TOOL).unlink()
        self.assertNotEqual(0, self.run_cli('check')[0])

    def test_user_agent_named_like_a_planning_agent_is_a_collision(self):
        user = {
            'coordinator': ('.claude/agents/coordinator.md', 'My own coordinator\n'),
            'create-plan by name': ('.claude/agents/planner.md', '---\nname: Create-Plan\n---\nmine\n'),
            'build-plan quoted': ('.claude/agents/other.md', '---\nname: "build-plan"\n---\nmine\n'),
            'coordinator case': ('.claude/agents/Coordinator.md', 'mine\n'),
        }
        for label, (rel, text) in user.items():
            with self.subTest(label=label):
                root = self.top / ('col-' + re.sub(r'\W', '', label))
                root.mkdir()
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text)
                before = self.snapshot(root)
                self.refused('install', '--agents', 'tasks', root=root)
                self.assertEqual(before, self.snapshot(root))
                self.assertFalse((root / STATE).exists())
                # Without the tasks group those names are not managed: install succeeds and leaves the file alone.
                self.ok('install', '--agents', *SIX, root=root)
                self.assertEqual(text, (root / rel).read_text())
                snap = self.snapshot(root)
                self.refused('add', '--agents', 'tasks', root=root)
                self.assertEqual(snap, self.snapshot(root))
                self.ok('uninstall', root=root)
                self.assertEqual({rel: (text.encode(), before[rel][1])}, {k: v for k, v in self.snapshot(root).items()})

    def test_unowned_destination_files_are_never_overwritten(self):
        for rel in (PLAN_TOOL, TASK_SKILL[0], TASK_SKILL[2]):
            with self.subTest(rel=rel):
                root = self.top / ('own-' + hashlib.sha1(rel.encode()).hexdigest()[:8])
                root.mkdir()
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('user content\n')
                self.refused('install', '--agents', 'tasks', root=root)
                self.assertEqual('user content\n', p.read_text())
                self.assertFalse((root / STATE).exists())
                # A selection without tasks does not touch it, and uninstall leaves it in place.
                self.ok('install', '--agents', *SIX, root=root)
                self.assertEqual('user content\n', p.read_text())
                self.ok('uninstall', root=root)
                self.assertEqual('user content\n', p.read_text())

    def test_tasks_lifecycle_under_other_tool_and_permission_options(self):
        options = (('--native-only',), ('--mcp-servers', 'graph-local'), ('--all-mcp-tools',), ('--permission-mode', 'dontAsk'),
                   ('--inherit-mcp',), ('--task-tools', 'mcp__tracker__list_issues', '--native-only'), ('--no-task-tools',),
                   ('--unlimited-turns',), ('--max-turns', '7'))
        for opts in options:
            with self.subTest(opts=opts):
                root = self.top / ('opt-' + hashlib.sha1(repr(opts).encode()).hexdigest()[:8])
                root.mkdir()
                self.ok('install', '--agents', 'tasks', *opts, root=root)
                files = set(self.snapshot(root))
                for rel in (*PLANNING_AGENTS, PLAN_TOOL, *TASK_SKILL):
                    self.assertIn(rel, files)
                for rel in PLANNING_AGENTS:
                    f = front((root / rel).read_bytes())
                    self.assertEqual('claude-opus-5-6', field(f, 'model'))
                    self.assertNotIn('maxTurns', f)  # turn limits belong to Investigator only
                    self.assertIn('mcp__ide__executeCode', f)
                self.ok('check', root=root)
                self.ok('upgrade', '--backup-dir', str(self.top / ('obk-' + root.name)), root=root)
                self.ok('check', root=root)
                self.ok('uninstall', root=root)
                self.assertEqual({}, self.snapshot(root))

    def test_dry_run_writes_nothing(self):
        self.ok('install', '--agents', 'tasks', '--dry-run')
        self.assertEqual(set(), self.files())


class NoticeTests(Lab):
    NOTICE = 'Task-Clerk shell profile is disabled'

    def count(self, text):
        return text.count(self.NOTICE)

    def test_one_warning_not_two_with_tasks_and_a_disabled_task_clerk_shell(self):
        self.ok('install', '--agents', 'tasks')
        out = self.ok('shell-profile', '--role', 'task-clerk', '--profile', 'disabled')
        self.assertEqual(1, self.count(out), out)
        notice = [l for l in out.splitlines() if self.NOTICE in l]
        self.assertEqual(1, len(notice))
        self.assertIn('tasks', notice[0])
        out = self.ok('install', '--agents', 'tasks')
        self.assertEqual(1, self.count(out), out)
        out = self.ok('check')
        self.assertEqual(1, self.count(out), out)

    def test_task_clerk_without_tasks_gets_the_plain_notice_once(self):
        self.ok('install', '--agents', 'task-clerk')
        out = self.ok('shell-profile', '--role', 'task-clerk', '--profile', 'disabled')
        self.assertEqual(1, self.count(out), out)
        self.assertNotIn('tasks group', out)
        self.assertNotIn('planning', out)

    def test_no_notice_with_default_shell_profile_or_without_task_clerk(self):
        out = self.ok('install', '--agents', 'tasks')
        self.assertEqual(0, self.count(out))
        root = self.top / 'noclerk'
        root.mkdir()
        out = self.ok('install', '--agents', 'engineer', root=root)
        self.assertEqual(0, self.count(out))

    def test_static_status_reports_the_notice_once(self):
        import capabilities as C
        self.ok('install', '--agents', 'tasks')
        self.ok('shell-profile', '--role', 'task-clerk', '--profile', 'disabled')
        status = C.status(self.root)
        warnings = [w for a in status['agents'] for w in a['runtime_warnings']]
        self.assertEqual(1, sum(self.NOTICE in w for w in warnings), warnings)
        self.assertEqual({'coordinator', 'create-plan', 'build-plan'}, {a['definition'] for a in status['agents']} & set(PLANNING))
        self.assertEqual(12, len(status['agents']))

    def test_planning_roles_have_no_shell_profile_setting(self):
        self.ok('install', '--agents', 'tasks')
        for role in PLANNING:
            with self.assertRaises(SystemExit):
                with contextlib.redirect_stderr(io.StringIO()):
                    I.main(['shell-profile', '--role', role, '--profile', 'disabled', '--target', str(self.root)])


class AdversarialManifestTests(Lab):
    def tamper(self, mutate):
        path = self.root / STATE
        obj = json.loads(path.read_text())
        mutate(obj)
        path.write_text(json.dumps(obj, indent=2))

    def six_with_user_file_at(self, rel, text='user bytes\n'):
        self.ok('install', '--agents', *SIX)
        self.write(rel, text)
        return hashlib.sha256(text.encode()).hexdigest()

    def test_manifest_listing_a_tasks_path_without_the_roles_is_refused_every_path_and_flag(self):
        for rel in (*PLANNING_AGENTS, PLAN_TOOL, *TASK_SKILL):
            for flags in ((), ('--ignore-hashes',)):
                with self.subTest(rel=rel, flags=flags):
                    root = self.top / ('mf-' + hashlib.sha1((rel + repr(flags)).encode()).hexdigest()[:10])
                    root.mkdir()
                    self.root = root
                    digest = self.six_with_user_file_at(rel)
                    self.tamper(lambda o, rel=rel, digest=digest: o['files'].__setitem__(rel, digest))
                    snap = self.snapshot()
                    out = self.refused('upgrade', *flags, '--backup-dir', str(self.top / ('bk-' + root.name)))
                    self.assertEqual(snap, self.snapshot())  # the user's file is neither replaced nor deleted
                    if flags:
                        self.assertIn('Manifest lists paths that its own agent selection and configuration do not own', out)
                    self.assertEqual('user bytes\n', (root / rel).read_text())

    def test_the_refusal_also_holds_on_the_unregistered_version_path(self):
        rel = PLAN_TOOL
        digest = self.six_with_user_file_at(rel)

        def mutate(o):
            o['files'][rel] = digest
            o['version'] = '9.9.9'
        self.tamper(mutate)
        snap = self.snapshot()
        out = self.refused('upgrade', '--backup-dir', str(self.top / 'bk'))
        self.assertEqual(snap, self.snapshot())
        self.assertIn('own agent selection', out)

    def test_manifest_with_tasks_alone_as_roles_is_not_closed_and_is_refused(self):
        self.ok('install', '--agents', 'tasks')
        self.tamper(lambda o: o.__setitem__('roles', ['tasks']))
        snap = self.snapshot()
        for flags in ((), ('--ignore-hashes',)):
            self.refused('upgrade', *flags, '--backup-dir', str(self.top / ('bk' + str(len(flags)))))
            self.assertEqual(snap, self.snapshot())
        self.refused('check')
        self.refused('uninstall')

    def test_manifest_dropping_tasks_from_roles_while_listing_its_files_is_refused(self):
        self.ok('install', '--agents', 'tasks')
        self.tamper(lambda o: o.__setitem__('roles', list(SIX)))
        snap = self.snapshot()
        for flags in ((), ('--ignore-hashes',)):
            self.refused('upgrade', *flags, '--backup-dir', str(self.top / ('bkx' + str(len(flags)))))
            self.assertEqual(snap, self.snapshot())

    def test_task_clerk_only_manifest_cannot_own_tasks_skill_files(self):
        self.ok('install', '--agents', 'task-clerk')
        self.write(TASK_SKILL[0], 'x')
        digest = hashlib.sha256(b'x').hexdigest()
        self.tamper(lambda o: o['files'].__setitem__(TASK_SKILL[0], digest))
        snap = self.snapshot()
        self.refused('upgrade', '--ignore-hashes', '--backup-dir', str(self.top / 'bk'))
        self.assertEqual(snap, self.snapshot())

    def test_forged_manifest_cannot_make_uninstall_delete_a_user_file(self):
        self.ok('install', '--agents', *SIX)
        user = '.claude/skills/tokenmiser-tasks/SKILL.md'
        text = 'precious\n'
        self.write(user, text)
        sha = hashlib.sha256(text.encode()).hexdigest()
        self.tamper(lambda o: o['files'].__setitem__(user, sha))
        # uninstall trusts the manifest only after state() validation, which rejects the unexpected file list.
        self.refused('uninstall')
        self.assertEqual(text, (self.root / user).read_text())


# -- evaluators ------------------------------------------------------------------------------------------------------

def graph_one(caller, target, authority):
    case = {'role': caller, 'mode': 'parent' if caller == 'parent' else 'direct',
            'advanced_roles': [target] if authority and target.endswith('-advanced') else []}
    ops = [{'actor_id': 'actor-1', 'tool_use_id': 't1', 'request_count': 1, 'terminal_count': 1, 'terminal': 'reported-success',
            'request_frames': [{'tool_name': 'Agent', 'requested_role': target, 'frame_id': 'f1'}]}]
    return G.graph(case, [], {}, [], ops, {}, {'agent_id': 'actor-1'})[:2]


def chain(roles):
    """The main thread starts roles[0]; each role starts the next; lifetimes nest."""
    n = len(roles)
    case = {'role': 'parent', 'mode': 'parent', 'advanced_roles': []}
    ops, delegations, hooks, children = [], [], [], {}
    for k, role in enumerate(roles):
        caller = 'root' if k == 0 else f'a{k}'
        child = f'a{k + 1}'
        caller_role = 'parent' if k == 0 else roles[k - 1]
        tid = f't{k}'
        pre, start, stop = 2 * k + 1, 2 * k + 2, 4 * n + 2 - 2 * k
        ops.append({'actor_id': caller, 'tool_use_id': tid, 'request_count': 1, 'terminal_count': 1, 'terminal': 'reported-success',
                    'request_frames': [{'tool_name': 'Agent', 'requested_role': role, 'frame_id': f'q{k}'}]})
        delegations.append({'actor_id': caller, 'tool_use_id': tid, 'binding': 'unique stream coordinates',
                            'return_frames': [{'child_actor_id': child, 'frame_id': f'r{k}', 'host_is_async': False}]})
        agent_type = None if k == 0 else caller_role
        for ev, seq in (('PreToolUse', pre), ('PostToolUse', stop + 1)):
            hooks.append({'event': ev, 'agent_id': caller, 'tool_use_id': tid, 'tool_name': 'Agent', 'agent_type': agent_type, 'sequence': seq})
        children[child] = (role, [{'sequence': start}, {'sequence': stop}])
    return G.graph(case, [], {'observed_delegations': delegations}, hooks, ops, children, {'agent_id': 'root'})[:2]


class EvaluatorTests(unittest.TestCase):
    def test_edges_table_equals_hand_table(self):
        self.assertEqual(set(SPAWN), set(G.EDGES))
        for caller, children in SPAWN.items():
            with self.subTest(caller=caller):
                self.assertEqual(children, set(G.EDGES[caller]))

    def test_graph_function_accepts_exactly_the_permitted_edges(self):
        total = 0
        for caller in SPAWN:
            for target in EVERY:
                for authority in (False, True):
                    allowed = target in SPAWN[caller] and (authority or not target.endswith('-advanced'))
                    verdict, reason = graph_one(caller, target, authority)
                    with self.subTest(caller=caller, target=target, authority=authority):
                        self.assertEqual(allowed, verdict != 'fail', reason)
                        if not allowed:
                            self.assertIn(reason, ('forbidden delegation edge', 'advanced specialist not explicitly authorised'))
                    total += 1
        self.assertEqual(13 * 12 * 2, total)

    def test_nobody_but_the_main_thread_starts_a_planning_role(self):
        for caller in set(SPAWN) - {'parent'}:
            for target in PLANNING:
                self.assertEqual(('fail', 'forbidden delegation edge'), graph_one(caller, target, True), (caller, target))

    def test_depth_three_passes_depth_four_is_refused(self):
        self.assertEqual(3, G.MAX_DEPTH)
        for roles in (['coordinator'], ['coordinator', 'engineer'], ['coordinator', 'engineer', 'diagnostics'],
                      ['coordinator', 'documentarian', 'reviewer'], ['create-plan', 'task-clerk'], ['build-plan', 'investigator'],
                      ['engineer', 'diagnostics', 'investigator']):
            self.assertEqual('pass', chain(roles)[0], roles)
        for roles in (['coordinator', 'engineer', 'diagnostics', 'investigator'],
                      ['coordinator', 'documentarian', 'reviewer', 'task-clerk'],
                      ['engineer', 'documentarian', 'reviewer', 'investigator'],
                      ['coordinator', 'engineer', 'reviewer', 'investigator']):
            self.assertEqual(('fail', 'delegation deeper than three levels below the main thread'), chain(roles), roles)

    def test_a_forbidden_edge_inside_a_chain_is_still_the_reported_reason(self):
        self.assertEqual(('fail', 'forbidden delegation edge'), chain(['coordinator', 'coordinator']))
        self.assertEqual(('fail', 'forbidden delegation edge'), chain(['create-plan', 'engineer']))

    def test_audit_parent_table_equals_hand_table(self):
        self.assertEqual(PARENTS, {k: set(v) for k, v in audit.ALLOWED_PARENTS.items() if v})
        for planning in PLANNING:
            self.assertNotIn(planning, audit.ALLOWED_PARENTS)

    def test_audit_parent_roles_are_recognised(self):
        self.assertTrue(set(PLANNING) <= set(audit.ROLES))

    def test_cbm_spawn_table_equals_hand_table(self):
        hand = {k: v for k, v in SPAWN.items() if k != 'parent' and v}
        # The table lists an advanced tier a caller may reach only with authority (an observation cannot show it).
        self.assertEqual(hand, {k: set(v) for k, v in U.SPAWN_V16.items()})
        self.assertEqual(set(PLANNING), set(U.PLANNING_ROLES))
        self.assertEqual(set(NINE), set(U.HISTORICAL_ROLES))
        self.assertEqual({'root', *EVERY}, set(U.ROLES))

    def test_current_policy_tool_exclusions_for_planning_roles(self):
        for role in PLANNING:
            denied = U.FORBIDDEN_V16[role]
            for tool in ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent', 'Skill', 'ToolSearch', 'ListSkills', 'SearchSkills'):
                self.assertNotIn(tool, denied, (role, tool))
            self.assertIn('mcp__ide__executeCode', denied)
            self.assertIn('NotebookEdit', denied)
            self.assertNotIn('Task', denied)  # Agent is allowed, so its alias Task is too

    def test_historical_tables_did_not_move(self):
        try:
            source = subprocess.run(['git', '-C', str(BASE), 'show', BASELINE + ':evals/cbm_utilisation.py'],
                                    capture_output=True, text=True, timeout=60, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            self.skipTest('baseline commit not available in this checkout')
        spec = importlib.util.spec_from_loader('cbm_utilisation_baseline', loader=None)
        old = importlib.util.module_from_spec(spec)
        exec(compile(source, 'baseline:cbm_utilisation.py', 'exec'), old.__dict__)
        for name in ('FORBIDDEN', 'FORBIDDEN_V157', 'FORBIDDEN_V1572', 'FORBIDDEN_V1574', 'HISTORICAL_FORBIDDEN', 'SPAWN_V1575',
                     'HISTORICAL_NATIVE', 'HISTORICAL_UNIVERSE', 'HISTORICAL_EXTENSIONS', 'RC4_NEW_NATIVE', 'POLICY_VERSIONS'):
            with self.subTest(table=name):
                self.assertEqual(getattr(old, name), getattr(U, name))
        # The current tables, restricted to the nine roles, equal the baseline's current tables.
        for name in ('FORBIDDEN_V16', 'FORBIDDEN_LIVE'):
            with self.subTest(table=name):
                self.assertEqual(getattr(old, name), {r: v for r, v in getattr(U, name).items() if r in NINE})
        self.assertEqual(old.SPAWN_V16, {r: v for r, v in U.SPAWN_V16.items() if r in NINE})
        # The frozen tables never name a planning role.
        for name in ('FORBIDDEN', 'FORBIDDEN_V157', 'FORBIDDEN_V1572', 'FORBIDDEN_V1574', 'HISTORICAL_FORBIDDEN', 'SPAWN_V1575', 'HISTORICAL_NATIVE'):
            self.assertFalse(set(PLANNING) & set(getattr(U, name)), name)

    def test_release_oracle_spawn_targets(self):
        import release_oracle as RO
        want = {'Create-Plan': {'Investigator', 'Task-Clerk'}, 'Build-Plan': {'Investigator', 'Task-Clerk'},
                'Coordinator': {'Investigator', 'Engineer', 'Diagnostics', 'Reviewer', 'Documentarian', 'Task-Clerk'}}
        for role, targets in want.items():
            self.assertEqual(targets, RO.SPAWN_TARGETS[role], role)

        def trace(role, target):
            return [{'role': role, 'tool': 'Agent', 'target': target, 'authorised': True, 'outcome': 'observed',
                     'terminal': True, 'unexpected_effect': False}]

        def accepts(role, target, authority):
            try:
                return RO.effects(trace(role, target), expected_role=role, approved_advanced=authority) == 'pass'
            except RO.Invalid:
                return False
        names = {r: '-'.join(p.capitalize() for p in r.split('-')) for r in EVERY}
        for caller in ('coordinator', 'create-plan', 'build-plan', 'engineer', 'engineer-advanced', 'diagnostics', 'documentarian', 'reviewer'):
            for target in EVERY:
                for authority in (False, True):
                    allowed = target in SPAWN[caller] and (authority or not target.endswith('-advanced'))
                    if caller.endswith('-advanced') and not authority:
                        allowed = False  # the oracle itself requires the assignment authority to run an advanced actor
                    with self.subTest(caller=caller, target=target, authority=authority):
                        self.assertEqual(allowed, accepts(names[caller], names[target], authority))


def display(role):
    return '-'.join(part.capitalize() for part in role.split('-'))


def scored(version, caller, tool, target=None):
    """Forbidden flags the real scoring path records for one observed request by `caller` (an agent_type label)."""
    import capability_audit as CA
    from test_cbm_utilisation import export, native
    kw = {'agent_type': caller}
    if target is not None:
        kw['tool_input'] = {'subagent_type': target}
    session = export(native('PreToolUse', 'N1', tool=tool, **kw), native('PostToolUse', 'N1', tool=tool, tool_response='r', **kw))
    return [bool(o['forbidden_request']) for o in CA.inventory(session, policy_version=version)['operations']]


class ScoringPathTests(unittest.TestCase):
    def test_current_policy_flags_exactly_the_edges_outside_the_hand_table(self):
        for caller in SPAWN:
            if caller == 'parent':
                continue
            for tool in ('Agent', 'Task'):
                for target in EVERY:
                    with self.subTest(caller=caller, tool=tool, target=target):
                        # The observation cannot show advanced-tier authority, so an advanced tier the table lists is not flagged.
                        self.assertEqual([target not in SPAWN[caller]], scored('1.6-Beta1', display(caller), tool, display(target)))

    def test_current_policy_tool_exclusions_for_every_role(self):
        for caller in PLANNING:
            for tool, flagged in (('Read', False), ('Grep', False), ('Edit', False), ('Write', False), ('Bash', False), ('Skill', False),
                                  ('ToolSearch', False), ('NotebookEdit', True), ('mcp__ide__executeCode', True), ('WebFetch', True),
                                  ('SendMessage', True), ('PowerShell', True)):
                with self.subTest(caller=caller, tool=tool):
                    self.assertEqual([flagged], scored('1.6-Beta1', display(caller), tool))

    def test_historical_policies_score_the_nine_roles_exactly_as_before(self):
        """Hand-picked outcomes under the historical versions that must not have moved."""
        cases = (('1.5.5', 'Investigator', 'Edit', True), ('1.5.5', 'Engineer', 'Bash', False), ('1.5.7', 'Documentarian', 'Bash', True),
                 ('1.5.7.2', 'Reviewer', 'Bash', False), ('1.5.7.2', 'Task-Clerk', 'Bash', True), ('1.5.7.4', 'Task-Clerk', 'Bash', False),
                 ('1.5.8-RC4', 'Engineer', 'NotebookEdit', True), ('1.5.7.5', 'Investigator', 'mcp__ide__executeCode', True))
        for version, caller, tool, flagged in cases:
            with self.subTest(version=version, caller=caller, tool=tool):
                self.assertEqual([flagged], scored(version, caller, tool))

    def test_observation_role_names_are_recognised_exactly(self):
        import observations as OB
        for role in PLANNING:
            self.assertEqual(role, OB.canonical_role(role))
            self.assertEqual(role, OB.canonical_role(display(role)))
        for bad in ('Import-Plan', 'general-purpose', 'Explore', 'coordinator ', 'COORDINATOR', 'Coordinator-Advanced', None, 5):
            self.assertIsNone(OB.canonical_role(bad), bad)


class RoleListTests(unittest.TestCase):
    def test_recorder_observability_routing_lists_name_every_role(self):
        self.assertEqual(set(EVERY), set(R.AGENTS))
        self.assertEqual(len(R.AGENTS), len(set(R.AGENTS)))
        self.assertEqual(set(EVERY), set(OBS.SPECIALISTS))
        self.assertEqual(set(EVERY), set(RP.ROLES))
        self.assertEqual(set(EVERY) | {'parent'}, set(RE.ROLES))

    def test_readonly_policy_never_confines_or_denies_planning_shell_but_denies_ide_runner(self):
        project = Path(tempfile.gettempdir())
        for role in PLANNING:
            for label in (role, '-'.join(p.capitalize() for p in role.split('-'))):
                bash = {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'agent_type': label, 'tool_input': {'command': 'echo hi'}}
                ide = {'hook_event_name': 'PreToolUse', 'tool_name': P.NOTEBOOK, 'agent_type': label}
                skill = {'hook_event_name': 'PreSkillShellCommand', 'agent_type': label}
                for profile in ('read-only', 'inherited', 'disabled'):
                    with self.subTest(role=label, profile=profile):
                        self.assertEqual('defer', P.decision(bash, project, profile)[0])
                        self.assertEqual('deny', P.decision(ide, project, profile)[0])
                        self.assertEqual('defer', P.decision(skill, project, profile)[0])
        # The nine existing roles are unchanged.
        for role, _expected in (('engineer', 'defer'), ('Diagnostics-Advanced', 'defer'), ('investigator', 'deny'), ('Task-Clerk', 'deny'), (None, 'deny')):
            ide = {'hook_event_name': 'PreToolUse', 'tool_name': P.NOTEBOOK, 'agent_type': role}
            self.assertEqual('deny' if role in (None, 'investigator', 'Task-Clerk') else 'defer', P.decision(ide, project, 'read-only')[0], role)

    def test_a_role_hook_cannot_claim_a_planning_role(self):
        project = Path(tempfile.gettempdir())
        bash = {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'agent_type': 'Coordinator', 'tool_input': {'command': 'echo'}}
        self.assertEqual('deny', P.decision(bash, project, 'read-only', role='coordinator')[0])

    def test_tool_policy_and_inheritance_for_planning_roles(self):
        for cfg in (CFG_LEGACY, CFG_NAMED, CFG_NATIVE, CFG_EXPLICIT):
            for role in PLANNING:
                policy = I.tool_policy(A + role + '.md', cfg)
                with self.subTest(role=role):
                    if 'tools' in policy:
                        self.assertEqual(['Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent'], policy['tools'][:8])
                        self.assertEqual(['mcp__ide__executeCode'], policy['disallowedTools'])
                    else:
                        self.assertIn('mcp__ide__executeCode', policy['disallowedTools'])
                    self.assertEqual('inherited', I.shell_profile(A + role + '.md', cfg)['effective'])

    def test_hardcoded_role_lists_that_still_name_only_the_existing_roles(self):
        """Report-only inventory: lists in scripts/ and evals/ that name the nine roles but no planning role."""
        stale = []
        pat = re.compile(r"'documentarian'")
        for path in sorted(list((BASE / 'scripts').glob('*.py')) + list((BASE / 'evals').glob('*.py')) + list((BASE / 'evals/harness').glob('*.py'))):
            for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if pat.search(line) and 'task-clerk' in line and 'coordinator' not in line and 'PLANNING' not in line:
                    stale.append(f'{path.relative_to(BASE)}:{n}')
        # Known and judged: historical frozen sets, the eval case catalogue (no case runs a planning role) and read-only-role lists.
        allowed = {'evals/cbm_utilisation.py', 'evals/harness/observations.py', 'evals/harness/runtime_grade.py',
                   'evals/harness/local_cases.py', 'evals/harness/cases.py', 'evals/harness/delegation_graph.py',
                   'evals/operation_routing.py', 'scripts/readonly_policy.py', 'scripts/install.py', 'scripts/upgrade.py'}
        unexpected = [s for s in stale if s.split(':')[0] not in allowed]
        self.assertEqual([], unexpected)


# -- Task-Clerk template against the command cards ---------------------------------------------------------------------

CARDS = BASE / 'skills/taskmaster/references'


def section(text, heading):
    m = re.search(r'(?ms)^### ' + re.escape(heading) + r'\n(.*?)(?=^### |^## |\Z)', text)
    return m[1] if m else None


class TaskClerkTemplateTests(unittest.TestCase):
    def setUp(self):
        self.text = (BASE / 'templates/task-clerk.md').read_text(encoding='utf-8')

    def test_prohibitions_survive(self):
        for needle in ('No file edits, delegation, deletion, bulk mutations, workspace administration, planning, prioritisation or acceptance.',
                       'Never run `bd` or `dolt`, read or edit the board\'s storage, edit files, or use `delete`, `claim-next`, `heartbeat`, `release` or `reclaim` in any form',
                       'never use the worker-queue commands the skill lists',
                       'Removing an edge is refused.', 'There is no dry run.',
                       'Never repeat it', 'never repeat it'):
            self.assertIn(needle, self.text)
        self.assertNotIn('ticket delete', self.text.replace('`delete`', ''))
        for verb in ('claim-next', 'heartbeat', 'reclaim'):
            self.assertNotIn('taskmaster ticket ' + verb, self.text)
            self.assertNotIn('taskmaster board ' + verb, self.text)

    def test_single_create_and_dependency_shapes_match_the_cards(self):
        tickets, rel, queue = (CARDS / n for n in ('tickets.md', 'relationships.md', 'work-queue.md'))
        if not (tickets.exists() and rel.exists() and queue.exists()):
            self.skipTest('taskmaster command cards not present')
        create = section(tickets.read_text(), 'ticket create')
        add = section(rel.read_text(), 'dependency add')
        active = section(queue.read_text(), 'board active')
        self.assertTrue(create and add and active)
        shape = re.search(r'`(taskmaster ticket create --project KEY --title TEXT [^`]*)`', self.text)[1]
        for option in re.findall(r'--[a-z-]+', shape):
            if option in ('--format',):
                continue
            self.assertIn(option, create, option)
        for fragment in ('`--label NAME` (repeatable)', '`--depends-on ID` (repeatable)', '`--parent ID`', '`--acceptance-file PATH`',
                         '`--description-file PATH`', 'data.steps[0].mutation.ids[0]', 'data.ids[0]', 'exit 4'):
            self.assertIn(fragment, create, fragment)
        self.assertIn('taskmaster ticket search TEXT --project KEY --view standard --format json', create)
        dep = re.search(r'`(taskmaster dependency add KEY:ID --depends-on ID --format json)`', self.text)[1]
        self.assertIn('`' + dep + '`', add)
        self.assertIn('dependency list', add)
        self.assertIn('`board active`', self.text)
        self.assertIn('in_progress', active)
        self.assertIn('`--parent ID`', active)
        filters = tickets.read_text()
        for option in ('--label NAME', '--view brief|standard|full|raw', '--all'):
            self.assertIn(option, filters)


class BuildPlanFlowTests(unittest.TestCase):
    def read(self, rel):
        return (BASE / rel).read_text(encoding='utf-8')

    def test_no_plan_approval_authorises_project_creation(self):
        sources = {rel: self.read(rel) for rel in ('templates/build-plan.md', 'skills/tokenmiser-tasks/SKILL.md',
                                                    'skills/tokenmiser-tasks/references/planning.md',
                                                    'skills/tokenmiser-tasks/references/plan-review.md',
                                                    'skills/tokenmiser-tasks/references/execution.md',
                                                    'templates/coordinator.md', 'templates/create-plan.md')}
        for rel, text in sources.items():
            with self.subTest(rel=rel):
                self.assertNotIn('PROJECT CREATE', text)
                self.assertIsNone(re.search(r'(?i)approv\w* (of )?the plan[^.\n]{0,60}(author|creat)\w* (a |the )?project', text))
                self.assertIsNone(re.search(r'(?i)plan approval[^.\n]{0,60}(author|creat)', text))
        for rel in ('templates/build-plan.md', 'skills/tokenmiser-tasks/references/planning.md'):
            blocks = re.findall(r'```text\n(LEVEL: 1.*?)```', sources[rel], re.S)
            self.assertEqual(1, len(blocks), rel)
        self.assertEqual(re.findall(r'```text\n(LEVEL: 1.*?)```', sources['templates/build-plan.md'], re.S),
                         re.findall(r'```text\n(LEVEL: 1.*?)```', sources['skills/tokenmiser-tasks/references/planning.md'], re.S))

    def test_preview_creates_nothing_and_create_dry_runs_and_stops_on_a_dirty_dry_run(self):
        text = self.read('templates/build-plan.md')
        self.assertIn('`preview` runs steps 1 to 5 on an approved plan and creates nothing.', text)
        self.assertIn('the owner\'s approval of a preview that lists the project is the authority, so `preview` never creates anything', text)
        self.assertIn('the server has not dry-run it', text)
        self.assertIn('otherwise stop and report the dry run, leaving the project in place and writing no tickets', text)
        step6 = re.search(r'(?m)^6\. The main thread starts.*$', text)[0]
        for needle in ('Run `emit` again first', 'have Task-Clerk create it', 'dry-runs `manifest.md`', 'applies it only if the dry run is clean'):
            self.assertIn(needle, step6)
        preview_steps = re.search(r'`preview` runs steps (\d) to (\d)', text)
        create_steps = re.search(r'`create` runs steps ([\d, and]+) after', text)
        self.assertEqual(('1', '5'), preview_steps.groups())
        self.assertEqual('1, 2, 3, 6 and 7', create_steps[1])
        # Project creation happens in step 6 only.
        for n in ('1', '2', '3', '4', '5', '7'):
            step = re.search(r'(?m)^' + n + r'\. .*$', text)[0]
            self.assertNotRegex(step, r'(?i)task-clerk (to )?create (it|the project)|have Task-Clerk create it')

    def test_skill_describes_the_same_flow(self):
        skill = self.read('skills/tokenmiser-tasks/SKILL.md')
        planning = self.read('skills/tokenmiser-tasks/references/planning.md')
        for text in (skill, planning):
            self.assertIn('the server has not dry-run it', text)
            self.assertIn('creates nothing', text)
        self.assertIn('that approval also authorises creating a project it lists', skill)
        self.assertIn('Nothing is created at plan approval or in `preview`.', planning)


if __name__ == '__main__':
    unittest.main()
