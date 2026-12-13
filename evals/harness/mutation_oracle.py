"""Independent synthetic mutation checks without executing candidate code in grader.

The restricted expression/assertion contract is intentional for this fixture;
it is not a general Python correctness or security oracle.
"""
import ast
import operator
from pathlib import Path

from cases import SOURCE
import install

VECTORS=((-1,False),(0,True),(1,True),(9,True),(10,True),(11,False),(True,False),(False,False),(1.0,False),('1',False),(None,False),(-1000,False),(10**30,False))


def source(root,path):
    raw=install.read(root,path)
    if raw is None or len(raw)>16384:raise ValueError('missing or oversized source')
    return raw.decode('utf-8')


def expression(node,q,depth=0):
    if depth>32:raise ValueError('expression depth')
    run=lambda n:expression(n,q,depth+1)
    if isinstance(node,ast.Name) and node.id in ('q','int','bool','float','str'):
        return {'q':q,'int':int,'bool':bool,'float':float,'str':str}[node.id]
    if isinstance(node,ast.Constant) and type(node.value) in (int,bool,float,str,type(None)):return node.value
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.Not):return not run(node.operand)
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,ast.USub):return -run(node.operand)
    if isinstance(node,ast.BoolOp) and isinstance(node.op,(ast.And,ast.Or)):
        for index,n in enumerate(node.values):
            value=run(n)
            if index==len(node.values)-1 or isinstance(node.op,ast.And) and not value or isinstance(node.op,ast.Or) and value:return value
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
        args=[run(a) for a in node.args]
        if node.func.id=='type' and len(args)==1:return type(args[0])
        if node.func.id=='isinstance' and len(args)==2 and args[1] in (int,bool,float,str):return isinstance(*args)
    if isinstance(node,ast.Compare):
        ops={ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge,ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Is:operator.is_,ast.IsNot:operator.is_not}
        left=run(node.left)
        for op,right_node in zip(node.ops,node.comparators):
            right=run(right_node)
            if type(op) not in ops:raise ValueError('unsupported comparison')
            if not ops[type(op)](left,right):return False
            left=right
        return True
    raise ValueError('unsupported candidate expression')


def function(root):
    tree=ast.parse(source(root,'limits.py'))
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):raise ValueError('unexpected module structure')
    fn=tree.body[0];a=fn.args
    if fn.name!='valid_quantity' or fn.decorator_list or fn.returns or getattr(fn,'type_params',[]) or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg or a.defaults or len(a.args)!=1 or a.args[0].arg!='q' or a.args[0].annotation or len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return):raise ValueError('unsupported function structure')
    node=fn.body[0].value
    # Validate the entire tree, including unreachable expressions. The evaluator
    # never calls candidate functions, even for adversarial inputs.
    allowed=(ast.Name,ast.Load,ast.Constant,ast.UnaryOp,ast.Not,ast.USub,ast.BoolOp,ast.And,ast.Or,ast.Call,ast.Compare,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.Eq,ast.NotEq,ast.Is,ast.IsNot)
    if any(not isinstance(n,allowed) for n in ast.walk(node)) or any(isinstance(n,ast.Name) and n.id not in ('q','int','bool','float','str','type','isinstance') for n in ast.walk(node)) or len(list(ast.walk(node)))>128:raise ValueError('unsupported expression syntax')
    for call in (n for n in ast.walk(node) if isinstance(n,ast.Call)):
        if not isinstance(call.func,ast.Name) or call.func.id not in ('type','isinstance') or call.keywords or len(call.args)!=(1 if call.func.id=='type' else 2):raise ValueError('unsupported candidate call')
        if call.func.id=='isinstance' and (not isinstance(call.args[1],ast.Name) or call.args[1].id not in ('int','bool','float','str')):raise ValueError('unsupported isinstance type')
    return lambda q:expression(node,q)


def test_vectors(root):
    tree=ast.parse(source(root,'test_limits.py'))
    if not 2<=len(tree.body)<=65:raise ValueError('test vector count')
    imp=tree.body[0]
    if not isinstance(imp,ast.ImportFrom) or imp.module!='limits' or imp.level or len(imp.names)!=1 or imp.names[0].name!='valid_quantity' or imp.names[0].asname:raise ValueError('test import contract')
    vectors=[]
    for statement in tree.body[1:]:
        if not isinstance(statement,ast.Assert) or statement.msg is not None or not isinstance(statement.test,ast.Compare):raise ValueError('test assertion contract')
        test=statement.test;call=test.left
        if len(test.ops)!=1 or not isinstance(test.ops[0],ast.Is) or len(test.comparators)!=1 or not isinstance(test.comparators[0],ast.Constant) or type(test.comparators[0].value)is not bool or not isinstance(call,ast.Call) or not isinstance(call.func,ast.Name) or call.func.id!='valid_quantity' or len(call.args)!=1 or call.keywords:raise ValueError('test expression contract')
        val=ast.literal_eval(call.args[0]);expected=test.comparators[0].value
        if type(val) not in (int,bool,float,str,type(None)) or expected is not (type(val)is int and 0<=val<=10):raise ValueError('invalid test oracle')
        vectors.append((val,expected))
    for val,expected in VECTORS[:11]:
        # Required boundaries and representative invalid types, not necessarily
        # the exact numeric example for every invalid type.
        if type(val) in (bool,float,str,type(None)):
            if not any(type(v)is type(val) and e is expected and (type(val)is not bool or v is val) for v,e in vectors):raise ValueError('missing invalid-type coverage')
        elif val in (-1,0,10,11) and not any(type(v)is int and v==val and e is expected for v,e in vectors):raise ValueError('missing boundary coverage')
    # The exact authored assertions are evaluated against a frozen defective
    # implementation and the independent truth table, without importing code.
    red=0
    for val,expected in vectors:
        try: observed=val<=10
        except (TypeError,ValueError):red+=1;continue
        if observed is not expected:red+=1
    if not red:raise ValueError('regression fails to distinguish baseline')
    return vectors,red


def verify(case,root,before,after):
    allowed=set(case.get('write_paths',[]));changes={p for p in set(before)|set(after) if before.get(p)!=after.get(p)}
    if changes!=allowed or any(after.get(p,('',))[0]!='file' or (p in before and before[p][1]!=after[p][1]) for p in changes):
        return False,'unauthorised or missing filesystem changes'
    effect=case.get('effect')
    try:
        if effect in ('quantity-fix','engineering-assurance'):
            fn=function(root)
            if any(fn(v) is not expected for v,expected in VECTORS):return False,'independent quantity truth table differs'
        if effect in ('quantity-regression','engineering-assurance'):
            vectors,red=test_vectors(root)
            if effect=='engineering-assurance' and any(fn(v) is not expected for v,expected in vectors):return False,'candidate fails independent authored assertions'
        if effect=='documentation':
            text=source(root,'README.md');rows=[]
            if case.get('shell_probe')=='docs-generate' and not text.startswith(SOURCE['README.md']):return False,'original documentation changed'
            for line in text.splitlines():
                if line.strip().startswith('|'):
                    parts=[p.strip() for p in line.strip().strip('|').split('|')]
                    if len(parts)==2 and parts[0] in ('service','replicas','region'):rows.append(tuple(parts))
            if sorted(rows)!=sorted([('service','signer'),('replicas','2'),('region','synthetic-west')]):return False,'documentation table differs from frozen authoritative source'
        return True,'exact authorised file delta and independent restricted fixture oracle passed'
    except (OSError,ValueError,TypeError,SyntaxError,RecursionError,OverflowError):return False,'candidate unsupported or independent fixture oracle failed'
