"""False-alarm fuzz: legit public ops, random nested savepoints/rollbacks/node removal/reopen of guards, two stores on one session."""
import random, sys, traceback
from collections import Counter
from sqlmodel import Session, SQLModel, create_engine, select
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.models import Edge, Node, IndexStore, DeltaOutbox
from zanzibar.graphindex.invariants import InvariantViolation, install_paranoia
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.outbox import outbox_watermark, prune_outbox
from zanzibar.schema import parse_openfga_schema, Entity, RelationalTriple
PURE='''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
'''
BOOL=PURE+'''    define banned: [user, group#member]
    define can: viewer but not banned
'''
STAR=BOOL.replace('define banned: [user,','define banned: [user, user:*,')
SCH={'pure':PURE,'bool':BOOL,'star':STAR}
stats=Counter()
def tuples(r,b):
    k=r.random(); u=f'u{r.randrange(3)}'; g=f'g{r.randrange(4)}'; d=f'd{r.randrange(2)}'
    s=('...', 'user', u) if r.random()<.5 else ('member','group',f'g{r.randrange(4)}')
    if k<.5: return (*s,'member','group',g)
    rel='banned' if (b!='pure' and r.random()<.5) else 'viewer'
    if b=='star' and rel=='banned' and r.random()<.3: s=('...','user','*')
    return (*s,rel,'doc',d)
def closure_ok(sess,sid):
    es=sess.exec(select(Edge).where(Edge.store_id==sid)).all()
    adj={}; 
    for e in es:
        if e.direct_edge_count>0: adj.setdefault(e.subject_id,set()).add(e.object_id)
    real=set()
    for s in adj:
        st=list(adj[s]); seen=set(st)
        while st:
            for m in adj.get(st.pop(),()):
                if m not in seen: seen.add(m); st.append(m)
        real|={(s,o) for o in seen}
    return real=={(e.subject_id,e.object_id) for e in es}
def run(seed,kind,fresh_begin):
    r=random.Random(seed)
    from sqlalchemy import event
    eng=create_engine('sqlite:///:memory:')
    if fresh_begin:
        @event.listens_for(eng,'connect')
        def c(d,_): d.isolation_level=None
        @event.listens_for(eng,'begin')
        def b(c): c.exec_driver_sql('BEGIN')
    SQLModel.metadata.create_all(eng); sess=Session(eng)
    rs=parse_openfga_schema(SCH[kind],enable_boolean=True)
    st={}
    for sid in ('a','b'):
        sess.add(IndexStore(id=sid)); sess.commit()
        w=WildcardIndex(ReachabilityIndex(sess,store_id=sid),rs.schema_info)
        st[sid]=(w,DeltaProcessor(w,rs.compiled) if rs.compiled and rs.compiled.plans else None)
        install_paranoia(sess,sid,rs.schema_info,level='full')
    sps=[]; live=[]  # stack of tuple-state snapshots
    cur={'a':Counter(),'b':Counter()}; base={k:Counter(v) for k,v in cur.items()}
    snap=lambda: {k:Counter(v) for k,v in cur.items()}
    log=[]
    for step in range(40):
        x=r.random()
        try:
            if x<.6:
                sid=r.choice('ab'); w,p=st[sid]
                rem=cur[sid] and r.random()<.5
                t=r.choice(sorted(cur[sid])) if rem else tuples(r,kind)
                if not rem and cur[sid][t]: continue
                sp=sess.begin_nested()
                wm=outbox_watermark(sess,sid)
                try:
                    tr=RelationalTriple(Entity(t[1],t[2]),t[3],Entity(t[4],t[5]),Ellipsis if t[0]=='...' else t[0])
                    for d in rs.apply(tr):
                        dp='...' if d.subject_predicate is Ellipsis else d.subject_predicate
                        (w.remove_tuple if rem else w.add_tuple)(dp,d.subject.type,d.subject.name,d.relation,d.object.type,d.object.name)
                    if p: p.run_cascade(wm)
                    sp.commit(); stats['write']+=1
                    if rem: del cur[sid][t]
                    else: cur[sid][t]=1
                    log.append(('rem' if rem else 'add',sid,t))
                except InvariantViolation: raise
                except ValueError as e:
                    sp.rollback(); stats['refused']+=1; log.append(('ref',sid,t))
            elif .6<=x<.72 and len(sps)<3:
                sps.append((sess.begin_nested(),snap())); log.append('SP')
            elif .72<=x<.82 and sps:
                s,sn=sps.pop()
                if r.random()<.6: s.rollback(); cur=sn; log.append('SPrb'); stats['sprb']+=1
                else: s.commit(); log.append('SPrel'); stats['sprel']+=1
            elif .82<=x<.88 and (fresh_begin or not sps):
                sess.rollback(); sps=[]; log.append('RB'); stats['rootrb']+=1
                cur={k:Counter(v) for k,v in base.items()} 
                if not fresh_begin: cur=None
            elif .88<=x<.98:
                while sps: sps.pop()[0].commit()
                sess.commit(); base=snap(); log.append('C'); stats['commit']+=1
                if r.random()<.4:
                    for sid in 'ab': prune_outbox(sess,sid,outbox_watermark(sess,sid))
                    sess.commit(); stats['prune']+=1
                for sid in 'ab': assert closure_ok(sess,sid)
        except InvariantViolation as e:
            stats['ALARM']+=1
            print('ALARM',seed,kind,fresh_begin,e,log[-8:]); break
        if cur is None: break
    sess.close(); eng.dispose()
n=int(sys.argv[1])
for seed in range(n):
    for k in SCH: run(seed,k,True)
print(dict(stats))
