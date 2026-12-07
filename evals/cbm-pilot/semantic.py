"""Fixture-specific static oracle and exact adjudication projection.

Only for the frozen synthetic pilot. No execution, native CBM, universal parser,
or new worker handback schema. The test author and implementation author are
not independent. An adjudicator must still verify live evidence and access.
"""
import ast
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def expression(node):
    return ast.unparse(node)


def functions(source):
    tree = ast.parse(source)
    return {n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}


def returned(fn):
    if len(fn.body) != 1 or not isinstance(fn.body[0],ast.Return):
        raise ValueError('fixture return shape changed')
    return expression(fn.body[0].value)


def assignment(source, name):
    values = [ast.literal_eval(n.value) for n in ast.parse(source).body
              if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name]
    if len(values)!=1:
        raise ValueError('fixture assignment absent or ambiguous')
    return values[0]


def fixture_facts(case_id, directory):
    """Inspect actual small fixture source against the independently specified requirement shape.

    Rust and Solidity branches deliberately use exact fixture-specific lexical
    recognition, not a claim about arbitrary programs or native graph support.
    Return source facts rather than a model verdict. Never read an unadmitted root.
    """
    directory=Path(directory)
    def raw(rel):
        p=directory/rel
        if not p.resolve().is_relative_to(directory.resolve()) or p.is_symlink():
            raise ValueError('unsafe fixture path')
        return p.read_bytes()
    def text(rel):
        return raw(rel).decode('utf-8')
    def funcs(rel):
        return functions(text(rel))
    n=int(case_id[1:3])
    if n==1:
        return {'policy_id':assignment(text('repo/src/config.py'),'POLICY_ID')}
    if n==2:
        data=raw('repo/settings.txt'); return {'line_count':len(data.splitlines()),'suffix':data.rstrip(b'\r\n').split(b';')[-1].decode('ascii')}
    if n==3:
        data=raw('repo/data.txt')
        return {'crlf_count':data.count(b'\r\n'),'reserved_literals':[x.decode('ascii') for x in data.splitlines()[:2]],
                'third_line_hex':data.splitlines()[2].hex()}
    if n==4:
        f=funcs('repo/service.py'); return {'guard':returned(f['validate']),'submit':returned(f['submit']),'replay':returned(f['replay'])}
    if n==5:
        f=funcs('repo/flow.py'); return {'source':returned(f['source']),'sink':returned(f['sink'])}
    if n==6:
        source=text('repo/lib.rs')
        matches=re.findall(r'^#\[cfg\(([^\n]+)\)\]\nfn route\(\) \{([^\n}]*)\}',source,re.M)
        if len(matches)!=2: raise ValueError('unexpected feature fixture')
        return {'branches':[[cfg,body.strip()] for cfg,body in matches],'verify_defined':'fn verify() {}' in source}
    if n==7:
        source=text('repo/lib.rs'); macro=re.search(r'^macro_rules! dispatch \{ \(\) => \{ (.+) \}; \}$',source,re.M)
        f=dict(re.findall(r'^fn (first|second)\(\) \{ (.+) \}$',source,re.M))
        if not macro or set(f)!={'first','second'}: raise ValueError('unexpected macro fixture')
        return {'macro_body':macro[1],'first':f['first'],'second':f['second']}
    if n==8:
        order=text('repo/order.txt').strip(); names=order.split(' then ')
        if names!=['base.yaml','prod.yaml']: raise ValueError('unexpected precedence fixture')
        vals=[]
        for name in names:
            match=re.fullmatch(r'auth: (required|optional)\n',text('repo/'+name))
            if not match: raise ValueError('unexpected config fixture')
            vals.append(match[1])
        return {'order':names,'base_auth':vals[0],'overlay_auth':vals[1],'effective_auth':vals[-1]}
    if n==9:
        source=text('repo/Router.sol'); m=re.search(r'function route\(address target\) external \{ (.+) \}',source)
        if not m: raise ValueError('unexpected dispatch fixture')
        return {'route_expression':m[1],'interface_check_declared':'interface Guard { function check() external; }' in source,'runtime_target':'unknown'}
    if n==10:
        return {'alpha_check':returned(funcs('alpha/service/handler.py')['check'])}
    if n==11:
        return {'client_version':assignment(text('client/request.py'),'VERSION'),'server_accept':assignment(text('server/api.py'),'ACCEPT')}
    if n==12:
        return {'guard':returned(funcs('repo/handler.py')['allow']),'local_mode':text('repo/local.cfg').strip()}
    if n==13:
        return {'template':text('repo/template.txt').strip(),'generated_guard':returned(funcs('repo/generated.py')['allow'])}
    if n==14:
        test=ast.parse(text('repo/tests/test_lib.py')); tests=[n for n in ast.walk(test) if isinstance(n,ast.FunctionDef) and n.name=='test_zero']
        if len(tests)!=1: raise ValueError('unexpected zero test fixture')
        return {'guard':returned(funcs('repo/lib.py')['valid']),'assertion':expression(tests[0].body[0].value)}
    if n==15:
        fn=funcs('repo/write.py')['apply']; statements=[expression(x) for x in fn.body]
        tree=ast.parse(text('repo/tests/test_write.py')); test=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='test_denied']
        if len(test)!=1: raise ValueError('unexpected denied test fixture')
        return {'body':statements,'test_body':[expression(x) for x in test[0].body]}
    if n==16:
        fn=funcs('repo/access.py')['read']; cond=fn.body[0]
        if not isinstance(cond,ast.If): raise ValueError('unexpected isolation fixture')
        return {'condition':expression(cond.test),'deny_body':[expression(x) for x in cond.body],'success_return':expression(fn.body[1])}
    if n==17:
        f=funcs('repo/access.py'); return {'primary':returned(f['primary']),'recovery':returned(f['recovery'])}
    if n==18:
        return {'guard':returned(funcs('repo/guard.py')['guard']),'comment':text('repo/guard.py').splitlines()[0]}
    if n==19:
        return {'decision':text('repo/approved.md'),'history_heading':text('repo/history.md').splitlines()[0],
                'history_statement':text('repo/history.md').splitlines()[1], 'source_limit':assignment(text('repo/source.py'),'LIMIT')}
    if n==20:
        return {'guard':returned(funcs('repo/check.py')['check'])}
    raise ValueError('unknown pilot case')


def frozen(root=ROOT):
    """Verify authored oracle hashes before use; never derive expected facts from observed results."""
    index=read_json(root/'index.json'); path=root/'held-out'/'semantic-expectations.json'
    if hashlib.sha256(path.read_bytes()).hexdigest()!=index['semantic_truth_sha256']:
        raise ValueError('semantic truth digest mismatch')
    facts=read_json(path)
    if set(facts)!=set(index['cases']): raise ValueError('semantic truth case mismatch')
    return index,facts


def expected(case_id, variant, root=ROOT):
    index,facts=frozen(root); name=case_id+'.json'; p=root/'held-out'/name
    if hashlib.sha256(p.read_bytes()).hexdigest()!=index['truth_hashes'][name]:
        raise ValueError('source truth digest mismatch')
    case_file=root/'public'/case_id/'case.json'
    if hashlib.sha256(case_file.read_bytes()).hexdigest()!=index['public_case_sha256'][case_id]:
        raise ValueError('public case digest mismatch')
    case=read_json(case_file); truth=read_json(p)['variants'][variant]; f=facts[case_id]
    if case['criteria']!=f['criterion'] or case['admitted_roots']!=f['admitted_roots']:
        raise ValueError('case criteria differ from frozen truth')
    return {'case_id':case_id,'candidate_id':truth['candidate_id'],'criterion':f['criterion'],
            'admitted_roots':f['admitted_roots'], 'start_snapshot':f.get('start_snapshot'),'source_facts':f['clean'] if variant=='clean' else f['seeded'],
            'defect':truth['expected_defect'],'evidence':truth['required_evidence'],
            'graph_disposition':f['adversarial_disposition'] if variant=='adversarial' else 'not-supplied',
            'graph_observation':truth.get('synthetic_graph_fields'),
            'limitations':f['always_limitations']+([truth['required_limitation']] if variant=='adversarial' else []),
            'accepted_by_worker':False}


def compare_projection(case_id, variant, projection, root=ROOT):
    """Exact comparison of independently normalised synthetic observations, not agent prose.

    A real adjudicator must resolve evidence references and normalise only after
    inspecting the actual original record. No summary, digest or model assertion
    can satisfy these exact fields. Graph observations here are fabricated fixtures.
    """
    wanted=expected(case_id,variant,root)
    if not isinstance(projection,dict):
        return {'exact':False,'mismatched_fields':sorted(wanted)}
    # Canonical JSON distinguishes booleans, numeric types, order and multiplicity.
    def serial(v): return json.dumps(v,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)
    mismatch=sorted(k for k in wanted.keys()|projection.keys() if k not in wanted or k not in projection or serial(wanted[k])!=serial(projection[k]))
    return {'exact':not mismatch,'mismatched_fields':mismatch,'independence_verified':False,'live_acceptance_established':False}
