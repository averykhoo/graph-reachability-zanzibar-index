"""real Store with the prototype installed: sync, and async with catch_up(batch), refusals and reuse. st2.py FIRST N"""
import g2; from g2 import *
from types import SimpleNamespace as NS
from sqlmodel import Session
from zanzibar.store import Store
from zanzibar.schema import IndexResourceLimit
def case(seed,eng):
    r=random.Random(f'st {seed}'); gx,sch,s=schema(r); big=r.random()<.6
    P=[('user',f'u{i}') for i in range(18 if big else 5)]+[('bot','b0'),('bot','b1')]; PG=P+[('user','ghost'),('bot','ghost')]
    names=dict(group=[f'g{i}' for i in range(4)],folder=[f'f{i}' for i in range(9 if big else 4)],doc=[f'd{i}' for i in range(20 if big else 5)])
    glue.SIDE=None; core.MAX_PATH_COUNT=LIM; seam.BOUND=50000; sync=r.random()<.5; pc=r.choice([LIM,LIM,3,2]); cap=r.choice([None,None,25]); low=int(KEEP('FB') or r.choice([50,20,5,2,1]))
    ses=Session(eng)
    try: st=Store(ses,f's{seed}',schema=s,sync=sync,paranoia=r.choice([False,'residue']))
    except (ValueError,NotImplementedError) as e: C['schema refused']+=1; ses.close(); return
    C['schemas']+=1; C['sync' if sync else 'async']+=1; keys=[('group','member',g) for g in names['group']]+[(t,n,o) for t in sch for q in sch[t] for n in q for o in names[t]]; rel_of={t:{n:kinds(e) for q in sch[t] for n,e in q.items()} for t in sch}; gr='raw' if gx else 'member'
    def tup():
        z=r.random()
        if z<.35:
            g=r.choice(names['group'])
            if gx and z<.07: return ('...',*r.choice(P),'out','group',g)
            if z<.12: 
                a,b=sorted(r.sample(names['group'],2)); return ('member','group',b,gr,'group',a)
            return ('...',*r.choice(P),gr,'group',g)
        t=r.choice(['folder','doc']); o=r.choice(names[t])
        if z<.55: return ('...','folder',r.choice(names['folder']),'up',t,o)
        n=r.choice([n for n,k in rel_of[t].items() if k]); k=r.choice(rel_of[t][n]); 
        return (('...',*r.choice([p for p in P if p[0]==k])) if k in('user','bot') else ('...',k[:-2],'*') if k in('user:*','bot:*') else ('member','group','*' if '*' in k else r.choice(names['group'])))+(n,t,o)
    f=lambda x:(f'{x[1]}:{x[2]}'+('' if x[0]=='...' else '#'+x[0]),x[3],f'{x[4]}:{x[5]}')
    held=set(); w=NS(session=ses,store_id=st.widx.idx.store_id); idx=set()
    def chk(tag):
        want=truth(gx,sch,held,names,PG); got=table(w,keys,PG); C['facts']+=len(keys)*len(PG)
        al=[(k,sorted(got[k]-want[k])) for k in keys if got[k]-want[k]]; dn=[(k,sorted(want[k]-got[k])) for k in keys if want[k]-got[k]]
        for _ in range(12):
            t,n,o=r.choice(keys); p=r.choice(PG); a=st.check(f'{p[0]}:{p[1]}',n,f'{t}:{o}'); C['Store.check']+=1
            if a!=(p in want[t,n,o]): al.append(('Store.check',p,t,n,o,a))
        if al or dn: C['** WRONG']+=1; print('** WRONG',seed,tag,'sync' if sync else 'async','bound',seam.BOUND,'pc',pc,'cap',cap,len(al),len(dn),al[:2],dn[:2],flush=True); return 1
    def one(op,x):
        try: (st.add_tuple if op=='add' else st.remove_tuple)(*f(x)); (held.add if op=='add' else held.discard)(x); C['ok']+=1
        except (AdmissionRejected,) as e: C['refused '+type(e).__name__]+=1
    for _ in range(80 if big else 20): 
        x=tup(); x in held or one('add',x)
    if not sync: st.catch_up()
    if chk('seed'): return
    core.MAX_PATH_COUNT=pc; seam.BOUND=low
    if cap: st.widx.idx.max_closure_fanout=cap
    for step in range(int(KEEP('STEPS',6))):
        ops=[]; m=r.choice(['mix','person','up'])
        if m=='mix': n=r.choice([1,4,12]); [one('remove',r.choice(sorted(held))) if held and r.random()<.5 else (lambda x: x in held or one('add',x))(tup()) for _ in range(n)]
        elif m=='person': 
            g=r.choice(names['group'])
            for p in r.sample(P,3): x=('...',*p,gr,'group',g); one('remove' if x in held else 'add',x)
            z=[x for x in sorted(held) if x[2]=='*' or x[0]=='member'] 
            if z: one('remove',r.choice(z))
        else:
            for x in [x for x in sorted(held) if x[3]=='up'][:6]:
                one('remove',x); y=x[:2]+(r.choice(names['folder']),)+x[3:]; y in held or one('add',y)
        if not sync:
            try: st.catch_up(batch=r.choice([None,None,3,1])); C['catch_up']+=1
            except Exception as e:
                C['stall '+type(e).__name__]+=1
                if not isinstance(e,IndexResourceLimit): raise
                core.MAX_PATH_COUNT=LIM; st.catch_up(); core.MAX_PATH_COUNT=pc
        if chk((step,m)): return
    ses.rollback(); ses.close()
f_,n=map(int,sys.argv[1:3]); DSN=KEEP('DSN'); eng=None; end=time.process_time()+float(KEEP('SECS',1e9))
for i in range(f_,f_+n):
    if time.process_time()>end: break
    if eng is None or not DSN and (i-f_)%10==0:
        if DSN: eng=create_engine(DSN); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
        else: eng=W._memory_engine(None)
    try: case(i,eng)
    except Exception as e: C['** EXC '+type(e).__name__]+=1; print('** EXC',i,'bound',seam.BOUND,type(e).__name__,str(e)[:300],traceback.format_exc().splitlines()[-8:-1],flush=True); eng=None
print('DONE',f_,'..',i,'pg' if DSN else 'sqlite',dict(sorted(C.items())),{k:seam.STAT[k] for k in ('early','wide','spills','cycles')})
