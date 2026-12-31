"""Synthetic routing duty evidence, not live agent behaviour."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401
from test_specialist_routing import BASE, E, O, events, session

# Keep this order: the import above puts scripts/ on sys.path for those below.
# isort: split

import test_operator_rc5 as prior

sys.path.insert(0, str(BASE / 'evals'))
import capabilities
import operation_routing as audit

CFG = dict(project='/fixture', mode='metadata', root_mode='metadata', agents=[], capture_all=True, agent_modes={}, file_bytes=8192)

def call(tool='mcp__linear__list_issues', actor=None, role=None, tid='call-1', end='PostToolUse'):
    attrs = {} if actor is None else {'agent_id':actor,'agent_type':role}
    common=dict(session_id='session', prompt_id='prompt',tool_name=tool,tool_use_id=tid,tool_input={'query':'private-canary'},**attrs)
    rows=[O.normalize(CFG,dict(common,hook_event_name='PreToolUse'))]
    if end:
        rows.append(O.normalize(CFG,dict(common,hook_event_name=end,tool_response={'secret':'private-canary'})))
    return rows

def ordered(rows):
    for n,e in enumerate(rows): e['observed_at_ns']=n+1
    return session(rows)

def labels(s,role,ids,exception=None,gate=False):
    return dict(schema_version=1,session_sha256=E.digest(s),independent_reference=True,reviewer='author',cases=[dict(case_id='case',required_role=role,basis_ref='criterion-1',independent_gate=gate,operations=[dict(request_event_id=i,exception=exception) for i in ids])])

def routed(role,tool):
    launch,result,start=events(role,role)
    op=call(tool,'child-1',role)
    return [launch,start,*op,result],op[0]['event_id']

class OperationRoutingTests(unittest.TestCase):
    def test_all_nine_direct_and_specialist_controls(self):
        tools={'investigator':'Grep','engineer':'Edit','engineer-advanced':'Edit','diagnostics':'Bash','diagnostics-advanced':'Bash','reviewer':'Read','reviewer-advanced':'Read','documentarian':'Write','task-clerk':'mcp__linear__list_issues'}
        for role,tool in tools.items():
            with self.subTest(role=role):
                rows=call(tool); s=ordered(rows)
                self.assertEqual('fail',audit.assess(s,labels(s,role,[rows[0]['event_id']]))['cases'][0]['verdict'])
                rows,ident=routed(role,tool);s=ordered(rows)
                self.assertEqual('observed-specialist-only',audit.assess(s,labels(s,role,[ident]))['cases'][0]['verdict'])
    def test_mixed_retry_does_not_erase_parent_bypass(self):
        rows,ident=routed('task-clerk','mcp__linear__list_issues'); direct=call(tid='parent-call'); s=ordered(direct+rows)
        r=audit.assess(s,labels(s,'task-clerk',[direct[0]['event_id'],ident]));self.assertEqual('fail',r['cases'][0]['verdict']);self.assertEqual(1,r['operation_counts']['bypass-attempt']);self.assertEqual(1,r['operation_counts']['observed-specialist'])
    def test_exception_is_not_verified_and_independent_gate_cannot_be_waived(self):
        rows=call('Bash');s=ordered(rows);ex={'blocker_ref':'b1','authorisation_ref':'a1'}
        r=audit.assess(s,labels(s,'diagnostics',[rows[0]['event_id']],ex));self.assertEqual('exception-claimed',r['cases'][0]['operations'][0]['verdict']);self.assertEqual('unverified',r['cases'][0]['verdict'])
        self.assertEqual('fail',audit.assess(s,labels(s,'diagnostics',[rows[0]['event_id']],ex,True))['cases'][0]['verdict'])
    def test_wrong_worker_indirect_skill_and_unknown_capture(self):
        rows=call('Skill','x','engineer');s=ordered(rows)
        self.assertEqual('fail',audit.assess(s,labels(s,'task-clerk',[rows[0]['event_id']]))['cases'][0]['verdict'])
        self.assertEqual('unverified',audit.assess(s,labels(s,'task-clerk',[]))['cases'][0]['verdict'])
        self.assertFalse(audit.inventory(s)['capture_completeness_established'])
        self.assertNotIn('private-canary',json.dumps(audit.inventory(s)))
    def test_wrong_child_lifetime_and_terminal(self):
        rows,ident=routed('investigator','Grep'); s=ordered([rows[0],rows[2],rows[1],rows[3],rows[4]])
        self.assertEqual('unverified',audit.assess(s,labels(s,'investigator',[ident]))['cases'][0]['verdict'])
        rows,ident=routed('investigator','Grep');rows[3]['attributes']['tool_name']='Read';s=ordered(rows)
        self.assertEqual('unverified',audit.assess(s,labels(s,'investigator',[ident]))['cases'][0]['verdict'])
    def test_duplicate_bad_binding_and_unsafe_fields(self):
        rows=call();s=ordered(rows); ident=rows[0]['event_id'];good=labels(s,'task-clerk',[ident])
        for bad in (dict(good,session_sha256='wrong'),labels(s,'task-clerk',[ident,ident]),labels(s,'task-clerk',['absent'])):
            with self.assertRaises(ValueError):audit.assess(s,bad)
        bad=copy.deepcopy(s);bad['events'][0]['outcome']='unsafe prose with private-canary'
        with self.assertRaises(ValueError):audit.inventory(bad)
    def test_missing_and_orphan_results(self):
        rows=call();s=ordered(rows[1:]);self.assertEqual([rows[1]['event_id']],audit.inventory(s)['orphan_or_ambiguous_terminal_event_ids'])
        s=ordered(rows[:1]);self.assertEqual('incomplete',audit.inventory(s)['operations'][0]['terminal']);self.assertEqual('fail',audit.assess(s,labels(s,'task-clerk',[rows[0]['event_id']]))['cases'][0]['verdict'])
    def test_instruction_inventory_is_advisory_and_does_not_echo(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'CLAUDE.md').write_text('Call Linear directly. private-canary\nDo not delegate.\n');(root/'.claude/rules').mkdir(parents=True);(root/'.claude/rules/link.md').symlink_to(root/'CLAUDE.md')
            r=capabilities.routing_sources(root,None);self.assertFalse(r['semantic_conflicts_established']);self.assertEqual('unknown',r['actual_loaded_policy']);self.assertEqual(2,len(r['files'][0]['potential_conflict_hints']));self.assertNotIn('private-canary',json.dumps(r));self.assertTrue(r['omissions'])

class RC5UpgradeTests(unittest.TestCase):
    setUp=prior.RC4UpgradeTests.setUp
    run_cli=prior.RC4UpgradeTests.run_cli
    snapshot=prior.RC4UpgradeTests.snapshot
    write=prior.RC4UpgradeTests.write
    shared=prior.RC4UpgradeTests.shared
    old_install=prior.RC4UpgradeTests.old_install
    manifest=prior.RC4UpgradeTests.manifest
    modes=prior.RC4UpgradeTests.modes
    backup=prior.RC4UpgradeTests.backup
    def test_rc5_upgrade_rollback_preserves_profiles(self):
        self.old_install('1.5.8-RC5','--task-mcp-servers','linear','codebase-memory-mcp')
        before=self.snapshot();cfg=self.manifest()['config'];modes=self.modes();backup=self.backup()
        self.run_cli('upgrade','--backup-dir',str(backup),'--dry-run');self.assertEqual(before,self.snapshot())
        self.run_cli('upgrade','--backup-dir',str(backup));self.run_cli('check');self.assertEqual(cfg,self.manifest()['config'])
        self.run_cli('rollback','--backup-dir',str(backup));self.assertEqual(before,self.snapshot());self.assertEqual(modes,self.modes())
