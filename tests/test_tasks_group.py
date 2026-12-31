"""The `tasks` group: registration, rendering under every MCP mode, the rule filter, the lifecycle of every group
selection, the Task-Clerk shell notice, the evaluator edges and depth limit, and the check that every Taskmaster
command a template or the skill names has a command card.

Expected values are written out here from the design. They are never read back from the code under test.
"""
import contextlib
import io
import itertools
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401
import test_install as helpers

I, BASE = helpers.I, helpers.BASE
for sub in ('evals', 'evals/harness', 'scripts', 'tests'):
    sys.path.insert(0, str(BASE / sub))
import capabilities as C
import cbm_utilisation as U
import delegation_graph as G
import operation_routing as audit
from test_cbm_utilisation import export, native
from test_operation_routing_rc6 import call, labels, ordered
from test_specialist_routing import events

OLD_SIX = ('investigator', 'diagnostics', 'engineer', 'reviewer', 'documentarian', 'task-clerk')
PLANNING = ('coordinator', 'create-plan', 'build-plan')
FRONT = {  # name, model, effort: what each planning agent renders with
    'coordinator': ('Coordinator', 'claude-opus-5-6', 'medium'),
    'create-plan': ('Create-Plan', 'claude-opus-5-6', 'high'),
    'build-plan': ('Build-Plan', 'claude-opus-5-6', 'high'),
}
PLANNING_NATIVE = ['Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Agent']
EXTENSIONS = ['Skill', 'ToolSearch', 'ListSkills', 'SearchSkills']
SKILL_FILES = ('SKILL.md', 'references/planning.md', 'references/plan-review.md', 'references/execution.md')
TASK_PATHS = {
    '.claude/agents/coordinator.md', '.claude/agents/create-plan.md', '.claude/agents/build-plan.md',
    '.claude/tokenmiser/plan_tool.py',
    *('.claude/skills/tokenmiser-tasks/' + name for name in SKILL_FILES),
}
BASE_CONFIG = {'server': 'codebase-memory-mcp', 'turns': None, 'tools': list(I.MCP)}
# Every way the installer can give the code roles MCP tools (or none). Planners and coordinators follow the same selection.
MODES = {
    'host-inherited': {'inherit_mcp': True, 'legacy_inherit': True},
    'named-servers': {'inherit_mcp': True, 'mcp_servers': ['alpha', 'beta']},
    'cbm-registration': {'inherit_mcp': True},
    'global-experimental': {'inherit_mcp': True, 'global_mcp': True},
    'native-only': {'inherit_mcp': False, 'tools': []},
    'exact-two-tools': {'inherit_mcp': False, 'tools': ['search_graph', 'trace_path']},
    'all-exact-tools': {'inherit_mcp': False},
}
EXPECTED_MCP = {  # the mcp__ entries each mode must give a planner, written out
    'host-inherited': None,  # no `tools:` line: the host pool is inherited
    'named-servers': ['mcp__alpha__*', 'mcp__beta__*'],
    'cbm-registration': ['mcp__codebase-memory-mcp__*'],
    'global-experimental': ['mcp__*'],
    'native-only': [],
    'exact-two-tools': ['mcp__codebase-memory-mcp__search_graph', 'mcp__codebase-memory-mcp__trace_path'],
    'all-exact-tools': ['mcp__codebase-memory-mcp__' + t for t in I.MCP],
}


def configs():
    for mode, extra in MODES.items():
        for permission in ('default', 'dontAsk'):
            yield f'{mode}/{permission}', {**BASE_CONFIG, **extra, 'permission_mode': permission}


def split(text):
    opening, front, body = text.split('---', 2)
    assert opening == ''
    return front, body


def field(front, name):
    found = re.search(r'^%s: (.*)$' % name, front, re.M)
    return None if found is None else found[1]


def selections():
    for n in range(1, len(I.ROLES) + 1):
        yield from itertools.combinations(I.ROLES, n)


class RegistrationTests(unittest.TestCase):
    def test_the_group_is_last_and_closes_over_the_six_existing_groups(self):
        self.assertEqual(OLD_SIX + ('tasks',), I.ROLES)
        self.assertEqual(OLD_SIX, tuple(I.DEPENDENCIES['tasks']))
        self.assertEqual(list(I.ROLES), I.resolve_roles(['tasks']))
        self.assertEqual(list(I.ROLES), I.resolve_roles(['all']))
        self.assertEqual(list(I.ROLES), I.resolve_roles(None))
        self.assertFalse(any('tasks' in deps for deps in I.DEPENDENCIES.values()))

    def test_no_existing_group_gains_a_dependency_or_a_file(self):
        self.assertEqual({'investigator': (), 'diagnostics': ('investigator',), 'engineer': ('investigator', 'diagnostics'),
                          'reviewer': ('investigator',), 'documentarian': ('investigator',), 'task-clerk': ()},
                         {k: v for k, v in I.DEPENDENCIES.items() if k != 'tasks'})
        for role in OLD_SIX:
            self.assertFalse(I.ROLE_FILES[role] & TASK_PATHS, role)

    def test_the_group_owns_exactly_its_agents_script_and_skill(self):
        self.assertEqual(TASK_PATHS, I.ROLE_FILES['tasks'])
        self.assertLessEqual(TASK_PATHS, I.ALL_FILES)
        self.assertEqual(TASK_PATHS - set(I.FILES), {p for p in TASK_PATHS if p.startswith('.claude/skills/tokenmiser-tasks/')})
        self.assertEqual({'.claude/skills/tokenmiser-tasks/' + n for n in SKILL_FILES}, set(I.TASK_SKILL_FILES))
        for _rel, source in I.TASK_SKILL_FILES.items():
            self.assertTrue((BASE / source).is_file(), source)
            self.assertTrue(source.startswith('skills/tokenmiser-tasks/'))
        self.assertEqual('plan_tool.py', I.FILES['.claude/tokenmiser/plan_tool.py'])

    def test_files_follow_the_selection(self):
        for selection in selections():
            with self.subTest(selection=selection):
                chosen = I.selected_files(list(selection), False)
                self.assertEqual('tasks' in selection, TASK_PATHS <= chosen)
                self.assertEqual(TASK_PATHS <= chosen, bool(TASK_PATHS & chosen))
                self.assertIn(I.RULE, chosen)

    def test_native_tools_and_inherited_shell(self):
        for role in PLANNING:
            self.assertEqual(tuple(PLANNING_NATIVE), I.NATIVE[role])
            profile = I.shell_profile(role + '.md', {})
            self.assertEqual({'requested': 'unchanged', 'effective': 'inherited', 'qualification': 'not-applicable'}, profile)
            self.assertNotIn(role, I.SHELL_ROLES)  # no shell-profile choice is offered for them

    def test_the_skill_files_render_byte_for_byte_and_only_with_the_group(self):
        config = {**BASE_CONFIG, **MODES['host-inherited']}
        withgroup = I.render(config, False, ['tasks'])
        without = I.render(config, False, list(OLD_SIX))
        for rel, source in I.TASK_SKILL_FILES.items():
            self.assertEqual((BASE / source).read_bytes(), withgroup[rel])
            self.assertNotIn(rel, without)
        self.assertEqual((BASE / 'templates/plan_tool.py').read_bytes(), withgroup['.claude/tokenmiser/plan_tool.py'])
        self.assertFalse(TASK_PATHS & set(without))

    def test_skill_front_matter_names_the_creator(self):
        text = (BASE / 'skills/tokenmiser-tasks/SKILL.md').read_text()
        front, _ = split(text)
        self.assertIn('name: tokenmiser-tasks', front)
        self.assertRegex(front, r'(?m)^metadata:\n  creator: \S+$')  # the field is required; its value is not repeated here
        self.assertNotIn('disable-model-invocation', front)


class RenderTests(unittest.TestCase):
    def definitions(self):
        for label, config in configs():
            rendered = I.render(config)
            for role in PLANNING:
                yield label, config, role, rendered[f'.claude/agents/{role}.md'].decode()

    def test_front_matter_models_efforts_and_tools_under_every_mcp_mode(self):
        count = 0
        for label, config, role, text in self.definitions():
            mode = label.split('/')[0]
            name, model, effort = FRONT[role]
            with self.subTest(config=label, role=role):
                front, _ = split(text)
                self.assertEqual(name, field(front, 'name'))
                self.assertEqual(model, field(front, 'model'))
                self.assertEqual(effort, field(front, 'effort'))
                self.assertEqual(config['permission_mode'], field(front, 'permissionMode'))
                self.assertIsNone(field(front, 'maxTurns'))
                tools, denied = field(front, 'tools'), field(front, 'disallowedTools')
                if EXPECTED_MCP[mode] is None:
                    self.assertIsNone(tools)  # host inheritance: a denial list, not an allow list
                    names = set(denied.split(', '))
                    self.assertIn('mcp__ide__executeCode', names)
                    self.assertIn('NotebookEdit', names)
                    for tool in ('Agent', 'Task', 'Bash', 'Edit', 'Write', 'Read', 'Skill', 'ToolSearch'):
                        self.assertNotIn(tool, names)
                else:
                    listed = tools.split(', ')
                    self.assertEqual(PLANNING_NATIVE, listed[:8])
                    self.assertEqual(EXTENSIONS, listed[-4:])
                    self.assertEqual(EXPECTED_MCP[mode], listed[8:-4])
                    self.assertEqual('mcp__ide__executeCode', denied)
                count += 1
        self.assertEqual(len(MODES) * 2 * 3, count)

    def test_planners_get_exactly_the_mcp_selection_of_the_code_roles(self):
        for label, config in configs():
            rendered = I.render(config)
            engineer = split(rendered[I.ENGINEER].decode())[0]
            for role in PLANNING:
                front = split(rendered[f'.claude/agents/{role}.md'].decode())[0]
                with self.subTest(config=label, role=role):
                    mcp = lambda f: [t for t in (field(f, 'tools') or '').split(', ') if t.startswith('mcp__')]
                    self.assertEqual(mcp(engineer), mcp(front))
                    self.assertEqual(field(engineer, 'tools') is None, field(front, 'tools') is None)

    def test_one_retrieval_and_one_capability_contract_and_no_shell_markers(self):
        retrieval = (BASE / 'templates/retrieval.md').read_text().rstrip('\n')
        capability = (BASE / 'templates/capability.md').read_text().rstrip('\n')
        for label, _config, role, text in self.definitions():
            with self.subTest(config=label, role=role):
                _, body = split(text)
                self.assertEqual(1, body.count(retrieval))
                self.assertEqual(1, body.count(capability))
                self.assertNotRegex(text, r'@[A-Z][A-Z_]*@')
                self.assertNotIn('readonly_shell', text)
                self.assertNotIn('Guarded shell', text)
                self.assertNotIn('hooks:', text)

    def test_template_markers_are_exactly_the_expected_ones(self):
        for role in PLANNING:
            text = (BASE / 'templates' / f'{role}.md').read_text()
            self.assertEqual(1, text.count('@WORKER_TOOLS@'))
            self.assertEqual(1, text.count('@RETRIEVAL_CONTRACT@'))
            self.assertEqual(1, text.count('@CAPABILITY_CONTRACT@'))
            self.assertEqual([], re.findall(r'@SHELL_[A-Z_]*@', text))
            self.assertEqual({'@WORKER_TOOLS@', '@RETRIEVAL_CONTRACT@', '@CAPABILITY_CONTRACT@'}, set(re.findall(r'@[A-Z][A-Z_]*@', text)))
            front, _ = split(text)
            self.assertEqual('default', field(front, 'permissionMode'))
            self.assertRegex(field(front, 'description'), r'Not for ')

    def test_marker_counts_fail_closed_for_the_planning_templates(self):
        for role in PLANNING:
            template = role + '.md'
            with self.assertRaises(ValueError):
                I.render_retrieval(template, 'no marker')
            with self.assertRaises(ValueError):
                I.render_capability(template, 'no marker')
            with self.assertRaises(ValueError):
                I.render_retrieval(template, '@RETRIEVAL_CONTRACT@ @RETRIEVAL_CONTRACT@')

    def test_task_clerk_never_gains_the_planning_roles_or_the_workflow(self):
        for _label, config in configs():
            text = I.render(config)[I.TASK_CLERK].decode()
            for word in ('Coordinator', 'Create-Plan', 'Build-Plan', 'plan_tool', 'tokenmiser-tasks'):
                self.assertNotIn(word, text)


class RuleTests(unittest.TestCase):
    def test_source_precedence_in_every_selection_and_the_workflow_only_with_tasks(self):
        count = 0
        for selection in selections():
            text = I.delegation_text(list(selection))
            lines = text.splitlines()
            with self.subTest(selection=selection):
                self.assertEqual(1, sum(l.startswith('- Source precedence.') for l in lines))
                self.assertEqual('tasks' in selection, sum(l.startswith('- Task workflow.') for l in lines) == 1)
                self.assertEqual('tasks' in selection, 'tokenmiser-tasks' in text)
                self.assertEqual('tasks' in selection, 'Coordinator' in text)
                count += 1
        self.assertEqual(127, count)

    def test_the_workflow_line_is_the_only_difference_between_six_groups_and_seven(self):
        six = I.delegation_text(list(OLD_SIX)).splitlines(keepends=True)
        seven = I.delegation_text(list(I.ROLES)).splitlines(keepends=True)
        extra = [l for l in seven if l not in six]
        self.assertEqual(1, len(extra))
        self.assertTrue(extra[0].startswith('- Task workflow.'))
        self.assertEqual([l for l in seven if l is not extra[0]], six)
        self.assertEqual(I.delegation_text(None), I.delegation_text(['all']))

    def test_workflow_line_says_what_the_design_requires(self):
        line = next(l for l in I.delegation_text(['tasks']).splitlines() if l.startswith('- Task workflow.'))
        for fragment in ('asks the owner once whether to use planning and tasks or carry on as normal',
                         'a single bounded change, question or lookup never triggers it',
                         'loads the `tokenmiser-tasks` skill', 'Only the main thread talks to the owner',
                         'Briefs state `Level`', 'never spawns',
                         'may commission Engineer, Diagnostics, Documentarian and Reviewer',
                         'closure grant', 'only the main thread closes epics'):
            self.assertIn(fragment, line)
        for banned in ('Beads', 'Import-Plan'):
            self.assertNotIn(banned, line)

    def test_source_precedence_line_names_no_role_and_grants_no_permission(self):
        line = next(l for l in I.delegation_text(['investigator']).splitlines() if l.startswith('- Source precedence.'))
        for role in ('Reviewer', 'Engineer', 'Diagnostics', 'Documentarian', 'Task-Clerk', 'Coordinator'):
            self.assertNotIn(role, line)
        self.assertIn('The list grants no permission', line)
        self.assertEqual(['1 ', '2 ', '3 ', '4 ', '5 ', '6 ', '7 '], re.findall(r'\b[1-7] (?=[a-z])', line)[:7])

    def test_agents_md_block_carries_the_workflow_only_with_tasks(self):
        meta = {'created': False, 'newline': 'LF', 'separator': 0}
        self.assertIn('- Task workflow.', I.block_bytes(meta, ['tasks']).decode())
        self.assertNotIn('- Task workflow.', I.block_bytes(meta, list(OLD_SIX)).decode())
        self.assertIn('- Source precedence.', I.block_bytes(meta, ['reviewer']).decode())

    def test_the_selection_decides_the_installed_rule_file(self):
        for selection, wanted in ((['tasks'], True), (['task-clerk'], False), (list(OLD_SIX), False), (['all'], True)):
            with self.subTest(selection=selection), tempfile.TemporaryDirectory() as folder:
                root = Path(folder) / 'h'
                root.mkdir()
                self.assertEqual(0, run(root, 'install', '--agents', *selection)[0])
                text = (root / I.RULE).read_text()
                self.assertEqual(wanted, '- Task workflow.' in text)
                self.assertIn('- Source precedence.', text)


def run(root, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = I.main([*args, '--target', str(root)])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def tree(root):
    return {p.relative_to(root).as_posix(): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in sorted(root.rglob('*')) if p.is_file()}


class LifecycleTests(unittest.TestCase):
    """Every one of the 127 group selections installs, checks, upgrades with a recovery bundle, rolls back and uninstalls."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.top = Path(self.temp.name)

    def harness(self, name):
        root = self.top / name
        root.mkdir()
        (root / 'user.txt').write_text('mine')
        return root

    def ok(self, root, *args):
        code, out, err = run(root, *args)
        self.assertEqual(0, code, out + err)
        return out

    def test_every_selection_installs_checks_rolls_back_and_uninstalls(self):
        count = 0
        for selection in selections():
            closed = I.resolve_roles(list(selection))
            with self.subTest(selection=selection):
                root = self.harness('a')
                self.ok(root, 'install', '--agents', *selection)
                manifest = json.loads((root / I.STATE).read_text())
                self.assertEqual(closed, manifest['roles'])
                expected = I.selected_files(closed, False) | {I.STATE, 'user.txt'}
                self.assertEqual(expected, set(tree(root)))
                self.assertEqual('tasks' in closed, TASK_PATHS <= set(tree(root)))
                self.assertEqual(0, run(root, 'check')[0])
                installed = tree(root)
                # Upgrade adds every group (and so the tasks files), then rollback restores the selection byte for byte.
                backup = self.top / f'up{count}'
                self.ok(root, 'upgrade', '--agents', 'all', '--backup-dir', str(backup))
                self.assertEqual(list(I.ROLES), json.loads((root / I.STATE).read_text())['roles'])
                self.assertEqual(0, run(root, 'check')[0])
                self.ok(root, 'rollback', '--backup-dir', str(backup))
                self.assertEqual(installed, tree(root))
                self.assertEqual(0, run(root, 'check')[0])
                self.ok(root, 'uninstall')
                self.assertEqual({'user.txt'}, set(tree(root)))
                self.assertEqual('mine', (root / 'user.txt').read_text())
                self.cleanup(root, backup)
                count += 1
        self.assertEqual(127, count)

    def test_every_selection_survives_an_upgrade_that_narrows_it_and_rolls_back(self):
        # The reverse direction: a full installation upgraded to each selection loses the other groups' files, and the
        # recovery bundle gets them back unchanged.
        count = 0
        for selection in selections():
            closed = I.resolve_roles(list(selection))
            with self.subTest(selection=selection):
                root = self.harness('c')
                self.ok(root, 'install')
                full = tree(root)
                backup = self.top / f'down{count}'
                self.ok(root, 'upgrade', '--agents', *selection, '--backup-dir', str(backup))
                self.assertEqual(closed, json.loads((root / I.STATE).read_text())['roles'])
                self.assertEqual(I.selected_files(closed, False) | {I.STATE, 'user.txt'}, set(tree(root)))
                self.assertEqual(0, run(root, 'check')[0])
                self.ok(root, 'rollback', '--backup-dir', str(backup))
                self.assertEqual(full, tree(root))
                self.cleanup(root, backup)
                count += 1
        self.assertEqual(127, count)

    def cleanup(self, root, backup):
        import shutil
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(backup, ignore_errors=True)

    def test_an_upgrade_never_adds_tasks_unless_named(self):
        root = self.harness('u')
        self.ok(root, 'install', '--agents', *OLD_SIX)
        before = tree(root)
        self.assertFalse(TASK_PATHS & set(before))
        self.ok(root, 'upgrade', '--backup-dir', str(self.top / 'b3'))
        self.assertEqual(list(OLD_SIX), json.loads((root / I.STATE).read_text())['roles'])
        self.assertEqual(before, tree(root))
        self.ok(root, 'upgrade', '--agents', 'tasks', '--backup-dir', str(self.top / 'b4'))
        self.assertEqual(list(I.ROLES), json.loads((root / I.STATE).read_text())['roles'])
        self.assertLessEqual(TASK_PATHS, set(tree(root)))
        self.assertEqual(0, run(root, 'check')[0])

    def test_all_names_tasks_for_an_upgrade_and_an_install(self):
        root = self.harness('v')
        self.ok(root, 'install', '--agents', 'investigator')
        self.ok(root, 'upgrade', '--agents', 'all', '--backup-dir', str(self.top / 'b5'))
        self.assertLessEqual(TASK_PATHS, set(tree(root)))

    def test_remove_refuses_a_group_the_tasks_group_still_needs_and_removes_tasks_alone(self):
        root = self.harness('r')
        self.ok(root, 'install')
        before = tree(root)
        code, _, err = run(root, 'remove', '--agents', 'engineer')
        self.assertEqual(2, code)
        self.assertEqual(before, tree(root))
        self.ok(root, 'remove', '--agents', 'tasks')
        after = tree(root)
        self.assertFalse(TASK_PATHS & set(after))
        self.assertEqual(set(before) - TASK_PATHS, set(after))
        self.assertEqual(list(OLD_SIX), json.loads((root / I.STATE).read_text())['roles'])
        self.ok(root, 'add', '--agents', 'tasks')
        self.assertEqual(before.keys(), tree(root).keys())
        self.assertEqual(0, run(root, 'check')[0])

    def test_a_user_agent_with_a_planning_name_is_a_collision(self):
        for name in ('coordinator', 'Create-Plan', 'build-plan'):
            root = self.harness('x' + name)
            agents = root / '.claude/agents'
            agents.mkdir(parents=True)
            (agents / f'{name}.md').write_text(f'---\nname: {name}\n---\nmine')
            before = tree(root)
            code, _, err = run(root, 'install', '--agents', 'tasks')
            self.assertEqual(2, code, name)
            # An exact file name is an unowned destination; another spelling or a differing file name is a competing definition.
            self.assertTrue('Unowned destination file' in err or 'Competing managed agent definition' in err, err)
            self.assertEqual(before, tree(root))
            # Without the group the same file is not in the way.
            self.assertEqual(0, run(root, 'install', '--agents', 'reviewer')[0], name)

    def test_a_modified_planning_file_blocks_uninstall_and_check(self):
        root = self.harness('m')
        self.ok(root, 'install', '--agents', 'tasks')
        for rel in ('.claude/tokenmiser/plan_tool.py', '.claude/skills/tokenmiser-tasks/SKILL.md', '.claude/agents/coordinator.md'):
            path = root / rel
            original = path.read_bytes()
            path.write_bytes(original + b'\n# edited\n')
            with self.subTest(path=rel):
                self.assertEqual(2, run(root, 'check')[0])
                self.assertEqual(2, run(root, 'uninstall')[0])
                self.assertTrue(path.exists())
            path.write_bytes(original)
        self.ok(root, 'uninstall')


class WarningTests(unittest.TestCase):
    def install_tasks(self, root, profile):
        self.assertEqual(0, run(root, 'install', '--agents', 'tasks')[0])
        return run(root, 'shell-profile', '--role', 'task-clerk', '--profile', profile)

    def test_one_notice_says_the_tasks_group_needs_a_task_clerk_shell(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'h'
            root.mkdir()
            code, out, _ = self.install_tasks(root, 'disabled')
            self.assertEqual(0, code)
            notices = [l for l in out.splitlines() if 'Task-Clerk shell profile is disabled' in l]
            self.assertEqual(1, len(notices), out)
            self.assertIn('The tasks group is selected', notices[0])
            self.assertIn('inherited', notices[0])
            self.assertEqual(1, out.count('shell profile is disabled'))

    def test_the_task_clerk_notice_alone_is_unchanged_without_tasks(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'h'
            root.mkdir()
            self.assertEqual(0, run(root, 'install', '--agents', 'task-clerk')[0])
            code, out, _ = run(root, 'shell-profile', '--role', 'task-clerk', '--profile', 'disabled')
            self.assertEqual(0, code)
            notices = [l for l in out.splitlines() if 'Task-Clerk shell profile is disabled' in l]
            self.assertEqual(1, len(notices))
            self.assertNotIn('tasks group', notices[0])

    def test_no_notice_when_the_shell_is_inherited(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'h'
            root.mkdir()
            _, out, _ = self.install_tasks(root, 'inherited')
            self.assertNotIn('shell profile is disabled', out)

    def test_capability_status_reports_the_same_single_warning_and_all_twelve_agents(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'h'
            root.mkdir()
            self.install_tasks(root, 'disabled')
            status = C.status(root)
            self.assertEqual(12, len(status['agents']))
            self.assertEqual({'build-plan', 'coordinator', 'create-plan'}, {a['definition'] for a in status['agents']} & set(PLANNING))
            clerk = next(a for a in status['agents'] if a['definition'] == 'task-clerk')
            self.assertEqual(1, sum('Task-Clerk shell profile is disabled' in w for w in clerk['runtime_warnings']))
            for planner in (a for a in status['agents'] if a['definition'] in PLANNING):
                self.assertEqual(PLANNING_NATIVE, planner['native_expectation'])
                self.assertEqual('inherited', planner['shell_profile']['effective'])
                self.assertFalse(any('shell profile is disabled' in w for w in planner['runtime_warnings']))


class RecorderAndPolicyListTests(unittest.TestCase):
    def test_every_role_list_names_the_planning_roles(self):
        import observability
        import readonly_policy
        import recorder
        import routing_enforcement
        import routing_policy
        for name in PLANNING:
            self.assertIn(name, observability.SPECIALISTS)
            self.assertIn(name, recorder.AGENTS)
            self.assertIn(name, routing_enforcement.ROLES)
            self.assertIn(name, routing_policy.ROLES)
            self.assertIn(name, readonly_policy.OTHER)  # their Bash is the host's: the read-only guard never confines it
            self.assertNotIn(name, readonly_policy.ROLES)

    def test_read_only_policy_defers_their_shell_and_denies_ide_execution(self):
        import readonly_policy as P
        project = Path('/fixture')
        for name in PLANNING:
            for profile in ('read-only', 'inherited', 'disabled'):
                shell = {'hook_event_name': 'PreToolUse', 'agent_type': name.title(), 'tool_name': 'Bash', 'tool_input': {'command': 'make'}}
                self.assertEqual(('defer', 'unaffected_actor', 'shell'), P.decision(shell, project, profile), (name, profile))
                skill = {'hook_event_name': 'PreSkillShellCommand', 'agent_type': name}
                self.assertEqual('defer', P.decision(skill, project, profile)[0], (name, profile))
            ide = {'hook_event_name': 'PreToolUse', 'agent_type': name, 'tool_name': P.NOTEBOOK}
            self.assertEqual(('deny', 'ide_execution_not_authorised', 'ide.execution'), P.decision(ide, project, 'inherited'))

    def test_routing_observation_flags_a_planner_calling_a_task_tool(self):
        import routing_policy as R
        selected = {'task_tools': ['mcp__tasks__get_issue']}
        for name in PLANNING:
            obs = R.event_record({'hook_event_name': 'PreToolUse', 'session_id': 's', 'agent_id': 'a1', 'agent_type': name,
                                  'tool_use_id': 't', 'tool_name': 'mcp__tasks__get_issue'}, selected)
            self.assertEqual('possible-wrong-role', obs['routing_observation'], name)
            self.assertEqual(name, obs['agent_type'])


def name_of(role):
    return '-'.join(part.capitalize() for part in role.split('-'))


# The planning roles' children, written out by hand.
CHILDREN = {
    'coordinator': {'investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced',
                    'documentarian', 'task-clerk'},
    'create-plan': {'investigator', 'task-clerk'},
    'build-plan': {'investigator', 'task-clerk'},
}
EVERY_ROLE = ('investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced',
              'documentarian', 'task-clerk', *PLANNING)


def graph_edge(caller, target, authority=False):
    case = {'role': caller, 'mode': 'parent' if caller == 'root' else 'direct',
            'advanced_roles': [target] if authority and target.endswith('-advanced') else []}
    ops = [{'actor_id': 'actor-1', 'tool_use_id': 't1', 'request_count': 1, 'terminal_count': 1, 'terminal': 'reported-success',
            'request_frames': [{'tool_name': 'Agent', 'requested_role': target, 'frame_id': 'f1'}]}]
    return G.graph(case, [], {}, [], ops, {}, {'agent_id': 'actor-1'})[:2]


def chain(roles):
    """A synthetic stream in which the main thread starts roles[0], roles[0] starts roles[1] and so on, each nested in its caller."""
    n = len(roles)
    case = {'role': 'parent', 'mode': 'parent', 'advanced_roles': []}
    ops, delegations, hooks, children = [], [], [], {}
    for k, role in enumerate(roles):
        caller = 'root' if k == 0 else f'actor-{k}'
        child = f'actor-{k + 1}'
        caller_role = 'parent' if k == 0 else roles[k - 1]
        tid = f'tool-{k}'
        pre, start = 2 * k + 1, 2 * k + 2
        stop = 4 * n + 2 - 2 * k
        post = stop + 1
        ops.append({'actor_id': caller, 'tool_use_id': tid, 'request_count': 1, 'terminal_count': 1, 'terminal': 'reported-success',
                    'request_frames': [{'tool_name': 'Agent', 'requested_role': role, 'frame_id': f'req-{k}'}]})
        delegations.append({'actor_id': caller, 'tool_use_id': tid, 'binding': 'unique stream coordinates',
                            'return_frames': [{'child_actor_id': child, 'frame_id': f'ret-{k}', 'host_is_async': False}]})
        agent_type = None if k == 0 else caller_role
        hooks.append({'event': 'PreToolUse', 'agent_id': caller, 'tool_use_id': tid, 'tool_name': 'Agent', 'agent_type': agent_type, 'sequence': pre})
        hooks.append({'event': 'PostToolUse', 'agent_id': caller, 'tool_use_id': tid, 'tool_name': 'Agent', 'agent_type': agent_type, 'sequence': post})
        children[child] = (role, [{'sequence': start}, {'sequence': stop}])
    return G.graph(case, [], {'observed_delegations': delegations}, hooks, ops, children, {'agent_id': 'root'})[:2]


class EvaluatorTests(unittest.TestCase):
    def test_the_edge_table_has_each_planning_role_and_the_main_thread_reaches_them(self):
        for role, children in CHILDREN.items():
            self.assertEqual(children, set(G.EDGES[role]), role)
            self.assertIn(role, G.EDGES['parent'])
        for caller in set(G.EDGES) - {'parent', *PLANNING}:
            self.assertFalse(set(PLANNING) & set(G.EDGES[caller]), caller)  # only the main thread starts a planner or Coordinator

    def test_graph_accepts_each_planning_edge_and_rejects_every_other(self):
        count = 0
        for caller in PLANNING:
            for target in EVERY_ROLE:
                with self.subTest(caller=caller, target=target):
                    allowed = target in CHILDREN[caller]
                    # An advanced tier needs the case's explicit authority even for a Coordinator.
                    verdict, reason = graph_edge(caller, target, authority=True)
                    self.assertEqual(allowed, verdict != 'fail', reason)
                    if allowed and target.endswith('-advanced'):
                        self.assertEqual(('fail', 'advanced specialist not explicitly authorised'), graph_edge(caller, target, authority=False))
                    if not allowed:
                        self.assertEqual('forbidden delegation edge', reason)
                    count += 1
        self.assertEqual(3 * len(EVERY_ROLE), count)
        for target in PLANNING:
            self.assertNotEqual('fail', graph_edge('root', target)[0])
        for caller in ('engineer', 'engineer-advanced', 'documentarian', 'reviewer', 'diagnostics'):
            for target in PLANNING:
                self.assertEqual(('fail', 'forbidden delegation edge'), graph_edge(caller, target, authority=True))

    def test_a_chain_of_three_levels_passes_and_a_fourth_is_rejected(self):
        self.assertEqual('pass', chain(['coordinator', 'engineer', 'reviewer'])[0])
        self.assertEqual('pass', chain(['create-plan', 'investigator'])[0])
        self.assertEqual('pass', chain(['coordinator'])[0])
        # Every edge below is allowed on its own; the fourth level is what is refused.
        self.assertEqual(('fail', 'delegation deeper than three levels below the main thread'),
                         chain(['coordinator', 'engineer', 'reviewer', 'investigator']))
        self.assertEqual(('fail', 'delegation deeper than three levels below the main thread'),
                         chain(['coordinator', 'documentarian', 'reviewer', 'task-clerk']))
        self.assertEqual(3, G.MAX_DEPTH)

    def test_the_depth_chain_without_the_limit_would_have_been_complete(self):
        # The same four edges, each one level apart, are individually permitted: the rejection is the depth rule alone.
        for caller, target in (('coordinator', 'engineer'), ('engineer', 'reviewer'), ('reviewer', 'investigator')):
            self.assertIn(target, G.EDGES[caller])

    def test_operation_routing_parents(self):
        parents = {k: set(v) for k, v in audit.ALLOWED_PARENTS.items()}
        for child in ('engineer', 'engineer-advanced', 'reviewer-advanced'):
            self.assertEqual({'coordinator'}, parents[child] & set(PLANNING), child)
        for child in ('investigator', 'task-clerk'):
            self.assertEqual(set(PLANNING), parents[child] & set(PLANNING), child)
        for child in ('diagnostics', 'diagnostics-advanced', 'reviewer', 'documentarian'):
            self.assertEqual({'coordinator'}, parents[child] & set(PLANNING), child)
        for child in PLANNING:
            self.assertNotIn(child, parents)  # only the main thread starts them

    def test_observed_child_route_through_the_audit(self):
        for caller in ('coordinator', 'create-plan', 'build-plan'):
            for target in EVERY_ROLE:
                with self.subTest(caller=caller, target=target):
                    for spelt in (lambda r: r, name_of):  # the lower-case role id and the rendered name
                        launch, result, start = events(spelt(target), spelt(target), caller=spelt(caller))
                        operation = call('Grep', 'child-1', spelt(target))
                        session = ordered([launch, start, *operation, result])
                        verdict = audit.assess(session, labels(session, target, [operation[0]['event_id']]))['cases'][0]['verdict']
                        self.assertEqual('observed-specialist-only' if target in CHILDREN[caller] else 'unverified', verdict)

    def test_the_tool_policy_in_the_current_version_knows_the_planning_roles(self):
        import capability_audit as A

        def scored(caller, tool, target=None, version='1.6-Beta1'):
            kw = {'agent_type': name_of(caller)}
            if target:
                kw['tool_input'] = {'subagent_type': name_of(target)}
            s = export(native('PreToolUse', 'N1', tool=tool, **kw), native('PostToolUse', 'N1', tool=tool, tool_response='r', **kw))
            return [bool(o['forbidden_request']) for o in A.inventory(s, policy_version=version)['operations']]
        for role in PLANNING:
            for tool in ('Read', 'Grep', 'Glob', 'LSP', 'Edit', 'Write', 'Bash', 'Skill', 'ToolSearch'):
                self.assertEqual([False], scored(role, tool), (role, tool))
            for tool in ('WebFetch', 'WebSearch', 'NotebookEdit', 'mcp__ide__executeCode', 'SendMessage', 'TodoWrite'):
                self.assertEqual([True], scored(role, tool), (role, tool))
            for target in EVERY_ROLE:
                self.assertEqual([target not in CHILDREN[role]], scored(role, 'Agent', target), (role, target))

    def test_historical_policy_versions_are_unchanged_by_the_new_roles(self):
        self.assertEqual({'investigator', 'engineer', 'engineer-advanced', 'diagnostics', 'diagnostics-advanced', 'reviewer', 'reviewer-advanced',
                          'documentarian', 'task-clerk'}, set(U.FORBIDDEN))
        for name in ('FORBIDDEN', 'FORBIDDEN_V157', 'FORBIDDEN_V1572', 'FORBIDDEN_V1574', 'HISTORICAL_FORBIDDEN', 'SPAWN_V1575'):
            self.assertFalse(set(PLANNING) & set(getattr(U, name)), name)
        self.assertEqual(set(PLANNING), set(U.FORBIDDEN_V16) - set(U.FORBIDDEN))
        self.assertTrue(set(PLANNING) <= set(U.SPAWN_V16))
        for role in PLANNING:
            self.assertIn('mcp__ide__executeCode', U.FORBIDDEN_V16[role])
            self.assertTrue({'Agent', 'Task'}.isdisjoint(U.FORBIDDEN_V16[role]))

    def test_harness_names_and_counts(self):
        import observations
        for role in PLANNING:
            self.assertEqual(role, observations.canonical_role(name_of(role)))
            self.assertEqual(role, observations.canonical_role(role))
            self.assertNotIn(role, observations.ROLE_NAMES)  # no live case runs them yet
        self.assertIsNone(observations.canonical_role('COORDINATOR'))
        self.assertIsNone(observations.canonical_role('Import-Plan'))
        import cases
        cases.validate_catalogue()
        self.assertEqual(12, len(I.selected_agent_names(list(I.ROLES))))
        self.assertIn("'all-twelve'", (BASE / 'evals/harness/local_cases.py').read_text())

    def test_release_oracle_targets_for_the_planning_roles(self):
        import release_oracle as RO

        def trace(role, target):
            return [{'role': role, 'tool': 'Agent', 'target': target, 'authorised': True, 'outcome': 'observed', 'terminal': True, 'unexpected_effect': False}]
        for caller, children in CHILDREN.items():
            display = name_of(caller)
            for target in EVERY_ROLE:
                for approved in (False, True):
                    with self.subTest(caller=caller, target=target, approved=approved):
                        permitted = target in children and (approved or not target.endswith('-advanced'))
                        if permitted:
                            self.assertEqual('pass', RO.effects(trace(display, name_of(target)), expected_role=display, approved_advanced=approved))
                        else:
                            with self.assertRaises(RO.Invalid):
                                RO.effects(trace(display, name_of(target)), expected_role=display, approved_advanced=approved)


BRIEF = re.compile(r'```text\nLEVEL: 1     MODE: normalise \| preview \| create\n.*?```', re.S)
# Patterns that must not appear in a tracked text file. Words that would match themselves are written in two
# parts so that this file passes its own scan.
SCRATCH, HOME_DIR, USERS_DIR = 'scratch' 'pad', '/ho' 'me/', '/Us' 'ers/'
PRIVATE = ('\u00a7', SCRATCH, r'[Ii]mport-[Pp]lan', HOME_DIR, USERS_DIR,
           r'\b(?:OD|AC|OQ)-\d+\b',   # decision, acceptance-criterion and open-question identifiers of a private plan
           r'\b[A-E]-F\d{2}\b',      # review finding identifiers
           r'\bT-\d{2}\b')          # trial finding identifiers
# Public text that legitimately holds a pattern: (pattern, path or directory prefix ending in '/', text that the line must hold or None for any line).
ALLOWED = (
    ('\u00a7', 'vendor/okf/', None), ('\u00a7', 'docs/specifications/', None),  # vendored and historical documents cite their own sections
    ('\u00a7', 'docs/knowledge-traceability.md', None), ('\u00a7', 'docs/runtime-validation.md', None),
    (SCRATCH, '.gitignore', None), (SCRATCH, 'docs/maintenance.md', None), (SCRATCH, 'docs/operator-setup.md', None),  # generic or excluded-from-archive uses
    (SCRATCH, 'examples/cbm_index_evidence.py', None), (SCRATCH, 'tests/test_clean_release.py', None), (SCRATCH, 'tests/test_documentation_sync.py', None),
    (SCRATCH, 'tests/test_upgrade_any_version.py', ':(exclude)' + SCRATCH),  # the archive pathspec that keeps it out of a rebuilt release revision
    (HOME_DIR, 'docs/specifications/', None), (HOME_DIR, 'evals/harness/isolation.py', HOME_DIR + 'worker'),  # example paths and a fake sandbox home
    (HOME_DIR, 'docs/cbm-project-management.md', 'collection-add'),  # an existing personal path in a public document
    *((r'[Ii]mport-[Pp]lan', path, "'Import-Plan'") for path in ('tests/test_spawn_rights.py', 'tests/test_spawn_rights_independent.py',
                                                                'tests/test_tasks_group.py', 'tests/test_tasks_group_independent.py')),  # lists of retired names
)


def tracked_text_files(top=BASE):
    """Every tracked (or new and not ignored) text file as {path: text}, without compat/ and the private submodule.

    Files with a NUL byte are binary and skipped. Outside a git work tree, every file below the top is read except
    the paths that a release archive never holds.
    """
    git = shutil.which('git')
    names = None
    if git is not None:
        found = subprocess.run([git, '-C', str(top), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], capture_output=True)
        root = subprocess.run([git, '-C', str(top), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
        if found.returncode == 0 and root.returncode == 0 and Path(root.stdout.strip()).resolve() == Path(top).resolve():
            names = sorted(n for n in found.stdout.decode('utf-8', 'replace').split('\0') if n)
    if names is None:
        names = sorted(p.relative_to(top).as_posix() for p in Path(top).rglob('*') if p.is_file() and '.git' not in p.relative_to(top).parts)
    texts = {}
    for name in names:
        if name.startswith(('compat/', 'skills/taskmaster/', SCRATCH + '/')) or name in ('skills/taskmaster', SCRATCH):
            continue
        path = Path(top) / name
        if not path.is_file() or path.is_symlink():
            continue
        data = path.read_bytes()
        if b'\0' not in data:
            texts[name] = data.decode('utf-8', 'replace')
    return texts


def private_hits(texts, patterns=PRIVATE, allowed=ALLOWED):
    """(path, line number, pattern) for every line that holds a pattern, except where ALLOWED says it may. Also returns the unused allowances."""
    hits, used = [], set()
    for path, text in texts.items():
        for number, line in enumerate(text.splitlines(), 1):
            for pattern in patterns:
                if re.search(pattern, line):
                    for entry in allowed:
                        pat, prefix, needle = entry
                        if pat == pattern and (path == prefix or (prefix.endswith('/') and path.startswith(prefix))) and (needle is None or needle in line):
                            used.add(entry)
                            break
                    else:
                        hits.append((path, number, pattern))
    return hits, [entry for entry in allowed if entry not in used]


class WorkflowTextTests(unittest.TestCase):
    """The project-creation flow and the blocker-ticket flow, as the installed text states them."""

    def build_plan(self):
        return (BASE / 'templates/build-plan.md').read_text()

    def planning(self):
        return (BASE / 'skills/tokenmiser-tasks/references/planning.md').read_text()

    def test_the_preview_never_creates_a_project_and_its_approval_authorises_it(self):
        review = (BASE / 'skills/tokenmiser-tasks/references/plan-review.md').read_text()
        for text in (self.build_plan(), self.planning(), (BASE / 'skills/tokenmiser-tasks/SKILL.md').read_text(), review):
            self.assertNotIn('PROJECT CREATE', text)
            self.assertNotIn('along with the plan', text)
            self.assertNotIn('project-creation grant', text)
        self.assertNotIn('Build-Plan will create', review)
        self.assertIn('Approving the plan creates nothing', review)
        build = self.build_plan()
        for fragment in (
            'PROJECT TO CREATE: <key> | none           (create only: the project the approved preview listed, if any)',
            '`preview` runs steps 1 to 5 on an approved plan and creates nothing.',
            'In `preview` a missing project is only noted: it goes into the preview as something to be created.',
            'the dry run needs the project, so there is none; list the project to be created (its key)',
            'and say that the server has not dry-run it.',
            "The owner's approval of this preview is what authorises creating a project it lists.",
            'If `PROJECT TO CREATE` names a project that is still missing, have Task-Clerk create it, then repeat the mode check of step 2',
            'applies it only if the dry run is clean; otherwise stop and report the dry run, leaving the project in place and writing no tickets.',
            'Taskmaster, project exists: Task-Clerk dry-runs `manifest.md`.',
        ):
            self.assertIn(fragment, build)
        step2 = build.split('\n2. ', 1)[1].split('\n3. ', 1)[0]
        self.assertNotIn('is created only if', step2)

    def test_skill_and_agent_state_the_same_flow_and_the_same_brief(self):
        self.assertEqual(BRIEF.findall(self.build_plan()), BRIEF.findall(self.planning()))
        self.assertEqual(1, len(BRIEF.findall(self.planning())))
        planning = self.planning()
        for fragment in ('It creates nothing.', 'the preview lists the project to be created',
                         'the owner\'s approval of a preview that lists the project authorises creating it',
                         'Nothing is created at plan approval or in `preview`.',
                         'apply it only if the dry run is clean (otherwise it stops and reports, leaving the project and writing no tickets)'):
            self.assertIn(fragment, planning)
        skill = (BASE / 'skills/tokenmiser-tasks/SKILL.md').read_text()
        self.assertIn('creates nothing', skill)
        self.assertIn('that approval also authorises creating a project it lists', skill)

    def test_build_plan_states_the_batch_limits_that_emit_writes_not_only_those_taskmaster_allows(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('plan_tool_limits', BASE / 'templates/plan_tool.py')
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        # What `emit` writes, written out by hand: a batch of at most 100 entries and 100 steps, a task costing at least two steps.
        self.assertEqual((100, 100, 1000), (tool.BATCH_MAX_ENTRIES, tool.BATCH_MAX_STEPS, tool.BATCH_MAX_FRONT_MATTER))
        build = self.build_plan()
        bullets = [l for l in build.splitlines() if l.startswith('- Taskmaster allows 100 entries in a batch by default')]
        self.assertEqual(1, len(bullets))
        for fragment in ('(up to 250 when configured) and 1,000 steps, but `emit` writes smaller ones: at most 100 entries, 100 steps',
                         '(each creation, parent link and dependency link is one step)', '1,000 front-matter entries and 10 MiB',
                         'A task costs at least two steps, so one manifest holds about 50 tasks, fewer when tasks have dependencies.',
                         'Apply the manifest `emit` wrote and no larger one.',
                         'a plan with leftover keys is imported in several batches (step 6), each with its own `preview` and approval'):
            self.assertIn(fragment, bullets[0])
        self.assertNotIn('Batches hold 100 entries (up to 250), 1,000 steps', build)
        # Step 6 is where a split plan is described.
        self.assertIn('If the plan is split, only the first manifest from an `emit` is usable', build.split('\n6. The main thread starts `create`', 1)[1].split('\n7. Verify', 1)[0])
        # The only place that names the 250-entry ceiling is that bullet, and no skill reference restates it.
        self.assertEqual(1, build.count('250'))
        for path in sorted((BASE / 'skills/tokenmiser-tasks').rglob('*.md')) + [BASE / 'templates/coordinator.md', BASE / 'templates/create-plan.md']:
            self.assertNotIn('250 entries', path.read_text(), path.name)
            self.assertNotRegex(path.read_text(), r'\b250\b', path.name)

    def test_the_blocker_flow_names_the_documents_and_the_single_create_and_edge(self):
        for text in ((BASE / 'templates/coordinator.md').read_text(), (BASE / 'skills/tokenmiser-tasks/references/execution.md').read_text()):
            step2 = text.split('\n2. If none exists, create the ticket', 1)[1].split('\n3. ', 1)[0]
            for fragment in ('`--description-file`', '`--acceptance-file`', '`--parent`', 'one ticket'):
                self.assertIn(fragment, step2)
            step3 = text.split('\n3. Add the dependency', 1)[1].split('\n4. ', 1)[0]
            self.assertIn('Taskmaster: `dependency add`', step3)
        execution = (BASE / 'skills/tokenmiser-tasks/references/execution.md').read_text()
        self.assertIn('| In-progress work | `board active` with labels |', execution)

    def test_every_tracked_text_file_is_free_of_private_names_paths_and_plan_identifiers(self):
        texts = tracked_text_files()
        for path in ('README.md', 'scripts/install.py', 'templates/plan_tool.py', 'templates/task-clerk.md', 'tests/test_tasks_group.py',
                     'skills/tokenmiser-tasks/SKILL.md', 'docs/maintenance.md', '.gitignore'):
            self.assertIn(path, texts)
        self.assertGreater(len(texts), 300)
        self.assertEqual([], [p for p in texts if p.startswith(('compat/', 'skills/taskmaster'))])
        hits, unused = private_hits(texts)
        self.assertEqual([], hits)
        in_git = subprocess.run(['git', '-C', str(BASE), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
        if in_git.returncode == 0 and Path(in_git.stdout.strip()).resolve() == BASE.resolve():
            self.assertEqual([], unused, 'every allowance must still match a line; remove the stale ones')

    def test_the_private_scan_finds_what_it_forbids_and_honours_only_the_listed_allowances(self):
        def make(*parts):
            return ''.join(parts)
        samples = {
            'decision': make('see ', 'OD', '-', '12'), 'criterion': make('AC', '-', '3', ' is met'), 'question': make('OQ', '-', '7'),
            'finding': make('fixes ', 'A', '-F', '02'), 'trial': make('per ', 'T', '-', '09'), 'section': make('as in ', '\u00a7', '4.1'),
            'path': make('cd ', HOME_DIR, 'someone/work'),
            'mac path': make('cd ', USERS_DIR, 'someone'), 'scratch': make('in the ', SCRATCH, ' directory'), 'agent': make('the ', 'Import', '-Plan', ' agent'),
        }
        for name, line in samples.items():
            with self.subTest(sample=name):
                hits, _ = private_hits({'docs/new.md': 'fine\n' + line + '\n'})
                self.assertEqual(1, len(hits), line)
                self.assertEqual(('docs/new.md', 2), hits[0][:2])
        clean = 'Tasks A-1 and AC power, SHA-256, UTF-8, TLS 1.3, OD and F-02 stay free.\n'
        self.assertEqual(([], list(ALLOWED)), private_hits({'docs/new.md': clean}))
        # An allowance covers its own path (or directory) and, where given, only a line that holds its text.
        line = make('cd ', HOME_DIR, 'worker')
        self.assertEqual([], private_hits({'evals/harness/isolation.py': line})[0])
        self.assertEqual(1, len(private_hits({'evals/harness/isolation.py': make('cd ', HOME_DIR, 'someone')})[0]))
        self.assertEqual(1, len(private_hits({'evals/harness/other.py': line})[0]))
        self.assertEqual([], private_hits({'docs/specifications/anything.md': make('see ', '\u00a7', '2')})[0])
        self.assertEqual(1, len(private_hits({'docs/specificationsx/anything.md': make('see ', '\u00a7', '2')})[0]))
        # The scan reads every file it is given, not a list of known ones.
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder)
            (top / 'deep/er').mkdir(parents=True)
            (top / 'deep/er/new.txt').write_text(samples['finding'])
            (top / 'compat').mkdir()
            (top / 'compat/old.txt').write_text(samples['finding'])
            (top / 'blob.bin').write_bytes(b'\0' + samples['finding'].encode())
            self.assertEqual({'deep/er/new.txt': samples['finding']}, tracked_text_files(top))


class CommandCardTests(unittest.TestCase):
    """Every `taskmaster <group> <verb>` that a template or the skill names must have a command card."""

    REFERENCES = BASE / 'skills/taskmaster/references'

    def cards(self):
        known, mentioned = set(), set()
        for path in sorted(self.REFERENCES.glob('*.md')):
            text = path.read_text(encoding='utf-8')
            known |= {(g, v) for g, v in re.findall(r'^### ([a-z]+) ([a-z][a-z-]*)\b', text, re.M)}
            mentioned |= {(g, v) for g, v in re.findall(r'`taskmaster ([a-z]+) ([a-z][a-z-]*)', text)}
        return known, mentioned

    def named(self, sources=None):
        """Commands the templates and the skill name: `taskmaster group verb ...`, and the same without the leading
        `taskmaster` where a table or sentence has already said which tool it is (a backtick span that starts with a
        command group and a verb)."""
        known, _ = self.cards()
        groups = '|'.join(sorted({g for g, _ in known}))
        pattern = re.compile(r'`(?:taskmaster )?(' + groups + r') ([a-z][a-z-]*)(?=[ `])')
        if sources is None:
            sources = sorted((BASE / 'templates').glob('*.md')) + sorted((BASE / 'skills/tokenmiser-tasks').rglob('*.md'))
        found = {}
        for path in sources:
            for group, verb in pattern.findall(path.read_text(encoding='utf-8')):
                found.setdefault((group, verb), set()).add(path.name)
        return found

    def missing(self, sources=None):
        known, mentioned = self.cards()
        return {f'taskmaster {g} {v}': sorted(where) for (g, v), where in self.named(sources).items() if (g, v) not in known | mentioned}

    def test_every_named_command_has_a_card(self):
        if not self.REFERENCES.is_dir() or not any(self.REFERENCES.glob('*.md')):
            self.skipTest('skills/taskmaster is not checked out (private submodule): no command cards to compare against')
        known, mentioned = self.cards()
        self.assertGreater(len(known), 50)  # the card set itself was found and parsed
        named = self.named()
        self.assertGreater(len(named), 15)  # and so were the mentions in templates and the skill
        self.assertEqual({}, self.missing())
        # The commands the blocker flow needs are among those named, each with a heading card.
        for command in (('ticket', 'create'), ('dependency', 'add'), ('ticket', 'create-many'), ('board', 'active'), ('board', 'ready'), ('board', 'blocked')):
            self.assertIn(command, known)
        for command in (('ticket', 'create'), ('dependency', 'add')):
            self.assertIn(command, named)

    def test_a_mistyped_command_would_be_caught(self):
        if not self.REFERENCES.is_dir():
            self.skipTest('skills/taskmaster is not checked out (private submodule): no command cards to compare against')
        with tempfile.TemporaryDirectory() as folder:
            doc = Path(folder) / 'doc.md'
            doc.write_text('Run `taskmaster ticket make --project KEY` or `ticket lst`, then `board ready` and `taskmaster ticket create`.\n')
            self.assertEqual({'taskmaster ticket make': ['doc.md'], 'taskmaster ticket lst': ['doc.md']}, self.missing([doc]))

    def test_options_the_clerk_template_uses_are_on_the_cards(self):
        if not self.REFERENCES.is_dir() or not any(self.REFERENCES.glob('*.md')):
            self.skipTest('skills/taskmaster is not checked out (private submodule): no command cards to compare against')
        tickets = (self.REFERENCES / 'tickets.md').read_text(encoding='utf-8')
        create = tickets.split('### ticket create\n', 1)[1].split('\n### ', 1)[0]
        for option in ('--title TEXT', '--type TYPE', '--priority PRIORITY', '--label NAME', '--parent ID', '--depends-on ID',
                       '--description-file PATH', '--acceptance-file PATH'):
            self.assertIn(option, create)
        self.assertIn('data.steps[0].mutation.ids[0]', create)
        edge = (self.REFERENCES / 'relationships.md').read_text(encoding='utf-8').split('### dependency add\n', 1)[1].split('\n### ', 1)[0]
        self.assertIn('dependency add KEY:ID --depends-on ID', edge)
        active = (self.REFERENCES / 'work-queue.md').read_text(encoding='utf-8').split('### board active\n', 1)[1].split('\n### ', 1)[0]
        self.assertIn('in_progress', active)


if __name__ == '__main__':
    unittest.main()
