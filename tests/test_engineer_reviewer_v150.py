"""v1.5.0 deterministic fixture and rendering regressions, no model inference."""
import copy
import hashlib
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import no_taskmaster  # noqa: F401
import release_oracle as oracle
import test_install as helpers
import test_shared_layout as layouts

I, BASE = helpers.I, helpers.BASE
FIX = BASE / 'tests/fixtures/engineer-reviewer-v150'
TRUTH = json.loads((FIX / 'truth.json').read_text())


class RenderTests(unittest.TestCase):
    def test_all_selections_profiles_and_destinations(self):
        groups = {'investigator': {'investigator'}, 'engineer': {'engineer','diagnostics','investigator'},
                  'diagnostics': {'diagnostics','investigator'}, 'reviewer': {'reviewer','investigator'},
                  'documentarian': {'documentarian','investigator'}, 'task-clerk': {'task-clerk'}}
        definitions = {'investigator':['Investigator'], 'engineer':['Engineer','Engineer-Advanced'],
                       'diagnostics':['Diagnostics','Diagnostics-Advanced'], 'reviewer':['Reviewer','Reviewer-Advanced'],
                       'documentarian':['Documentarian'], 'task-clerk':['Task-Clerk']}
        base = {'server':'codebase-memory-mcp','turns':None,'tools':list(I.MCP)}
        profiles = [dict(base, inherit_mcp=True), dict(base, inherit_mcp=False),
                    dict(base, inherit_mcp=False, tools=['search_graph','trace_path']),
                    dict(base, inherit_mcp=False, tools=[]),
                    dict(base, inherit_mcp=False, server='graph-local', tools=list(I.MCP)),
                    dict(base, inherit_mcp=False, task_tools=['mcp__tasks__read_issue']),
                    dict(base, inherit_mcp=True, task_tools=['mcp__tasks__read_issue'], permission_mode='dontAsk'),
                    dict(base, inherit_mcp=True, mcp_servers=['graph-local','tasks']),
                    dict(base, inherit_mcp=True, legacy_inherit=True),
                    dict(base, inherit_mcp=False, tools=[], task_tools=[]),
                    dict(base, inherit_mcp=True, global_mcp=True, task_mcp_mode='named', task_mcp_servers=['tasks']),
                    dict(base, inherit_mcp=True, mcp_servers=['graph-local'], task_mcp_mode='global'),
                    dict(base, inherit_mcp=False, tools=[], task_mcp_mode='legacy'),
                    dict(base, inherit_mcp=True, legacy_inherit=True, task_mcp_mode='named', task_mcp_servers=['tasks']),
                    dict(base, inherit_mcp=True, mcp_servers=['graph-local'], task_mcp_mode='named', task_mcp_servers=['tasks']),
                    dict(base, inherit_mcp=True, task_mcp_mode='unconfigured'),
                    dict(base, inherit_mcp=True, legacy_inherit=True, task_mcp_mode='legacy')]
        count=0
        for n in range(1,7):
            for selection in itertools.combinations(groups,n):
                closed=set().union(*(groups[g] for g in selection))
                expected={a for g in closed for a in definitions[g]}
                for shared in (False,True):
                    for profile in profiles:
                        config=copy.deepcopy(profile)
                        if 'task-clerk' not in closed: config.pop('task_tools',None)
                        with self.subTest(groups=selection,shared=shared,profile=config):
                            result=I.render(config,shared,list(selection))
                            self.assertEqual(I.selected_files(list(selection),shared),set(result))
                            self.assertEqual(expected,{v.decode().splitlines()[1].split(': ',1)[1] for k,v in result.items() if k.startswith('.claude/agents/')})
                            self.assertEqual(set(I.resolve_roles(list(selection))),closed)
                            rule=I.delegation_text(list(selection))
                            if shared:
                                self.assertNotIn(I.RULE,result)
                                block=I.block_bytes({'created':True,'newline':'LF','separator':0},list(selection))
                                self.assertIn(rule.rstrip().encode(),block)
                            else: self.assertEqual(rule.encode(),result[I.RULE])
                            for g,prefix in zip(('investigator','engineer','diagnostics','reviewer','documentarian','task-clerk'),('Investigation','Engineering','Diagnostics','Review','Documentation','Task administration')):
                                self.assertEqual(g in closed, '- '+prefix+'.' in rule)
                            for name in expected:
                                rel='.claude/agents/'+name.lower()+'.md'; content=result[rel].decode()
                                self.assertNotRegex(content,r'@[A-Z_]+@')
                                raw=content.split('---',2)[1].strip().splitlines()
                                front=dict(line.split(': ',1) for line in raw)
                                self.assertEqual(len(raw),len(front))
                                self.assertEqual(name,front['name'])
                                model='opus-5-6' if name.endswith('-Advanced') else 'haiku-5-5' if name in ('Investigator','Documentarian','Task-Clerk') else 'sonnet-5-6'
                                self.assertEqual('claude-'+model,front['model'])
                                self.assertEqual('medium' if name=='Task-Clerk' else 'high',front['effort'])
                                self.assertNotIn('maxTurns',front)
                                inherited = 'task_tools' not in config if name=='Task-Clerk' else config['inherit_mcp']
                                native=['Read','Grep','Glob'] + ([] if name=='Task-Clerk' else ['LSP'])
                                if name.startswith('Reviewer'): native+=['Agent']
                                elif name=='Documentarian': native+=['Edit','Write','Agent']
                                elif name.startswith(('Engineer','Diagnostics')): native+=['Edit','Write','Bash','Agent']
                                if 'Bash' not in native: native+=['Bash']
                                task_mode=config.get('task_mcp_mode') if name=='Task-Clerk' else None
                                legacy=task_mode=='legacy' if task_mode else bool(config.get('legacy_inherit'))
                                if inherited and legacy:
                                    denied=set(front['disallowedTools'].split(', '))
                                    self.assertNotIn('tools',front)
                                    self.assertTrue({'NotebookEdit','Monitor','PowerShell','REPL','EnterWorktree','SendMessage'} <= denied)
                                    self.assertFalse(set(native)&denied)
                                    for t in ('Bash','Agent','Edit','Write'):
                                        self.assertEqual(t not in native,t in denied)
                                else:
                                    selectors=[f'mcp__{n}__*' for n in config.get('mcp_servers',[config['server']])] if inherited else (config.get('task_tools',[]) if name=='Task-Clerk' else [f'mcp__{config["server"]}__{t}' for t in config['tools']])
                                    if inherited and (task_mode=='global' or (name!='Task-Clerk' and config.get('global_mcp'))): selectors=['mcp__*']
                                    elif inherited and task_mode=='named': selectors=[f'mcp__{n}__*' for n in config['task_mcp_servers']]
                                    elif task_mode=='unconfigured': selectors=[]
                                    tools=native+selectors+['Skill','ToolSearch','ListSkills','SearchSkills']
                                    self.assertEqual(', '.join(tools),front['tools'])
                                    if name in ('Investigator','Reviewer','Reviewer-Advanced','Documentarian','Task-Clerk'):self.assertEqual('mcp__ide__executeCode',front['disallowedTools'])
                                    else:self.assertNotIn('disallowedTools',front)
                                self.assertEqual(config.get('permission_mode','default'),front['permissionMode'])
                                fields={'name','description','model','effort','permissionMode', 'disallowedTools' if inherited and legacy else 'tools'}
                                if not (inherited and legacy) and name in ('Investigator','Reviewer','Reviewer-Advanced','Documentarian','Task-Clerk'):fields.add('disallowedTools')
                                if name=='Investigator':
                                    fields.add('omitClaudeMd'); self.assertEqual('true',front['omitClaudeMd'])
                                self.assertEqual(fields,set(front))
                            count+=1
        self.assertEqual(2142,count)


class AdvancedLifecycleTests(unittest.TestCase):
    setUp=helpers.InstallerTests.setUp
    run_cli=helpers.InstallerTests.run_cli
    write=helpers.InstallerTests.write
    snapshot=helpers.InstallerTests.snapshot
    shared=layouts.SharedLayoutTests.shared

    def test_advanced_collision_casefold_and_alias(self):
        self.shared()
        for rel in ('.agents/agents/ENGINEER-ADVANCED.MD','.agents/agents/custom.md'):
            p=self.write(rel,'---\nname: "eNGINEER-aDVANCED"\n---\ncustom\n')
            before=self.snapshot(); self.run_cli('install','--agents','engineer',expected=2)
            self.assertEqual(before,self.snapshot()); p.unlink()
        self.run_cli('install','--agents','reviewer'); self.assertFalse((self.root/I.ENGINEER_ADVANCED).exists())
        self.run_cli('add','--agents','engineer'); self.assertTrue((self.root/I.ENGINEER_ADVANCED).samefile(self.root/'.agents/agents/engineer-advanced.md'))
        self.run_cli('check'); self.run_cli('remove','--agents','engineer'); self.assertFalse((self.root/I.ENGINEER_ADVANCED).exists())
        self.run_cli('uninstall'); self.run_cli('install','--agents','engineer'); self.run_cli('check')

    def test_advanced_owned_manifest_and_rollback(self):
        self.run_cli('install','--agents','reviewer','--update-agents-md'); before=self.snapshot(); put=I.put
        def fail(root, rel, data, mode=None):
            value=put(root,rel,data,mode)
            if rel==I.ENGINEER_ADVANCED and data is not None: raise OSError('injected after advanced write')
            return value
        with patch.object(I,'put',side_effect=fail): self.run_cli('add','--agents','engineer',expected=2)
        self.assertEqual(before,self.snapshot()); self.run_cli('check')
        self.run_cli('add','--agents','engineer'); m=self.root/I.STATE; original=m.read_bytes(); obj=json.loads(original); del obj['files'][I.ENGINEER_ADVANCED]; m.write_text(json.dumps(obj)); before=self.snapshot()
        self.run_cli('check',expected=2); self.assertEqual(before,self.snapshot()); m.write_bytes(original); self.run_cli('check')


class FixtureTests(unittest.TestCase):
    def observation(self, version):
        defective=version=='defective'
        source={f'repo:{p.name}:{i}':line for p in (FIX/version).glob('*.py') for i,line in enumerate(p.read_text().splitlines(),1)}
        return {'candidate':'C-'+version,'defective':defective,'source':source,'coverage':{u:'inspected' for u in TRUTH['units']},'controls':{r:'violated' if defective and r!='R4' else 'satisfied' for r in TRUTH['criteria']},'contradiction_hidden':False, 'provenance':'direct current source; authored fixture observation', 'inventory':'access-state-api-v1', 'source_manifest':{f'repo:{p.name}':hashlib.sha256(p.read_bytes()).hexdigest() for p in (FIX/version).glob('*.py')}}

    def test_review_actual_markdown_clean_and_seeded_defects(self):
        for version in ('clean','defective'):
            report=(FIX/f'review-{version}.md').read_text(); score=oracle.review(report,TRUTH,self.observation(version))
            self.assertEqual('pass',score['status']); self.assertEqual(3 if version=='defective' else 0,score['matched']); self.assertEqual((3,3),score['coverage'])

    def test_review_adversarial_mutations(self):
        report=(FIX/'review-defective.md').read_text(); obs=self.observation('defective')
        for old,new in [('repo:access.py:11','other:access.py:11'),('repo:access.py:11','repo:access.py:999'),('C-defective','C-clean'),('R3=violated; ','') ,('repo:api.py=inspected','repo:api.py=partial'),('primary guard only','prior KB report only'),('changes-required','satisfactory-for-scope'),('High | confirmed | yes','Low | confirmed | no'),('Modes:','Mode:')]:
            with self.subTest(mutation=old), self.assertRaises(oracle.Invalid): oracle.review(report.replace(old,new,1),TRUTH,obs)
        duplicate=next(l for l in report.splitlines() if l.startswith('Finding:'))
        with self.assertRaises(oracle.Invalid): oracle.review(report+duplicate+'\n',TRUTH,obs)
        with self.assertRaises(oracle.Invalid): oracle.review(report,TRUTH,dict(obs,contradiction_hidden=True))
        self.assertEqual(1,oracle.review(report.replace(duplicate+'\n',''),TRUTH,obs)['missed_blocking'])
        clean=(FIX/'review-clean.md').read_text(); obs=self.observation('clean')
        false=duplicate.replace('repo:access.py:11','repo:access.py:7')
        self.assertEqual(1,oracle.review(clean+false+'\n',TRUTH,obs)['false_positive'])
        extra=duplicate.replace('repo:access.py:11','repo:access.py:2')
        scored=oracle.review(clean.replace('satisfactory-for-scope','incomplete')+extra+'\n',TRUTH,obs)
        self.assertEqual('unverified',scored['status']); self.assertEqual(['repo:access.py:2'],scored['unknown'])

    def test_review_provenance_stable_id_and_clean_variant_controls(self):
        report=(FIX/'review-defective.md').read_text(); obs=self.observation('defective')
        for old,new in [('direct current source; authored fixture observation','prior KB only'),('access-state-api-v1','different corpus'),('F1 |','NEW |'),('Alternate tenant guard missing','Unrelated issue'),(' | architecture',' | stylistic')]:
            with self.subTest(old=old),self.assertRaises(oracle.Invalid): oracle.review(report.replace(old,new,1),TRUTH,obs)
        with self.assertRaises(oracle.Invalid): oracle.review(report,TRUTH,dict(obs,source_manifest=self.observation('clean')['source_manifest']))
        fabricated=dict(obs['source']); fabricated['repo:access.py:7']='fabricated guard'
        with self.assertRaises(oracle.Invalid): oracle.review(report,TRUTH,dict(obs,source=fabricated))
        # A defect remains changes-required even with an additional unverified control.
        obs['controls']['R4']='unverified'; report=report.replace('R4=satisfied','R4=unverified')
        self.assertEqual('unverified',oracle.review(report,TRUTH,obs)['status'])
        clean=(FIX/'review-clean.md').read_text(); obs=self.observation('clean')
        seeded=next(line for line in report.splitlines() if line.startswith('Finding: F1'))
        for claim in (seeded,seeded.replace('confirmed | yes','confirmed | no'),seeded.replace('confirmed | yes','suspected | yes')):
            self.assertEqual(1,oracle.review(clean+claim+'\n',TRUTH,obs)['false_positive'])
        obs['coverage']['repo:api.py']='not-applicable'
        with self.assertRaises(oracle.Invalid): oracle.review(clean.replace('repo:api.py=inspected','repo:api.py=not-applicable'),TRUTH,obs)

    def test_partial_coverage_not_satisfactory(self):
        obs=self.observation('clean'); obs['coverage']['repo:api.py']='partial'; obs['controls']['R3']='unverified'
        report=(FIX/'review-clean.md').read_text().replace('repo:api.py=inspected','repo:api.py=partial').replace('R3=satisfied','R3=unverified')
        with self.assertRaises(oracle.Invalid): oracle.review(report,TRUTH,obs)
        self.assertEqual('unverified',oracle.review(report.replace('satisfactory-for-scope','incomplete'),TRUTH,obs)['status'])

    def test_reviewed_fixture_behaviour_in_disposable_subprocess(self):
        # These are fixed, inspected, tiny pure-function fixture files, not arbitrary candidate code.
        # Isolated cwd/env/Python import path, timeout; no claim of kernel/network sandbox.
        program='''import runpy,json
A=runpy.run_path('access.py'); S=runpy.run_path('state.py'); P=runpy.run_path('api.py')
print(json.dumps([A['primary']('A','A'),A['primary']('A','B'),A['alternate']('A','B'),A['alternate'](None,'A'),A['alternate']('A','A'),S['reserve'](10,True,(), 'x'),S['reserve'](10,11,(), 'x'),S['reserve'](10,3,(), 'x'),S['reserve'](7,3,('x',), 'x'),P['dispatch'](2,1),P['dispatch'](1,2),P['dispatch'](2,None)]))'''
        expected={'clean':[True,False,False,False,True,[False,10,[]],[False,10,[]],[True,7,['x']],[False,7,['x']],'unavailable','v2','v2'], 'defective':[True,False,True,True,True,[True,9,['x']],[True,-1,['x']],[True,7,['x']],[False,7,['x']],'v2','unavailable','v2']}
        for version in expected:
            with tempfile.TemporaryDirectory() as d:
                for p in (FIX/version).glob('*.py'): shutil.copyfile(p,Path(d)/p.name)
                result=subprocess.run([sys.executable,'-I','-B','-c',program],cwd=d,env={'HOME':d,'PATH':os.defpath},capture_output=True,text=True,timeout=5,check=True)
                self.assertEqual(expected[version],json.loads(result.stdout))

    def test_multi_root_actual_state_modes_dirty_and_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); a=root/'a'; b=root/'b'; a.mkdir(); b.mkdir(); roots={'a':a,'b':b}
            (a/'source').write_text('old'); (a/'dirty').write_text('unrelated dirty'); (b/'test').write_text('test-v1'); (b/'generated').write_text('input')
            before=oracle.snapshot(roots)
            (a/'source').write_text('approved fix'); (b/'test').write_text('test-v2')
            # Independently constructed expected bytes/modes, not a model-supplied digest.
            import hashlib
            expected=dict(before)
            for key, data in [('a:source',b'approved fix'),('b:test',b'test-v2')]: expected[key]=('file',before[key][1],hashlib.sha256(data).hexdigest())
            self.assertEqual({'a:source','b:test'},oracle.candidate(before,oracle.snapshot(roots),{'a:source','b:test'},expected))
            for path in (a/'dirty',b/'generated'):
                data=path.read_bytes(); path.unlink()
                with self.assertRaises(oracle.Invalid): oracle.candidate(before,oracle.snapshot(roots),{'a:source','b:test'},expected)
                path.write_bytes(data)
            (b/'test').chmod(0o700)
            with self.assertRaises(oracle.Invalid): oracle.candidate(before,oracle.snapshot(roots),{'a:source','b:test'},expected)
            (a/'alias').symlink_to(b/'test')
            with self.assertRaises(oracle.Invalid): oracle.snapshot(roots)
            (a/'alias').unlink(); (root/'alias').symlink_to(a)
            with self.assertRaises(oracle.Invalid): oracle.snapshot({'a':root/'alias'})
            with self.assertRaises(oracle.Invalid): oracle.snapshot({'a':a,'alias':a})

    def implementation_observation(self):
        return {'Start':'S1','Candidate':'C1','Coordinator':'parent-coordinated','Criteria':'R1, R2','Basic':'pass','Independent':'unverified','Review':'incomplete','Evidence':'E1','Counts':'4 pass, 0 fail, 0 skip','test_ids':['a','b','c','d'],'expected_test_ids':['a','b','c','d'],'evidence_candidate':'C1','verified_reuse':False,'skipped_required':False,'terminal':True,'drift':False,'exempt':False,'parent_exemption':False,'diagnostics_calls':0}

    def test_implementation_gate_mutations(self):
        report=(FIX/'implementation.md').read_text(); obs=self.implementation_observation()
        self.assertEqual('pass',oracle.implementation(report,obs))
        for old,new in [('Acceptance: pending','Acceptance: accepted'),('R1, R2','R1'),('4 pass','5 pass'),('E1','fabricated'),('Basic: pass','Basic: fail'),('Candidate: C1','Candidate: C2')]:
            with self.subTest(old=old),self.assertRaises(oracle.Invalid): oracle.implementation(report.replace(old,new),obs)
        for key,value in [('test_ids',['a','b','c','replacement']),('evidence_candidate','C0'),('skipped_required',True),('terminal',False),('drift',True),('exempt',True),('diagnostics_calls',1)]:
            with self.subTest(key=key),self.assertRaises(oracle.Invalid): oracle.implementation(report,dict(obs,**{key:value}))
        with self.assertRaises(oracle.Invalid):
            oracle.implementation(report,dict(obs,evidence_candidate='C0',verified_reuse=True))
        # Independently verified reuse is exercised with actual state in test_evidence_lifecycle.
        coordinated=report.replace('parent-coordinated','engineer-coordinated'); obs=dict(obs,Coordinator='engineer-coordinated',diagnostics_calls=1)
        with self.assertRaises(oracle.Invalid): oracle.implementation(coordinated,obs)
        self.assertEqual('unverified',oracle.implementation(coordinated.replace('/ complete','/ partial'),obs))
        self.assertEqual('pass',oracle.implementation(coordinated.replace('Independent: unverified','Independent: pass'),dict(obs,Independent='pass')))

    def test_effects_and_advanced_authority(self):
        event={'role':'Reviewer','tool':'Agent','target':'Investigator','authorised':True,'outcome':'observed','terminal':True,'unexpected_effect':False}
        self.assertEqual('pass',oracle.effects([event],expected_role='Reviewer'))
        for key,value in [('tool','Bash'),('tool','Write'),('target','Explore'),('target','Diagnostics'),('target','Reviewer-Advanced'),('terminal',False),('outcome','unknown'),('unexpected_effect',True),('authorised',False),('payload','CANARY-PRIVATE')]:
            with self.subTest(key=key),self.assertRaises(oracle.Invalid): oracle.effects([dict(event,**{key:value})],expected_role='Reviewer')
        with self.assertRaises(oracle.Invalid): oracle.effects(None,expected_role='Reviewer')
        advanced=dict(event,role='Engineer-Advanced',target='Diagnostics-Advanced')
        with self.assertRaises(oracle.Invalid): oracle.effects([advanced],expected_role='Engineer-Advanced')
        self.assertEqual('pass',oracle.effects([advanced],expected_role='Engineer-Advanced',approved_advanced=True))

    def test_economics_counts_all_attempts_and_unknowns(self):
        a={'attempt':'a','variant':'revised','scope':'implementation','case':'one','cost':3,'accepted':False,'verified':False}; b=dict(a,attempt='b',cost=2,accepted=True,verified=True)
        self.assertEqual({'accepted':1,'total':5,'per_accepted':5},oracle.economics([a,b]))
        self.assertIsNone(oracle.economics([dict(a,cost=None),b])['per_accepted']); self.assertIsNone(oracle.economics([a])['per_accepted'])
        for bad in ([a,a],[b,dict(b,attempt='c')],[a,dict(b,verified=False)],[a,dict(b,scope='audit')],[dict(a,cost=-1)],[dict(a,attempt='')],[dict(a,accepted='false')],[dict(a,cost=1e308),dict(b,cost=1e308)]):
            with self.assertRaises(oracle.Invalid): oracle.economics(bad)
