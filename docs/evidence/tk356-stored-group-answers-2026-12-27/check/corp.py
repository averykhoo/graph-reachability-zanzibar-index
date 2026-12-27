"""Every shipped schema: author's analysis against mine; then random worlds on each, what really moves. python corp.py SECS_PER_SCHEMA"""
import time
from vlib import *
from formal.conformance import corpus as C
from orc import Theirs
secs=float(sys.argv[1]); S={}
for p in sorted((ROOT/'tests/fga_schemas').glob('*.fga')): S['fga/'+p.stem]=p.read_text()
for nm in dir(C):
    v=getattr(C,nm)
    if isinstance(v,dict) and nm.isupper():
        for k,x in v.items():
            if isinstance(x,tuple) and isinstance(x[0],str): S.setdefault('corpus/'+k,x[0])
import re
for f in ('README.md','PYPI_README.md'):
    pass
T=collections.Counter()
for name,text in S.items():
    ast=ok(text)
    if ast is None: T['refused']+=1; continue
    T['schemas']+=1; a,mr,mc=Theirs(ast),Mine(ast,True),Mine(ast)
    f=lambda x:{(k,q) for k in ast for q in x.far(*k)&mr.tainted}
    fa,fr,fc=f(a),f(mr),f(mc); T['author']+=len(fa);T['refined']+=len(fr);T['coarse']+=len(fc); T['schemas cross']+=bool(fr)
    seen=set(); pair=asts(text); sl=slots(ast); r=random.Random(name); t0=time.time(); n=0; big=len(ast)>30
    while time.time()-t0<secs*(6 if big else 1) and fc:
        n+=1; names=['1','2','3'][:r.choice([2,2,3])]
        # aim half of the tuples at the shapes that can move
        keys={k for q in fr for k in q}; hot=[s for s in sl if (s[4],s[3]) in keys or (s[0],s[1]) in keys] or sl
        tu=list(dict.fromkeys(rand_tuple(r,hot if r.random()<.6 else sl,names) for _ in range(r.choice([3,6,12,25]))))
        w=World(pair,tu)
        for (t,p) in {k for k,_ in fc}:
            x,y=w.with_rule(p,t,'1'),w.no_rule(p,t,'1')
            for (k,q) in fc:
                if k!=(t,p): continue
                for on in names:
                    if (q[0],on)==(t,'1') and (q[1]==p or q[1] in mr.up(t,p)): continue
                    T['queries']+=1
                    if x(q[0],on,q[1])!=y(q[0],on,q[1]): seen.add((k,q))
    T['seen']+=len(seen); T['worlds']+=n
    assert seen<=fr,(name,seen-fr)
    if fc or fa: print(f'{name}: keys {len(ast)} far-derived pairs author {len(fa)} refined {len(fr)} coarse {len(fc)} seen {len(seen)}; cross shapes {sorted({k for k,_ in fr})}; author misses {sorted(fr-fa)[:6]}; seen but missed by author {sorted(seen-fa)[:4]}; refined never seen {sorted(fr-seen)[:5]}')
print(dict(T))
