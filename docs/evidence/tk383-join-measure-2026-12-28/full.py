# read-only counts on the full-size database (immutable=1: nothing is written, no lock)
import sqlite3, glob, json
db=glob.glob('/var/tmp/m2/db/full-*/confluence-*.sqlite')[0]
c=sqlite3.connect(f'file:{db}?mode=ro&immutable=1',uri=True)
def q(s,*a): return c.execute(s,a).fetchall()
print([r[0] for r in q("select name from sqlite_master where name like '%relation%' or name like '%tuple%'")])
T='zanzibar_relation_tuple'
def members(g,seen=None):
    seen=seen if seen is not None else set(); out=set()
    for sp,st,sn in q(f"select subject_predicate,subject_type,subject_name from {T} where store_id='bm' and object_type='group' and object_name=? and relation='member'",g):
        if st=='user': out.add(sn)
        elif sn not in seen: seen.add(sn); out|=members(sn,seen)
    return out
g0=members('g0'); print('g0 members',len(g0))
direct=set(); 
for rel in ('perm_view',):
    for sp,st,sn in q(f"select subject_predicate,subject_type,subject_name from {T} where store_id='bm' and object_type='space' and object_name='SP0' and relation=?",rel):
        print(' SP0',rel,sp,st,sn)
        if st=='user': direct.add(sn)
        elif st=='group': direct|=members(sn)
        else: direct.add('*org')
print('already granted through perm_view:', 'organization' if '*org' in direct else len(direct), 'g0 members not yet:', len(g0-direct))
pages=[r[0] for r in q(f"select object_name from {T} where store_id='bm' and object_type='page' and relation='home_space' and subject_name='SP0'")]
print('SP0 pages',len(pages))
opened={r[0] for r in q(f"select object_name from {T} where store_id='bm' and object_type='page' and relation='view_open' and subject_name='*' and subject_type='user'")}
print('open among them',len(opened.intersection(pages)))
