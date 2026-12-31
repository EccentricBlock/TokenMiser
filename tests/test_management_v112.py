"""Management and Task Clerk regression contracts, no live backend operations."""
import json
import re
import subprocess
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import test_cbm as cbm_tests
from test_cbm import C, S
import test_install as install_tests
from test_install import BASE, I


class TaskClerkTests(unittest.TestCase):
    setUp=install_tests.InstallerTests.setUp
    run_cli=install_tests.InstallerTests.run_cli
    snapshot=install_tests.InstallerTests.snapshot
    def test_additive_and_dependency_aware_remove(self):
        self.run_cli('add','--agents','engineer')
        before=self.snapshot();self.run_cli('add','--agents','task-clerk','--dry-run');self.assertEqual(before,self.snapshot())
        self.run_cli('add','--agents','task-clerk');out,_=self.run_cli('list')
        self.assertEqual(['investigator','diagnostics','engineer','task-clerk'],json.loads(out)['installed'])
        self.run_cli('remove','--agents','investigator',expected=2)
        self.run_cli('remove','--agents','task-clerk');self.assertEqual(before,self.snapshot())
    def test_task_tools_only_clerk_and_revoke(self):
        names=['mcp__linear__get_issue','mcp__linear__update_issue']
        self.run_cli('install','--mcp-servers','codebase-memory-mcp','--task-tools',*names)
        for name in I.selected_agent_names():
            text=(self.root/'.claude/agents'/f'{name}.md').read_text()
            tools=re.search(r'^tools: (.*)$',text,re.M)[1].split(', ')
            self.assertEqual(set(names) if name=='task-clerk' else set(),set(names)&set(tools))
            if name=='task-clerk':
                self.assertIn('Lossless task retrieval and noisy data extraction;',json.loads(re.search(r'^description: (.*)$',text,re.M)[1]));self.assertIn('effort: medium',text);self.assertIn('Bash',tools);self.assertFalse(set(tools)&{'Agent','Edit','Write'})
        self.run_cli('check');self.run_cli('install','--no-task-tools');self.run_cli('check')
    def test_bad_task_tools_no_writes(self):
        for name in ('Bash','mcp__linear__*','mcp__codebase-memory-mcp__delete_project','mcp__linear__foo__bar'):
            self.run_cli('add','--agents','task-clerk','--task-tools',name,expected=2);self.assertEqual({},self.snapshot())
    def test_task_only_no_investigator_dependency(self):
        self.run_cli('add','--agents','task-clerk','--native-only')
        self.assertEqual(['task-clerk'],json.loads((self.root/I.STATE).read_text())['roles'])
        self.assertIn('Task administration.',(self.root/I.RULE).read_text());self.assertNotIn('- Investigation.',(self.root/I.RULE).read_text())
        self.run_cli('remove','--agents','task-clerk',expected=2);self.run_cli('uninstall')
    def test_skill_reference_paths(self):
        for rel in re.findall(r'\]\(([^)]+\.md)\)',(BASE/'SKILL.md').read_text()):self.assertTrue((BASE/rel).is_file())

class CollectionsTests(unittest.TestCase):
    setUp=cbm_tests.CBMTests.setUp
    cli=cbm_tests.CBMTests.cli
    args=cbm_tests.CBMTests.args
    staged=cbm_tests.CBMTests.staged
    record=cbm_tests.CBMTests.record
    approved=cbm_tests.CBMTests.approved
    def repo_at(self,path):
        path.mkdir(parents=True);subprocess.run(['git','init','-q',str(path)],check=True);return path
    def test_discovery_bounds_and_dedup(self):
        container=self.home/'container';a=self.repo_at(container/'a');b=self.repo_at(container/'group'/'b')
        self.repo_at(container/'vendor'/'ignored');self.repo_at(a/'nested');(container/'alias').symlink_to(self.repo,target_is_directory=True)
        result=self.cli('discover',str(container),str(container/'group'))
        self.assertEqual(sorted(map(str,[a,b])),result['candidates']);self.assertFalse(self.state.exists())
        with patch.object(C,'MAX_DISCOVERY_DIRS',1):self.cli('discover',str(container),expected=1)
    def test_collection_and_atomic_registration(self):
        self.staged();container=self.home/'container';a=self.repo_at(container/'a');b=self.repo_at(container/'b')
        self.cli('collection-add','omen',str(container));self.assertEqual([str(a),str(b)],self.cli('discover','--collection','omen')['candidates'])
        old=(self.state/'manifest.json').read_bytes();self.cli('register',str(a),str(b),'--dry-run');self.assertEqual(old,(self.state/'manifest.json').read_bytes())
        self.cli('register',str(a),str(container/'missing'),expected=1);self.assertEqual(old,(self.state/'manifest.json').read_bytes())
        self.cli('register',str(a),str(b));self.assertEqual(3,len(self.cli('projects')['desired']))
        self.assertEqual([],self.cli('register',str(a))['added']);self.cli('collection-remove','omen');self.assertEqual(3,len(self.cli('projects')['desired']))
    def test_preview_collection_no_automatic_admission(self):
        container=self.home/'container';a=self.repo_at(container/'a');args=self.args()[:-2]+['--collection','omen='+str(container)]
        self.assertEqual([str(a)],self.cli('plan',*args)['plan']['discovery']['candidates']);self.cli('apply',*args,expected=1)
        self.assertFalse(self.state.exists());self.cli('apply',*args,'--root',str(a));self.assertEqual(1,len(self.cli('projects')['desired']))
    def test_target_selection_never_admits(self):
        m=self.staged();container=self.home/'container';a=self.repo_at(container/'a');b=self.repo_at(container/'b');self.cli('collection-add','omen',str(container));self.cli('register',str(a));m=C.manifest(self.state)
        self.assertEqual([str(a)],[e['identity']['path'] for e in C.selected_inventory(m,collections=['omen'])])
        with self.assertRaises(ValueError):C.selected_inventory(m,roots=[str(b)])
        self.cli('collection-remove','omen');self.assertEqual(2,len(self.cli('projects')['desired']))
    def test_unpinned_local_binary_plan(self):
        args=self.args();args=args[:4]+args[-2:]
        self.assertEqual('operator-unreported',self.cli('plan',*args)['plan']['contract']['release'])
        self.assertFalse(self.state.exists())
        self.bin.write_bytes(b'another build');self.cli('plan',*args)
        self.assertFalse(self.state.exists())
    def test_external_collection_readonly(self):
        self.staged('external');self.cli('collection-add','omen',str(self.repo),expected=1)

    def test_targeted_reconciliation_preserves_unrelated_observation(self):
        m,r=self.approved();other=self.repo_at(self.home/'other');self.cli('register',str(other));m=C.manifest(self.state)
        selected,untouched=m['inventory'];old={'entry':untouched['id'],'state':'usable-unverified','project':'other-id','checked_at':'original timestamp'}
        S.atomic(self.state/'observed.json',S.encode({'daemon_identity':'123','boot_id':C.boot_id(),'projects':[old,{'entry':selected['id'],'state':'usable-unverified','project':'old-id'}]}))
        calls=[];root=str(self.repo)
        class FakeSession:
            def __init__(self,argv,cwd,env,**kwargs):
                calls.append(cwd)
                if cwd!=root:raise AssertionError('unselected project visited')
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def tools(self):return r['schemas']
            def call(self,name,args,timeout=None):
                if name=='list_projects':return {'projects':[{'path':root,'name':'selected-id'}]}
                if name=='index_status':return {'watch':{'active':True}}
                raise AssertionError(name)
        with patch.object(C,'Session',FakeSession),patch.object(C,'readiness',return_value='123'),patch.object(C,'native',return_value=(0,'{"watch":{"active":true}}')):
            result=self.cli('reconcile','--root',root)
        self.assertEqual([root],calls);self.assertEqual([selected['id']],[e['entry'] for e in result['projects']])
        self.assertIn('checked_at',result['projects'][0]);self.assertEqual([old,*result['projects']],S.load(self.state/'observed.json')['projects'])
        with patch.object(C,'Session',side_effect=ValueError('injected failure')),patch.object(C,'readiness',return_value='123'):
            result=self.cli('reconcile','--root',root,expected=1)
        self.assertEqual('failed',result['projects'][0]['state']);self.assertEqual([old,*result['projects']],S.load(self.state/'observed.json')['projects'])
        with patch.object(C,'Session',side_effect=ValueError('injected failure')),patch.object(C,'readiness',return_value='456'):
            result=self.cli('reconcile','--root',root,expected=1)
        self.assertEqual(result['projects'],S.load(self.state/'observed.json')['projects'])

    def test_operator_version_label_is_not_publisher_verification(self):
        result=self.cli('plan',*self.args())['plan']['contract']
        self.assertEqual('v9.8.7',result['release']);self.assertNotIn('sha256',result)
