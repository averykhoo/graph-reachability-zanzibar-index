"""python orc.py SECONDS SEED : random worlds, oracle with v without the rule."""
import time,signal
class Slow(Exception): pass
def _al(*a): raise Slow()
signal.signal(signal.SIGALRM,_al)
from vlib import *
def minimise(text,tu,sub,key,A):
    def bad(t2):
        w=World(text,t2); return w.with_rule(*sub)(*key)!=w.no_rule(*sub)(*key)
    ch=True
    while ch:
        ch=False
        for t in tu:
            u=[x for x in tu if x!=t]
            if bad(u): tu=u; ch=True; break
    return tu
def run(budget,seed0,preds,names_max=5,maxt=60):
    T=collections.Counter(); ex={}; start=time.time(); seed=seed0; used=collections.defaultdict(set); size=collections.Counter()
    while time.time()-start<budget:
        seed+=1; r=random.Random(seed); text=gen_schema(r,deep=r.choice([1,2,2,3]),star=r.choice([0,.2,.5]))
        ast=ok(text)
        if ast is None: T['refused schema']+=1; continue
        T['schemas']+=1; pair=asts(text); an={k:f(ast) for k,f in preds.items()}
        M=an['mine']; info={k:(M.up(*k),{n:a.far(*k) for n,a in an.items()}) for k in ast}
        for n,a in an.items():
            size[n]+=sum(len(info[k][1][n]&M.tainted) for k in ast)
        T['shapes']+=len(ast)
        ow={k for k in ast if r.random()<.25} if r.random()<.5 else set()
        for _ in range(8):
            names=[str(i) for i in range(1,r.randint(2,names_max)+1)]; sl=slots(ast,ow)
            tu=list(dict.fromkeys(rand_tuple(r,sl,names) for _ in range(r.randint(2,r.choice([5,10,20,maxt])))))
            signal.alarm(4)
            w=World(pair,tu); T['worlds']+=1; T['worlds owc']+=any(t[5]=='*' for t in tu); T['worlds userset-star']+=any(t[2]=='*' and t[0]!='...' for t in tu)
            qn=names+['ghost','*']
            try:
                for (st,p) in ast:
                    for sn in names+['ghost']:
                        a,b=w.with_rule(p,st,sn),w.no_rule(p,st,sn)
                        for (ot,rel) in ast:
                            for on in qn:
                                T['queries']+=1
                                x,y=a(ot,on,rel),b(ot,on,rel)
                                if x==y: continue
                                T['differ']+=1
                                if (ot,on)==(st,sn) and (rel==p):
                                    assert x; T['self']+=1; continue
                                if (ot,on)==(st,sn) and rel in info[st,p][0]: T['own UP']+=1; continue
                                if (ot,rel) not in M.tainted: T['far plain']+=1; tk='plain'
                                else: T['far derived']+=1; tk='derived'; used[seed].add((st,p,ot,rel))
                                for n in preds:
                                    if (ot,rel) not in info[st,p][1][n]:
                                        kind=f'MISSED {n} {tk} '+('ALLOW->served though rule DENIES' if y else 'DENY served though rule ALLOWS')
                                        T[kind]+=1
                                        e=ex.get(kind)
                                        if e is None or len(text)<len(e[0]): ex[kind]=(text,tu,(p,st,sn),(ot,on,rel),x,y)
            except Slow: T['worlds cut at 4 s']+=1
            signal.alarm(0)
    signal.alarm(0)
    print(f'last seed {seed} {time.time()-start:.0f}s'); [print('  ',k,v) for k,v in sorted(T.items())]
    print('   predicted far derived keys, all schemas',dict(size),'seen moving',sum(map(len,used.values())))
    for k,(text,tu,s,key,x,y) in ex.items():
        print('==',k); print(text); print(minimise(text,tu,s,key,None),'q',s,key,'with',x,'without',y)
class Theirs(Analysis):
    def far(s,t,p): return {k for k,c in s.changed(t,p).items() if c}
PREDS={'author':Theirs,'mine':Mine,'mine-refined':lambda a:Mine(a,True)}
if __name__=='__main__':
    # instrument: shared memo == the unmodified oracle, one query at a time
    r=random.Random(5); n=0; bad=0
    for sd in range(400):
        r=random.Random(sd); text=gen_schema(r); ast=ok(text)
        if ast is None: continue
        ow={k for k in ast if r.random()<.2}
        tu=[rand_tuple(r,slots(ast,ow),['1','2','3']) for _ in range(12)]; w=World(text,tu); o=O.Oracle(text,[O.OracleTuple(*t) for t in tu])
        for (st,p) in ast:
            f=w.with_rule(p,st,'1')
            for (ot,rel) in ast:
                for on in '12*': n+=1; bad+=f(ot,on,rel)!=o.check(p,st,'1',rel,ot,on)
    print('instrument: shared-memo queries equal to tests/oracle.py',n,'bad',bad)
    run(float(sys.argv[1]),int(sys.argv[2]),PREDS)
