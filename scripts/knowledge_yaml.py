"""Bounded managed YAML 1.2 core parsing, separate from native conformance."""
from knowledge_schema import fail


def frontmatter(raw, limit=262144, max_depth=32, max_nodes=10000):
    if len(raw)>limit: fail('$','LIMIT_EXCEEDED')
    try:
        from ruamel.yaml import YAML
        from ruamel.yaml.events import AliasEvent, NodeEvent, CollectionStartEvent, CollectionEndEvent, ScalarEvent
    except ImportError: fail('$','DEPENDENCY_MISSING')
    try:
        text=raw.decode('utf-8')
        if not text.startswith('---\n'): fail('$')
        end=text.find('\n---\n',4)
        if end<0: fail('$')
        metadata=text[4:end]; body=text[end+5:]
        parser=YAML(typ='safe',pure=True); parser.version=(1,2); parser.allow_duplicate_keys=False
        # YAML 1.2 core does not implicitly resolve timestamps; OKF accepts
        # date/date-time spellings as text. The resolver is instance-local.
        resolver=parser.resolver.versioned_resolver
        for ch,items in list(resolver.items()):
            resolver[ch]=[(tag,rx) for tag,rx in items if tag!='tag:yaml.org,2002:timestamp']
        depth=count=0
        for event in parser.parse(metadata):
            count+=1
            if count>max_nodes: fail('$','LIMIT_EXCEEDED')
            if isinstance(event,AliasEvent) or isinstance(event,NodeEvent) and event.anchor: fail('$')
            if getattr(event,'tag',None): fail('$')
            if isinstance(event,CollectionStartEvent):
                depth+=1
                if depth>max_depth: fail('$','LIMIT_EXCEEDED')
            if isinstance(event,CollectionEndEvent): depth-=1
            if isinstance(event,ScalarEvent) and event.value=='<<': fail('$')
        result=parser.load(metadata)
        def walk(value):
            if isinstance(value,dict):
                for k,v in value.items():
                    if type(k) is not str: fail('$')
                    walk(v)
            elif isinstance(value,list):
                for v in value: walk(v)
            elif type(value) not in (str,int,bool,type(None)): fail('$')
        if type(result) is not dict: fail('$')
        walk(result)
        return result,body
    except Exception as exc:
        from knowledge_schema import ContractError
        if isinstance(exc,ContractError): raise
        fail('$')
