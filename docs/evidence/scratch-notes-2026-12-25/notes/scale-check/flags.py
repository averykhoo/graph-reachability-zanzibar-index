import sys; sys.argv=['h']+sys.argv[1:]
import h
from h import *
from collections import Counter
c=Counter()
def cmp(name,tx,owc,pl):
    A=K.engine(None,'a');B=K.engine(None,'b')
    BS.CHUNK_BITS=random.Random(repr(name)).choice((OUTB,16))
    try:
        rows,n,e,res,ent,ctor=K.shipped(A,tx,owc,pl); K.build_sets(B,tx,owc,rows,edges=True)
        with Session(A) as a, Session(B) as b:
            x=(T._edges_proj(a,'i'),T._nodes_proj(a,'i'),{k:v[:3] for k,v in T._residues_proj(a,'i').items()},rows_state(a,'i')[3])
            y=(T._edges_proj(b,'i'),T._nodes_proj(b,'i'),{k:v[:3] for k,v in T._residues_proj(b,'i').items()},rows_state(b,'i')[3])
        c['pairs']+=len(x[0]); c['derived']+=sum(v[2] for v in x[0].values()); c['refs']+=sum(x[3].values()); c[ctor]+=1; c['facts']+=len(rows)
        for w,p,q in zip(('edges+flag','nodes','residues','refs'),x,y):
            if p!=q: c['DIFF '+w]+=1; print('DIFF',name,w,ctor,list(set(p.items())^set(q.items()))[:3],flush=True)
    except Exception as e: c[type(e).__name__]+=1
    finally: A.dispose();B.dispose()
for sd in range(2000,2120):
    r=random.Random(sd); S=gen_schema(r); P=pool(S); r.shuffle(P); cmp(sd,render(S),frozenset(),P[:r.choice((10,30,60))])
for fam in ('corpora','rand','bsb','rec'):
    for n,tx,owc,rows,pl in K.worlds(fam,300,330): cmp((fam,n),tx,owc,rows)
print(dict(c))
