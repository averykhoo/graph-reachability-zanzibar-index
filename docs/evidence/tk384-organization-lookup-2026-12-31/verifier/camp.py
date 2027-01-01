"""own differential campaign: camp.py SEED0 SEED1 [--ops] ; env CAMP_DSN for PostgreSQL"""
import warnings; warnings.simplefilter('ignore')
import os, random, sys, time, traceback
from collections import Counter
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy.pool import StaticPool
from zanzibar import Store
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex.wildcard import WildcardIndex
from pyroaring import BitMap
DEBUG=0
C = Counter()
try:
    from zanzibar.graphindex import selfsets as SS
    for nm in ('objects','_solve','_children','_evaluate'):
        def w(nm=nm, real=getattr(SS.SelfSets, nm)):
            def f(self,*a):
                C[nm]+=1
                if nm=='_children' and any(k[3]=='any' for k in a[0]): C['starparent']+=1
                return real(self,*a)
            return f
        setattr(SS.SelfSets, nm, w())
except ImportError: pass
TYPES=('t0','t1','t2')
def gen(r):
    n=r.choice((1,2,2,3)); ts=TYPES[:n]
    rels={t:['m','n','k','v','w'][:r.randint(2,5)] for t in ts}
    star=r.choice((0,0,.15,.4))
    par={t:r.sample(ts,r.randint(1,min(2,n))) for t in ts}
    par2={t:r.sample(ts,1) for t in ts}
    slots=[]
    def direct(t,rel):
        out=[]
        for _ in range(r.randint(1,3)):
            x=r.random()
            if x<.18: q=('user','...',r.random()<star/2)
            else:
                st=r.choice(ts); q=(st,r.choice(rels[st]),r.random()<star/2)
            if q not in out: out.append(q)
        for q in out: slots.append((q[1],q[0],q[2],rel,t))
        return '['+', '.join(a+(':*' if s else '')+('' if p=='...' else '#'+p) for a,p,s in out)+']'
    def ex(t,rel,d):
        x=r.random()
        if d==0 or x<.25:
            y=r.random()
            if y<.45: return direct(t,rel)
            if y<.7: return r.choice(rels[t])
            l,ps=r.choice((('p',par),('q',par2)))
            return r.choice(rels[r.choice(ps[t])])+' from '+l
        op=r.choice(('or','and','but not','but not','or'))
        return '('+ex(t,rel,d-1)+' '+op+' '+ex(t,rel,d-1)+')'
    L=['model','  schema 1.1','type user']
    for t in ts:
        L+=['type '+t,'  relations']
        for l,ps in (('p',par),('q',par2)):
            its=[]
            for q in ps[t]:
                s=r.random()<star
                its.append(q+(':*' if s else '')); slots.append(('...',q,s,l,t)); 
                if s and r.random()<.5: its.append(q); slots.append(('...',q,False,l,t))
            L.append(f'    define {l}: ['+', '.join(its)+']')
        for rel in rels[t]:
            b=ex(t,rel,r.choice((0,1,2,2,3)))
            if b[0]=='(' : b=b[1:-1]
            L.append(f'    define {rel}: {b}')
    ow=frozenset((t,rl) for t in ts for rl in rels[t] if r.random()<(.12 if r.random()<.3 else 0))
    return '\n'.join(L)+'\n',ts,rels,slots,ow
def tup(r,slots,names,ow):
    p,st,s,rel,ot=r.choice(slots)
    on='*' if (ot,rel) in ow and r.random()<.3 else r.choice(names)
    return p,st,'*' if s else r.choice(names),rel,ot,on
class Bad(AssertionError): pass
def ask(r,store,text,cur,ts,rels,names,nsub,bitmap=True,rev=True,widx=None):
    o=Oracle(text,[OracleTuple(*t) for t in cur])
    ns=[*names,'ghost']
    subs=[(p,t,n) for t in ts for p in rels[t] for n in ns]+[('...',t,n) for t in ts for n in ns[:1]]+[('...','user','u'),('...','user','*')]+[(p,t,'*') for t in ts for p in rels[t]]
    weights=[1]*len(subs)
    if len(subs)>nsub: subs=r.sample(subs,nsub)
    objs=[(rl,t,n) for t in ts for rl in [*rels[t],'p','q'] for n in ns]
    w=store.wildcard_index if hasattr(store,'wildcard_index') else store._widx if hasattr(store,'_widx') else widx
    for s in subs:
        res=store.lookup(*s); keys=set(store.result_keys(res)); C['lookups']+=1
        stars={(m[0],m[1]) for m in res.markers if m[2]=='all'}
        truth={q:o.check(*s,*q) for q in objs}
        C['oracle']+=len(truth)
        for (rl,t,n),v in truth.items():
            C['T' if v else 'F']+=1
            got=(t,n,rl) in keys
            if got and not v: raise Bad('EXTRA ALLOW',s,(rl,t,n))
            if v and not got and (t,rl) not in stars: raise Bad('MISSING',s,(rl,t,n))
        extra=keys-{(t,n,rl) for rl,t,n in objs}
        if extra: raise Bad('STRANGE',s,extra)
        for (t,rl) in stars:
            if not o.check(*s,rl,t,'*'): raise Bad('EXTRA MARKER',s,(t,rl))
        for q in r.sample(objs,min(12,len(objs))):
            if store.check(*s,*q)!=truth[q]: raise Bad('CHECK',s,q,truth[q])
        t=r.choice(ts); rl=r.choice(rels[t]); 
        for kw in ({'object_type':t},{'relation':rl},{'object_type':t,'relation':rl}):
            f=store.lookup(*s,**kw); fk=set(store.result_keys(f))
            want={k for k in keys if kw.get('object_type',k[0])==k[0] and kw.get('relation',k[2])==k[2]}
            if fk!=want: raise Bad('FILTER',s,kw,fk^want)
            C['filtered']+=1
        if bitmap: 
            b=store.lookup_bitmap(*s,object_type=t,relation=rl); C['bitmaps']+=1
            want={k[1] for k in keys if k[0]==t and k[2]==rl}
            raw=b.ids if hasattr(b,'ids') else b
            nb=len(BitMap.deserialize(bytes(raw))) if isinstance(raw,(bytes,bytearray)) else len(BitMap(raw))
            if nb+len(b.unmapped)!=len(want) and not b.covers_all:
                if DEBUG: print(b, want)
                raise Bad('BITMAP',s,t,rl,nb,want)
    if rev:
        allsub=[(p,t,n) for t in ts for p in rels[t] for n in ns]+[('...',t,n) for t in ts for n in names]+[('...','user',n) for n in [*names,'nobody']]
        for q in r.sample([x for x in objs if x[2]!='ghost'],3):
            res=store.lookup_reverse(*q); keys=set(store.result_keys(res)); ex=set(store.excluded_keys(res)); mk={(m[0],m[1]) for m in res.markers if m[2]=="any"}
            C['reverse']+=1
            for (p,t,n) in allsub:
                got=(t,n,p) in keys or ((t,p) in mk and (t,n,p) not in ex); v=o.check(p,t,n,*q)
                if got!=v: raise Bad('REVERSE',q,(p,t,n),'got',got,'want',v)
def run(seed,ops,eng):
    r=random.Random(seed)
    for _ in range(400):
        text,ts,rels,slots,ow=gen(r)
        if 'and' not in text and 'but not' not in text: continue
        try: Oracle(text,[])
        except ValueError: C['refused']+=1; continue
        break
    else: return
    names=['1','2','3','4'][:r.randint(2,4)]
    with Session(eng) as s:
        try: store=Store(s,f's{seed}',schema=text,object_wildcard_shapes=ow)
        except Exception as x: C['store '+type(x).__name__]+=1; s.rollback(); return
        C['worlds']+=1; C['owc']+=bool(ow); C['star']+=':*' in text
        cur=set()
        def add(t):
            if t in cur: return
            try: store.add_tuple(*t); cur.add(t); C['adds']+=1
            except Bad: raise
            except Exception as x:
                C['add '+type(x).__name__]+=1; 
                if not isinstance(x,ValueError): raise
        for _ in range(r.choice((6,14,22,34))): add(tup(r,slots,names,ow))
        trail=[text,ow,sorted(cur)]
        try:
            ask(r,store,text,cur,ts,rels,names,14 if not ops else 6)
            if ops:
                for _ in range(8):
                    k=r.random(); 
                    if k<.35: t=tup(r,slots,names,ow); trail.append(('add',t)); add(t)
                    elif k<.65 and cur: t=r.choice(sorted(cur)); trail.append(('rm',t)); store.remove_tuple(*t); cur.discard(t)
                    elif k<.75: trail.append('commit'); s.commit()
                    else:
                        keep=set(cur); sp=s.begin_nested(); trail.append('sp')
                        for _ in range(r.randint(1,3)):
                            if r.random()<.5: t=tup(r,slots,names,ow); trail.append(('add',t)); add(t)
                            elif cur: t=r.choice(sorted(cur)); trail.append(('rm',t)); store.remove_tuple(*t); cur.discard(t)
                        ask(r,store,text,cur,ts,rels,names,4,rev=False)
                        if r.random()<.6: 
                            trail.append('sp rollback'); sp.rollback(); cur=keep; C['sp rollbacks']+=1
                        else: trail.append('sp release'); sp.commit()
                    ask(r,store,text,cur,ts,rels,names,5,rev=False)
        except Bad as x:
            print('SEED',seed,x.args); 
            for a in trail: print(a)
            C['BAD '+x.args[0]]+=1
        s.rollback()
if __name__=='__main__':
    a,b=int(sys.argv[1]),int(sys.argv[2]); ops='--ops' in sys.argv; t0=time.time()
    dsn=os.environ.get('CAMP_DSN')
    for i,seed in enumerate(range(a,b)):
        if dsn:
            if i==0:
                eng=create_engine(dsn,isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(eng)
        else:
            eng=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); SQLModel.metadata.create_all(eng)
        try: run(seed,ops,eng)
        except Exception as x: C['CRASH '+type(x).__name__]+=1; print('CRASH',seed); traceback.print_exc()
        if not dsn: eng.dispose()
        if C['BAD EXTRA ALLOW']+C['BAD MISSING']>int(os.environ.get('MAXBAD',5)): break
    print(dict(C),f'{time.time()-t0:.0f}s last seed {seed}')
    sys.exit(1 if any(k.startswith(('BAD','CRASH')) for k in C) else 0)
