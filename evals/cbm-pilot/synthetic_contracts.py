"""Test-only contracts for reversible representation, references and paging.

The byte-table format below is deliberately NOT an upstream CBM format. It is
an unambiguous synthetic control, not a decoder for installed servers. No I/O,
execution, native MCP or worker-facing schema is introduced by this module.
"""
import re

FORMAT = 'tokenmiser-synthetic-byte-table-v1'
HEX = re.compile(r'(?:[0-9a-f]{2})*\Z')


def decode_bytes(value):
    if not isinstance(value,str) or not HEX.fullmatch(value):
        raise ValueError('invalid canonical hex')
    return bytes.fromhex(value)


def encode(rows, prefix_table, scope):
    """Encode raw path/code bytes; the other fields stay literal and ordered."""
    if not isinstance(scope,str) or not scope or not isinstance(prefix_table,dict) or not all(
            isinstance(k,str) and k and isinstance(v,bytes) for k,v in prefix_table.items()):
        raise ValueError('invalid response-local dictionary')
    result=[]
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('path'),bytes) or not isinstance(row.get('code'),bytes):
            raise ValueError('invalid raw row')
        path=row['path']; matches=[(len(v),k,v) for k,v in prefix_table.items() if path.startswith(v)]
        if matches:
            _,key,prefix=max(matches); encoded={'kind':'prefix','key':key,'suffix_hex':path[len(prefix):].hex()}
        else:
            encoded={'kind':'raw','hex':path.hex()}
        result.append(dict(row,path=encoded,code={'kind':'raw','hex':row['code'].hex()}))
    return {'format':FORMAT,'scope':scope,'dictionary':{k:v.hex() for k,v in prefix_table.items()},'rows':result}


def decode(packet, expected_scope):
    if (not isinstance(packet,dict) or set(packet)!={'format','scope','dictionary','rows'} or packet['format']!=FORMAT
            or not isinstance(expected_scope,str) or not expected_scope or packet['scope']!=expected_scope
            or not isinstance(packet['dictionary'],dict) or not isinstance(packet['rows'],list)):
        raise ValueError('unsupported or mismatched representation')
    table={}
    for k,v in packet['dictionary'].items():
        if not isinstance(k,str) or not k: raise ValueError('invalid prefix key')
        table[k]=decode_bytes(v)
    def raw_value(item):
        if not isinstance(item,dict) or set(item)!={'kind','hex'} or item['kind']!='raw':
            raise ValueError('invalid raw byte value')
        return decode_bytes(item['hex'])
    rows=[]
    for row in packet['rows']:
        if not isinstance(row,dict) or not isinstance(row.get('path'),dict) or 'code' not in row:
            raise ValueError('invalid row')
        path=row['path']
        if path.get('kind')=='prefix':
            if set(path)!={'kind','key','suffix_hex'} or not isinstance(path['key'],str) or path['key'] not in table:
                raise ValueError('unresolved prefix')
            name=table[path['key']]+decode_bytes(path['suffix_hex'])
        else:
            name=raw_value(path)
        rows.append(dict(row,path=name,code=raw_value(row['code'])))
    return rows


def resolve_reference(reference, expected, authorised):
    """Synthetic adjudicator checks exact access/identity; never opens a filesystem path."""
    fields={'artifact_id','root','candidate','path','start','end','provenance'}
    if not isinstance(reference,dict) or set(reference)!=fields:
        return {'status':'partial','reason':'incomplete-reference'}
    if reference!=expected:
        return {'status':'partial','reason':'identity-mismatch'}
    artifact=authorised.get(reference['artifact_id'])
    if artifact is None:
        return {'status':'partial','reason':'recipient-access-unavailable'}
    if artifact.get('reference')!=reference or not isinstance(artifact.get('exact_bytes'),bytes) or artifact.get('redacted',False):
        return {'status':'partial','reason':'artifact-not-exact'}
    return {'status':'resolved','exact_bytes':artifact['exact_bytes']}


def inspect_pages(pages, expected_stream, expected_snapshot, expected_arguments):
    """Synthetic page ledger: negative controls, not portable native argument names."""
    cursor=None; visited=set(); rows=[]; by_id={}; errors=[]; terminal=False; observations=[]
    for page in pages:
        observations.append(page)
        if terminal:
            errors.append('page-after-terminal'); break
        if not isinstance(page,dict) or not {'stream','snapshot','arguments','cursor','next_cursor','has_more','rows','truncated','outcome'} <= set(page):
            errors.append('malformed-page'); break
        if (page['stream']!=expected_stream or page['snapshot']!=expected_snapshot or page['arguments']!=expected_arguments):
            errors.append('identity-drift'); break
        if page['cursor']!=cursor:
            errors.append('wrong-continuation'); break
        if page['outcome']!='completed':
            errors.append('failed-page'); break
        if type(page['has_more']) is not bool or type(page['truncated']) is not bool or not isinstance(page['rows'],list):
            errors.append('malformed-page'); break
        for row in page['rows']:
            if not isinstance(row,dict) or not isinstance(row.get('id'),str):
                errors.append('malformed-row'); break
            rows.append(row)
            if row['id'] in by_id and by_id[row['id']]!=row:
                errors.append('conflicting-row')
            by_id[row['id']]=row
        if errors: break
        if page['truncated']:
            errors.append('truncated'); break
        next_cursor=page['next_cursor']
        if page['has_more']:
            if not isinstance(next_cursor,str) or not next_cursor or next_cursor==cursor or next_cursor in visited:
                errors.append('missing-or-nonadvancing-continuation'); break
            visited.add(next_cursor); cursor=next_cursor
        elif next_cursor is not None:
            errors.append('inconsistent-terminal'); break
        else:
            terminal=True; cursor=None
    if not terminal and not errors:
        errors.append('unfinished-stream')
    return {'complete':terminal and not errors,'rows':rows,'observed_pages':observations,'pending_cursor':cursor,'limitations':errors}
