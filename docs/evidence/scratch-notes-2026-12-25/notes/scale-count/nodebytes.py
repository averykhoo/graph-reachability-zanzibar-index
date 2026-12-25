"""Bytes per node / residue / residue-ref row in the shipped tables, filled from a stage-1 pickle of 10,000 issues. usage: nodebytes.py X.pkl URL"""
import sys, pickle, json
import count as C
from sqlalchemy import text, insert, create_engine
from sqlmodel import SQLModel, Session
import zanzibar.store
from zanzibar.graphindex.models import Node, Residue, ResidueRef, IndexEntity
D = pickle.load(open(sys.argv[1], 'rb')); e = create_engine(sys.argv[2]); SQLModel.metadata.create_all(e); pg = e.dialect.name != 'sqlite'
pre = {'ticket': 'T', 'page': 'PG', 'blogpost': 'BL'}
nm = lambda t, o: pre[t] + str(o) if t in pre else D['objs'][t][o]
rows = {}
for i, k in enumerate(D['keys']):
    if k and (i < 1004 or i in D['used']): rows[k] = 1
for p, o in list(zip(D['n_pred'], D['n_obj'])) + list(zip(D['far_pred'], D['far_obj'])):
    t, r = D['preds'][p]; rows[r, t, nm(t, o), ''] = 1
for p, s in zip(D['far_pred'], D['far_sub']): t, r = D['preds'][p]; rows['...', t, nm(t, s), ''] = 1
idx = {k: i + 1 for i, k in enumerate(rows)}
def many(m, rs):
    with e.begin() as c:
        for i in range(0, len(rs), 20000): c.execute(insert(m), rs[i:i + 20000])
with e.begin() as c: c.execute(text("insert into zanzibar_index_store (id) values ('gidx')")) if False else None
from sqlalchemy import inspect
print([t for t in inspect(e).get_table_names()])
with e.begin() as c:
    if pg: c.execute(text("set session_replication_role = replica"))
    for i in range(0, 1): pass
def load(m, rs):
    with e.begin() as c:
        if pg: c.execute(text("set local session_replication_role = replica"))
        for i in range(0, len(rs), 20000): c.execute(insert(m), rs[i:i + 20000])
load(Node, [dict(id=i, store_id='gidx', predicate=k[0], type=k[1], name=k[2], wildcard=k[3], implicit=True, reference_count=2) for k, i in idx.items()])
rs, rf = [], []
kid = lambda b: [idx[D['keys'][i]] for i in range(b.bit_length()) if b >> i & 1 and D['keys'][i] in idx]
for p, o, r in zip(D['r_pred'], D['r_obj'], D['r_id']):
    t, rel = D['preds'][p]; S, ne, up = D['ress'][r]; oid = idx[rel, t, nm(t, o), '']; a, b = kid(ne), kid(up)
    rs.append(dict(store_id='gidx', object_node_id=oid, relation=rel, stars=json.dumps([['anonymous', '...']] * (S >> 1) + [['user', '...']] * (S & 1)), neg=json.dumps(a), upos=json.dumps(b), version=1))
    rf += [dict(store_id='gidx', subject_node_id=x, object_node_id=oid) for x in sorted(set(a) | set(b))]
load(Residue, rs); load(ResidueRef, rf)
c = e.connect().execution_options(isolation_level='AUTOCOMMIT'); c.execute(text('vacuum full' if pg else 'vacuum'))
for m, n in ((Node, len(idx)), (Residue, len(rs)), (ResidueRef, len(rf))):
    t = m.__tablename__
    b = c.execute(text(f"select pg_total_relation_size('{t}')" if pg else f"select sum(pgsize) from dbstat where name in (select name from sqlite_schema where tbl_name='{t}')")).scalar()
    print(e.dialect.name, t, n, 'rows', b, 'bytes', round(b / n, 1), 'per row')
