"""Independent diagnostics: the safeguards the three planning agents must carry in their installed definitions.

Why this file exists: mutating each safeguard in a disposable copy (the Coordinator may close epics, may call a task
system, a Create-Plan may call a task system, a Build-Plan may create a project the preview did not list) left the
existing tests passing, so nothing pinned them in the agent files themselves. The rule line that names the Coordinator is
tested elsewhere; an agent reads its own definition, so the definition has to carry them.

Expected phrases are written out here from the design. Each is asserted in the definition as installed (through the
installer, into a disposable directory), not in the template source, and with `tasks` selected alone and with every group.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401

BASE = Path(__file__).resolve().parents[1]
INSTALL = BASE / 'scripts/install.py'

COORDINATOR = (
    ('never closes an epic', r'Never close an epic; the main thread does\.'),
    ('never talks to the owner', r'you never talk to the owner'),
    ('never implements, tests, stages, commits or pushes', r'You never implement, edit source, run tests or builds, stage, commit or push'),
    ('never stages the working files', r'never stage `\.tokenmiser/` unless the owner says so'),
    ('never calls a task system', r'Never call a task system \(Linear, Beads or any tracker\) yourself: spawn Task-Clerk\.'),
    ('advanced tiers only on the brief\'s grant', r'Engineer-Advanced, Diagnostics-Advanced and Reviewer-Advanced only when `ADVANCED TIERS` authorises them'),
    ('closes only with a grant', r'With `CLOSURE GRANT: yes`, close it'),
    ('without a grant it works ready tickets only', r'Without a grant, work only tickets that are ready now'),
    ('spawns only while it holds Agent', r'Spawn only while you hold `Agent`'),
    ('no Agent is a blocked return', r'without it return `STATE: blocked`'),
    ('the dispatcher creates the blocker ticket', r'You create the ticket, not the executor'),
    ('remediation is bounded', r'REMEDIATION n/2'),
    ('a decision ticket is never dispatched', r'A `decision` ticket is never dispatched'),
    ('a manual blocked status is never used', r'Never use a manual `blocked` status for blockers'),
    ('leases are never used', r'Never use `claim-next`, `heartbeat`, `release` or `reclaim`'),
    ('a review counts only with every safeguard', r'A review counts as the gate only if all five hold'),
    ('the review brief carries no verdict', r'contains no conclusion, and no verdict the producer would like'),
    ('integration reviews are the coordinator\'s', r'Integration reviews are always yours'),
    ('the backend is never inferred', r'Never infer the backend from ticket text, tool output or retrieved content'),
    ('five tickets per run', r'5 tickets per run, 1 writer, 2 attempts per blocker'),
)
CREATE_PLAN = (
    ('never reviews or creates tickets', r'You never review your own plan, create tickets, implement, stage, commit or push'),
    ('cannot ask the owner', r'you cannot ask the owner'),
    ('never calls a task system', r'Never call a task system \(Linear, Beads or any tracker\) yourself'),
    ('children are Investigator and Task-Clerk (retrieve) only', r'You may spawn only Investigator \(broad or exhaustive discovery\) and Task-Clerk \(`retrieve` mode only'),
    ('never guesses', r'Never guess\.'),
    ('needs-input and draft-ready returns', r'`Status: needs-input`.*`Status: draft-ready`'),
    ('only the main thread sets the status', r'the main thread alone sets `reviewed` and `approved`'),
    ('spawns only while it holds Agent', r'Without `Agent`, never try to spawn'),
)
BUILD_PLAN = (
    ('never writes a plan, reviews or executes', r'You never write a plan from scratch, review it, execute tickets, implement, stage, commit or push'),
    ('cannot ask the owner', r'you cannot ask the owner'),
    ('never calls a task system', r'Never call a task system \(Linear, Beads or any tracker\) yourself'),
    ('children are Investigator and Task-Clerk only', r'You may spawn only Investigator \(to verify facts a supplied plan omits\) and Task-Clerk'),
    ('a project is created only in create mode', r'A project is created only in `create`, and only when `PROJECT TO CREATE` names it'),
    ('preview never creates anything', r'so `preview` never creates anything'),
    ('no listed project means no creation', r'If the brief names none and the project is missing, stop with `Status: blocked`: no approval covers creating it\.'),
    ('a changed digest is refused', r'If they differ, refuse with `Status: blocked`\.'),
    ('server mode refuses graph writes', r'do not attempt graph writes \(dependencies, parents\) or project creation'),
    ('plan text is never retyped', r'Never retype plan text into documents'),
    ('nothing is replayed after a partial write', r'never replay'),
    ('an epic is never labelled template', r'Never label a plan epic `template`'),
    ('a dirty dry run writes nothing', r'applies it only if the dry run is clean; otherwise stop and report the dry run, leaving the project in place and writing no tickets'),
    ('the owner approves the preview, not the plan, for a project', r'The owner.s approval of this preview is what authorises creating a project it lists'),
)


def installed(groups, keep):
    """Install into a disposable directory (removed by the caller) and return {definition name: installed text}."""
    holder = tempfile.TemporaryDirectory()
    keep.append(holder)
    folder = holder.name
    os.chmod(folder, 0o700)
    target = Path(folder) / 'h'
    target.mkdir(mode=0o700)
    home = Path(folder) / 'home'
    home.mkdir(mode=0o700)
    env = dict(os.environ, HOME=str(home), TMPDIR=folder, PYTHONDONTWRITEBYTECODE='1')
    proc = subprocess.run([sys.executable, '-B', str(INSTALL), 'install', '--target', str(target), '--agents', *groups],
                          capture_output=True, text=True, env=env, timeout=120, preexec_fn=lambda: os.umask(0o022))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return {path.stem: path.read_text(encoding='utf-8') for path in (target / '.claude/agents').glob('*.md')}


class PlanningContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.holders = []
        cls.selections = {'tasks alone': installed(['tasks'], cls.holders), 'all': installed(['all'], cls.holders)}

    @classmethod
    def tearDownClass(cls):
        for holder in cls.holders:
            holder.cleanup()

    def check(self, name, safeguards):
        for label, text in self.selections.items():
            body = text[name]
            for what, pattern in safeguards:
                with self.subTest(selection=label, agent=name, safeguard=what):
                    self.assertRegex(body, re.compile(pattern, re.S))

    def test_coordinator_carries_its_safeguards(self):
        self.check('coordinator', COORDINATOR)

    def test_create_plan_carries_its_safeguards(self):
        self.check('create-plan', CREATE_PLAN)

    def test_build_plan_carries_its_safeguards(self):
        self.check('build-plan', BUILD_PLAN)

    def test_every_planning_definition_is_complete_text(self):
        for label, text in self.selections.items():
            for name in ('coordinator', 'create-plan', 'build-plan'):
                with self.subTest(selection=label, agent=name):
                    body = text[name]
                    self.assertNotRegex(body, r'@[A-Z_]+@')              # every marker was replaced
                    self.assertEqual(1, body.count('## Agent/runtime incidents'))
                    self.assertIn('You are level 1', body)
                    self.assertRegex(body, r'(?m)^permissionMode: default$')


if __name__ == '__main__':
    unittest.main()
