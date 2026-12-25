"""writers: 2 on store g, 1 on store h, 2 readers; 12 s per table form. Errors, writes done, final state vs oracle and vs rebuilt index"""
from common import *
import threading,time,collections
import fuzz
from fuzz import SC,gen,G
from tests.oracle import Oracle,OracleTuple
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.setengine import RelationTuple
from sqlmodel import select
def go(form,secs=12):
    e=pg('a' if form=='old' else 'b',pool_size=10); (fresh if form=='new' else old)(e)
    for g in 'gh':
        with Session(e) as s: Store(s,g,schema=SC)
    err=collections.Counter(); n=collections.Counter(); stop=time.time()+secs
    def w(g,seed):
        r=random.Random(seed); mine=[]
        with Session(e) as s:
            st=Store(s,g,paranoia=False) if 0 else Store(s,g)
            while time.time()<stop:
                t=r.choice(mine) if mine and r.random()<.5 else gen(r)
                op='remove_tuple' if t in mine else 'add_tuple'
                try: getattr(st,op)(*t); n[g,op]+=1; (mine.remove if t in mine else mine.append)(t)
                except Exception as x: s.rollback(); err[type(x).__name__+':'+str(x)[:60]]+=1; (mine.remove(t) if t in mine else 0)
    def rd(g):
        r=random.Random(9)
        with Session(e) as s:
            st=Store(s,g)
            while time.time()<stop:
                u,rel,t,o=r.choice(G)
                try: st.check(f'user:{u}',rel,f'{t}:{o}'); n['read']+=1; s.rollback()
                except Exception as x: s.rollback(); err['R '+type(x).__name__+':'+str(x)[:60]]+=1
    T=[threading.Thread(target=w,args=a) for a in (('g',1),('g',2),('h',3))]+[threading.Thread(target=rd,args=(g,)) for g in 'gh']
    [t.start() for t in T]; [t.join() for t in T]
    print(form,dict(n),dict(err),flush=True)
    for g in 'gh':
        with Session(e) as s:
            st=Store(s,g); held=s.exec(select(RelationTuple).where(RelationTuple.store_id==g)).all()
            ref=Oracle(SC,[OracleTuple(x.subject_predicate,x.subject_type,x.subject_name,x.relation,x.object_type,x.object_name) for x in held])
            bad=[q for q in G if st.check(f'user:{q[0]}',q[1],f'{q[2]}:{q[3]}')!=ref.check('...','user',*q)]
            print(' ',g,len(held),'tuples, wrong answers',bad)
    print('  server deadlocks',e.connect().execute(text('select deadlocks from pg_stat_database where datname=current_database()')).scalar())
    e.dispose()
go('old');go('new')
