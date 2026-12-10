"""Normalised attempt indexes, transactionally sealed with the canonical row.

Checksums detect corruption, not a writer able to replace all stored data.
Legacy stores remain reportable without pretending their history was sealed.
"""
import hashlib
import json
import sqlite3
from pathlib import Path
import os


def encoded(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False)


def digest(value):return hashlib.sha256(encoded(value).encode()).hexdigest()

TABLES=('events','judgements','usage','artifacts','incidents','reservations')


def initialise(db):
    db.execute('CREATE TABLE attempt_seals(id TEXT PRIMARY KEY REFERENCES attempts(id) ON DELETE CASCADE, sha256 TEXT NOT NULL)')
    for table in TABLES:
        db.execute(f'CREATE TABLE {table}(attempt_id TEXT NOT NULL REFERENCES attempts(id) ON DELETE CASCADE, ordinal INTEGER NOT NULL CHECK(ordinal>=0), record TEXT NOT NULL, PRIMARY KEY(attempt_id,ordinal))')
    db.execute('PRAGMA user_version=3')


def projection(row):
    return {'events':row.get('observations',{}).get('operations',[]),'judgements':row.get('criteria',[]),
            'usage':row.get('observations',{}).get('usage',[]),'artifacts':row.get('artifacts',[]),
            'incidents':[{'category':key,'description':row[key]} for key in ('incident','budget_incident') if key in row],
            'reservations':[{'reserved_usd':row.get('reservation_usd'),'reported_cost_usd':row.get('cost_usd'),'state':row['status']}]}


def seal(db,row):
    if db.execute('PRAGMA user_version').fetchone()[0]!=3:return
    ident=row['attempt_id']; db.execute('INSERT OR REPLACE INTO attempt_seals VALUES (?,?)',(ident,digest(row)))
    for table,items in projection(row).items():
        db.execute(f'DELETE FROM {table} WHERE attempt_id=?',(ident,))
        db.executemany(f'INSERT INTO {table} VALUES (?,?,?)',((ident,i,encoded(item)) for i,item in enumerate(items)))


def verify(db,rows):
    if db.execute('PRAGMA user_version').fetchone()[0]!=3:return 'legacy-no-attempt-seals'
    seals=dict(db.execute('SELECT id,sha256 FROM attempt_seals'))
    if len(seals)!=len(rows) or any(seals.get(r['attempt_id'])!=digest(r) for r in rows):raise ValueError('attempt seal mismatch')
    for table in TABLES:
        expected=[(r['attempt_id'],i,encoded(item)) for r in rows for i,item in enumerate(projection(r)[table])]
        actual=list(db.execute(f'SELECT attempt_id,ordinal,record FROM {table} ORDER BY attempt_id,ordinal'))
        if actual!=sorted(expected):raise ValueError('attempt index mismatch')
    return 'verified'


def migrate(db,path,rows):
    """Explicit owned backup; never certify historical rows as original seals."""
    if db.execute('PRAGMA user_version').fetchone()[0]!=2:raise ValueError('only schema 2 migration supported')
    backup=Path(path)/'schema2-backup.sqlite3'
    fd=os.open(backup,os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY,0o600);os.close(fd)
    dest=sqlite3.connect(backup)
    try:db.backup(dest)
    finally:dest.close()
    with db:
        db.execute('BEGIN IMMEDIATE');initialise(db)
        for row in rows:
            details={k:v for k,v in row.items() if k not in ('attempt_id','case_id','repetition','status','verdict','cost_usd')}
            details['seal_origin']='migrated legacy row; not an original attempt seal'
            db.execute('UPDATE attempts SET details=? WHERE id=?',(encoded(details),row['attempt_id']))
            seal(db,{**row,'seal_origin':details['seal_origin']})
