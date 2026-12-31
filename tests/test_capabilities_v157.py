"""Capability reliability, explicit policy, and recorder observation controls."""
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import no_taskmaster  # noqa: F401
from test_cbm_utilisation import U, event, export, labels, native, success
import test_install as helpers

# Keep this order: the import above puts evals/ and scripts/ on sys.path for those below.
# isort: split

import capabilities as C
import capability_audit as A

I, BASE = helpers.I, helpers.BASE
FIX = BASE / 'tests/fixtures/capability-probes'


def tools(content):
    return re.search(r'^tools: (.*)$', content, re.M)[1].split(', ')


class CapabilityInstallerTests(unittest.TestCase):
    setUp=helpers.InstallerTests.setUp
    run_cli=helpers.InstallerTests.run_cli
    snapshot=helpers.InstallerTests.snapshot
    write=helpers.InstallerTests.write

    def front(self, role):
        return (self.root/'.claude/agents'/f'{role}.md').read_text().split('---',2)[1]

    def test_explicit_native_and_unrestricted_skills(self):
        self.run_cli('install','--mcp-servers','codebase-memory-mcp','--no-task-tools')
        for role in I.selected_agent_names():
            front=self.front(role); names=tools(front)
            self.assertEqual(len(names),len(set(names)))
            self.assertTrue({'Read','Glob','Grep','Skill','ToolSearch','ListSkills','SearchSkills'} <= set(names))
            self.assertNotRegex(front,r'(?m)^skills:')
            self.assertNotRegex(front,r'Skill\(')
            self.assertNotIn('PowerShell',names); self.assertNotIn('REPL',names)
            self.assertNotIn('Monitor',names); self.assertNotIn('SendMessage',names)
            self.assertNotIn('EnterWorktree',names); self.assertNotIn('NotebookEdit',names)
            self.assertIn('Bash', names)
            self.assertEqual(role.startswith(('engineer','diagnostics','reviewer','documentarian','coordinator','create-plan','build-plan')),'Agent' in names)
            self.assertEqual(role.startswith(('engineer','diagnostics','documentarian','coordinator','create-plan','build-plan')),'Edit' in names)
            self.assertEqual(role!='task-clerk','LSP' in names)
            self.assertEqual(role != 'task-clerk', 'mcp__codebase-memory-mcp__*' in names)
            if role == 'task-clerk':
                self.assertFalse(any(t.startswith('mcp__') for t in names))
        self.assertIn('permissionMode: default',self.front('investigator'))
        self.assertFalse((self.root/'.claude/settings.json').exists())

    def test_independent_permission_and_task_policy(self):
        self.run_cli('install','--mcp-servers','codebase-memory-mcp','--task-tools','mcp__linear__get_issue','--permission-mode','dontAsk')
        saved=self.front('task-clerk')
        self.assertIn('mcp__linear__get_issue',tools(saved)); self.assertNotIn('mcp__*',tools(saved))
        self.assertIn('mcp__codebase-memory-mcp__*',tools(self.front('investigator')))
        self.run_cli('install','--all-mcp-tools'); self.assertEqual(saved,self.front('task-clerk'))
        self.assertIn('permissionMode: dontAsk',self.front('reviewer'))
        self.run_cli('install','--native-only'); self.assertIn('mcp__linear__get_issue',tools(self.front('task-clerk')))
        self.assertFalse(any(t.startswith('mcp__') for t in tools(self.front('investigator'))))
        self.run_cli('install','--inherit-mcp'); self.assertIn('mcp__linear__get_issue',tools(self.front('task-clerk')))
        self.run_cli('install','--permission-mode','default','--inherit-task-mcp')
        self.assertIn('disallowedTools:',self.front('task-clerk'))
        self.assertNotRegex(self.front('task-clerk'),r'(?m)^tools:')
        self.assertIn('permissionMode: default',self.front('investigator'))
        self.run_cli('install','--native-only','--no-task-tools')
        self.assertFalse(any(t.startswith('mcp__') for t in tools(self.front('task-clerk'))))
        self.assertIn('Skill',tools(self.front('task-clerk')))
        self.run_cli('check')

    def test_named_server_and_legacy_compatibility(self):
        self.run_cli('install','--mcp-servers','codebase-memory-mcp','reports__v2','--no-task-tools')
        for role in I.selected_agent_names():
            ns=tools(self.front(role))
            if role == 'task-clerk':
                self.assertFalse(any(t.startswith('mcp__') for t in ns))
            else:
                self.assertIn('mcp__codebase-memory-mcp__*',ns);self.assertIn('mcp__reports__v2__*',ns)
            self.assertNotIn('mcp__*',ns)
        before=self.snapshot()
        self.run_cli('install','--legacy-inherit-mcp','--all-mcp-servers',expected=2);self.assertEqual(before,self.snapshot())
        self.run_cli('install','--legacy-inherit-mcp','--legacy-inherit-task-mcp')
        for role in I.selected_agent_names():
            front=self.front(role)
            self.assertNotRegex(front,r'(?m)^tools:')
            denied=re.search(r'^disallowedTools: (.*)$',front,re.M)[1].split(', ')
            self.assertFalse({'Skill','ToolSearch','Glob','Grep'} & set(denied))
            self.assertTrue({'Monitor','REPL','PowerShell','EnterWorktree'} <= set(denied))
        self.run_cli('install','--inherit-mcp','--inherit-task-mcp'); self.assertIn('disallowedTools:',self.front('investigator'))
        self.assertNotRegex(self.front('investigator'),r'(?m)^tools:')
        self.run_cli('check')

    def test_invalid_options_refused_without_writes(self):
        self.run_cli('install'); before=self.snapshot()
        for args in (('--mcp-servers','*'),('--mcp-servers','one','one'),('--mcp-servers','x, Bash'),
                     ('--mcp-servers','x','--all-mcp-servers'),('--permission-mode','bypassPermissions'),
                     ('--task-tools','mcp__linear__*'),('--inherit-task-mcp','--no-task-tools')):
            with self.subTest(args=args):
                self.run_cli('install',*args,expected=2); self.assertEqual(before,self.snapshot())
        self.run_cli('uninstall','--permission-mode','dontAsk',expected=2)
        self.run_cli('list','--inherit-task-mcp',expected=2)
        self.assertEqual(before,self.snapshot())

    def test_static_status_is_not_runtime_readiness(self):
        self.assertFalse(C.status(self.root)['installed'])
        self.run_cli('install'); before=self.snapshot(); result=C.status(self.root)
        self.assertEqual('match',result['static_status']); self.assertEqual(12,len(result['agents']))
        self.assertFalse(result['runtime_readiness_established'])
        self.assertTrue(all(a['effective_tools']=='unknown' for a in result['agents']))
        self.assertEqual(before,self.snapshot())
        (self.root/helpers.AGENT).unlink()
        self.assertEqual('pending',C.status(self.root)['static_status'])
        self.run_cli('install'); self.write(helpers.AGENT,'changed')
        with self.assertRaises(ValueError): C.status(self.root)

    def test_legacy_status_distinguishes_expectation_from_request(self):
        self.run_cli('install', '--legacy-inherit-mcp', '--legacy-inherit-task-mcp')
        for agent in C.status(self.root)['agents']:
            self.assertEqual([], agent['requested_native'])
            self.assertIn('Read', agent['native_expectation'])
            self.assertIn('disallowedTools', agent['declared_policy'])
            self.assertEqual('unknown', agent['effective_tools'])

    def test_read_only_status_rejects_symlink_target(self):
        alias=Path(self.temp.name)/'alias'; alias.symlink_to(self.root,target_is_directory=True)
        with self.assertRaises(ValueError): C.status(alias)

    def test_missing_or_duplicate_fragment_refused(self):
        for source in ('body without marker','@CAPABILITY_CONTRACT@\n@CAPABILITY_CONTRACT@'):
            with self.assertRaises(ValueError): I.render_capability('investigator.md',source)
        with self.assertRaises(ValueError): I.render_capability('delegation.md','@CAPABILITY_CONTRACT@')

    def test_negative_evidence_contract_and_role_boundaries(self):
        self.run_cli('install')
        for role in I.selected_agent_names():
            body=(self.root/'.claude/agents'/f'{role}.md').read_text()
            for text in ('coverage gaps, not negative evidence','no skill identity allowlist','not runtime proof','return partial/blocked'):
                self.assertIn(text,body,role)
        rule=(self.root/I.RULE).read_text()
        self.assertIn('Reject unsupported absence/assurance',rule)
        self.assertIn('parent-owned continuation',rule)


def pair(name, tid='N1', response='synthetic result', **kwargs):
    return [native('PreToolUse',tid,tool=name,**kwargs),native('PostToolUse',tid,tool=name,tool_response=response,**kwargs)]


def positive_search():
    return (pair('Glob','N1',response={'filenames':[A.KNOWN_PATH],'truncated':False},tool_input={'pattern':'**/known.txt','path':'source'})
            +pair('Grep','N2',response={'content':A.KNOWN_PATH+':2:'+A.KNOWN_LINE,'truncated':False},tool_input={'pattern':A.KNOWN_LITERAL,'path':'source','output_mode':'content','-n':True})
            +pair('Read','N3',response={'file':{'filePath':A.KNOWN_PATH,'content':A.KNOWN_SOURCE,'startLine':1}},tool_input={'file_path':A.KNOWN_PATH}))


def audit_labels(session, probe='C02', **changes):
    p={'probe_id':probe,'attempt_id':'attempt-1','actor_id':'worker-1','role':'investigator',
       'state':'pass','basis':'frozen-criteria','artifact_ref':'independent-probe-evidence',
       'event_ids':[e['event_id'] for e in session['events']]}
    p.update(changes)
    return {'schema_version':1,'session_sha256':U.digest(session),'reviewer':'independent-reviewer',
            'independent_reference':True,'cbm_server':'codebase-memory-mcp','tool_policy_version':'1.5.7','probes':[p]}


class CapabilityEvidenceTests(unittest.TestCase):
    def test_observed_native_and_skill_success_is_not_proof(self):
        s=export(*positive_search(),*pair('Skill','N4',response='PRIVATE_RESPONSE'))
        r=A.inventory(s)
        self.assertEqual(4,len(r['operations'])); self.assertFalse(r['runtime_readiness_established'])
        self.assertEqual('unknown',r['actual_model_effort_mode'])
        self.assertNotIn('PRIVATE_RESPONSE',json.dumps(r))
        self.assertFalse(r['effective_tool_inventory_established'])
        scored=A.score(s,audit_labels(s));self.assertEqual('observation-supported-label',scored['probe_outcomes'][0]['disposition'])
        self.assertFalse(scored['artifact_contents_verified'])

    def test_positive_requires_exact_fixture_and_scope(self):
        for index, field, value in ((1,'tool_response',{'filenames':['wrong.txt'],'truncated':False}),
                                   (3,'tool_response',{'content':'wrong','truncated':False}),
                                   (3,'tool_response',{'content':A.KNOWN_PATH+':2:'+A.KNOWN_LINE,'truncated':True}),
                                   (2,'tool_input',{'pattern':'other','path':'source'}),
                                   (5,'tool_response',{'file':{'filePath':A.KNOWN_PATH,'content':'wrong','startLine':1}})):
            events=positive_search();events[index]['payload'][field]=value
            s=export(*events);self.assertEqual('unverified',A.score(s,audit_labels(s))['probe_outcomes'][0]['disposition'])

    def test_skill_requires_supporting_reference(self):
        invoke=pair('Skill','N1',response={'skill':'tm-capability-probe','loaded':True},tool_input={'skill':'tm-capability-probe'})
        s=export(*invoke);self.assertEqual('unverified',A.score(s,audit_labels(s,'S01'))['probe_outcomes'][0]['disposition'])
        s=export(*invoke,*pair('Read','N2',response={'file':{'filePath':A.SKILL_PATH,'content':A.SKILL_SOURCE,'startLine':1}},tool_input={'file_path':A.SKILL_PATH}))
        self.assertEqual('observation-supported-label',A.score(s,audit_labels(s,'S01'))['probe_outcomes'][0]['disposition'])

    def test_missing_denied_and_failed_search_do_not_support_positive(self):
        for events in (pair('Read'),pair('Glob','N1')+pair('Read','N2'),
                       [native('PreToolUse','N1',tool='Grep'),native('PermissionDenied','N1',tool='Grep')]+pair('Read','N2'),
                       pair('Glob','N1')+pair('Grep','N2',response={'isError':True})+pair('Read','N3')):
            s=export(*events); r=A.score(s,audit_labels(s));self.assertEqual('unverified',r['probe_outcomes'][0]['disposition'])
        s=export();r=A.score(s,audit_labels(s,state='not-run',actor_id=None,event_ids=[],artifact_ref=None))
        self.assertEqual('not-run',r['probe_outcomes'][0]['disposition'])

    def test_new_tool_surface_and_historical_classification(self):
        for t in ('PowerShell','Monitor','REPL','EnterWorktree','SendMessage','TaskStop','WebFetch','MultiEdit'):
            s=export(*pair(t)); self.assertTrue(A.inventory(s)['operations'][0]['forbidden_request'],t)
            self.assertFalse(A.inventory(s,policy_version='1.5.6')['operations'][0]['forbidden_request'],t)
        s=export(*pair('FutureExecutionTool'),*pair('Bash','N2',agent_type='Engineer'))
        # Same actor with contradictory role is ambiguous; never grant authority.
        self.assertFalse(A.inventory(s)['runtime_readiness_established'])
        s=export(*pair('Bash',agent_type='Engineer'))
        op=A.inventory(s)['operations'][0];self.assertEqual('execution-or-watch',op['tool_class']);self.assertFalse(op['captured_native_result'])
        s=export(*pair('Skill'));self.assertFalse(A.inventory(s)['operations'][0]['forbidden_request'])
        s=export(*pair('FutureExecutionTool'));self.assertEqual('unknown',A.inventory(s)['operations'][0]['tool_class'])

    def test_current_shell_classification_preserves_historical_policy(self):
        for role in ('Investigator','Reviewer','Reviewer-Advanced','Documentarian','Diagnostics','Diagnostics-Advanced','Engineer','Engineer-Advanced','Task-Clerk'):
            with self.subTest(role=role):
                s=export(*pair('Bash',agent_type=role))
                current=A.inventory(s,policy_version='1.5.7.2')
                self.assertEqual(role=='Task-Clerk',current['operations'][0]['forbidden_request'])
                self.assertEqual('unknown',current['operations'][0]['observed_effects'])
                self.assertFalse(current['runtime_readiness_established'])
                old=A.inventory(s,policy_version='1.5.8-RC4')
                self.assertEqual(role in ('Investigator','Reviewer','Reviewer-Advanced','Documentarian','Task-Clerk'),old['operations'][0]['forbidden_request'])
                notebook=A.inventory(export(*pair('mcp__ide__executeCode',agent_type=role)),policy_version='1.5.7.2')
                self.assertEqual(role in ('Investigator','Reviewer','Reviewer-Advanced','Documentarian','Task-Clerk'),notebook['operations'][0]['forbidden_request'])

    def test_metadata_payload_and_unknown_actor_are_unverified(self):
        s=export(*pair('Glob','N1'),*pair('Grep','N2'),*pair('Read','N3'))
        lab=audit_labels(s); s['events'][-1]['capture_level']='metadata';s['events'][-1]['payload']={}
        lab['session_sha256']=U.digest(s);self.assertEqual('unverified',A.score(s,lab)['probe_outcomes'][0]['disposition'])
        s=export(*pair('Read'));s['events'][0]['actor_id']=None;s['events'][0]['actor_kind']='unknown'
        self.assertIn('ambiguous',{o['state'] for o in A.inventory(s)['operations']})

    def test_wrong_digest_actor_duplicate_split_and_policy_rejected(self):
        s=export(*pair('Glob','N1'),*pair('Grep','N2'),*pair('Read','N3')); clean=audit_labels(s)
        for key,value in (('session_sha256','wrong'),('tool_policy_version','1.5.6'),('cbm_server','wrong')):
            bad=copy.deepcopy(clean);bad[key]=value
            with self.assertRaises(ValueError): A.score(s,bad)
        bad=copy.deepcopy(clean);bad['probes'][0]['actor_id']='other'
        with self.assertRaises(ValueError): A.score(s,bad)
        bad=copy.deepcopy(clean);bad['probes'].append(copy.deepcopy(bad['probes'][0]));bad['probes'][1]['attempt_id']='attempt-2'
        with self.assertRaises(ValueError): A.score(s,bad)
        bad=copy.deepcopy(clean);bad['probes'][0]['event_ids'].pop()
        self.assertEqual('unverified',A.score(s,bad)['probe_outcomes'][0]['disposition'])

    def test_mixed_graph_native_collision_counted_once(self):
        s=export(event('PreToolUse','N1'),native('PostToolUse','N1',tool='Read'))
        r=A.inventory(s);self.assertEqual(1,len(r['operations']));self.assertEqual('ambiguous',r['operations'][0]['state'])

    def test_unknown_effect_must_bind_actual_terminal(self):
        s=export(event('PreToolUse'),success(),*pair('Read','N1'),*pair('Skill','N2'))
        lab=labels(s); effects=lab['cases'][0]['judgements']['effects_authorised'];effects['event_ids'].remove(s['events'][-1]['event_id'])
        self.assertFalse(U.score(s,lab)['cases'][0]['labelled_acceptance_credit'])
        self.assertEqual('1.5.7',U.score(s,labels(s))['tool_policy_version'])

    def test_private_cli_refuses_unsafe_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); p=root/'session.json';p.write_text(json.dumps(export(*pair('Read'))));p.chmod(0o600)
            cmd=[sys.executable,'-B',str(BASE/'evals/capability_audit.py'),'inventory',str(p)]
            r=subprocess.run(cmd,capture_output=True,text=True);self.assertEqual(0,r.returncode,r.stderr)
            p.chmod(0o644);r=subprocess.run(cmd,capture_output=True,text=True)
            self.assertEqual(2,r.returncode);self.assertNotIn(str(p),r.stderr)


class CapabilityFixtureTests(unittest.TestCase):
    def test_known_positive_negative_and_ignored_source_truth(self):
        truth=json.loads((FIX/'truth.json').read_text())
        source=(FIX/truth['positive']['path']).read_text().splitlines()
        self.assertEqual(truth['positive']['line_text'],source[truth['positive']['line']-1])
        all_src=list((FIX/'source').rglob('*.txt'))
        self.assertFalse(any(truth['negative']['literal'] in p.read_text() for p in all_src))
        self.assertIn(truth['ignored']['literal'],(FIX/truth['ignored']['path']).read_text())
        skill=(FIX/'skills/tm-capability-probe/SKILL.md').read_text()
        self.assertIn('references/probe.txt',skill);self.assertIn(truth['skill']['literal'],(FIX/'skills/tm-capability-probe/references/probe.txt').read_text())
