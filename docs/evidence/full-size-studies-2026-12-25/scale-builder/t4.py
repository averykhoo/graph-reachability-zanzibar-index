"""At any size: take N random objects of the finished block file, build only what they depend on with the SHIPPED builder,
and compare every row, count, flag and residue that ends at them."""
import sqlite3, sys, random, collections, zlib, json
from cmpx import *; import reader; from sb import Builder
import atlassian_scale_gen as G
world,src,out,N,seed=sys.argv[1],sys.argv[2],sys.argv[3],int(sys.argv[4]),int(sys.argv[5])
class Null:                      # only the numbering is needed, not a second build
    pass
db=sqlite3.connect(src); rows=db.execute('select sp,st,sn,rel,ot,onm from t order by id')
rs=parse_openfga_schema(G.schema_text(world)); b=Builder(rs,rs.schema_info,None); b.load(rows); b.plan(); b.inst_types=set(); b.layout()
ty={'jira':('ticket',),'confluence':('page','blogpost')}[world]
ents=[e for e in range(len(b.names)) if b.tname[b.etype[e]] in ty]
r=random.Random(seed); pick=r.sample(ents,N)
f_r,f_s,f_o=b.f; need=set(pick); todo=list(pick); fi=[]
while todo:
    e=todo.pop()
    for j in range(b.fstart[e],b.fstart[e+1]):
        i=b.fidx[j]; fi.append(i); s=f_s[i]
        if s>=0 and s not in need: need.add(s); todo.append(s)
def raw(i):
    k=b.rlist[f_r[i]][0]
    return (k[0],k[1],'*' if k[2] else b.names[f_s[i]],k[3],k[4],b.names[f_o[i]])
sub=[raw(i) for i in sorted(fi)]
us=sorted({x[2] for x in sub if x[1]=='user' and x[2]!='*'}); KU=set(r.sample(us,min(int(sys.argv[6]),len(us)))) if len(sys.argv)>6 else set(us)
sub=[x for x in sub if x[1]!='user' or x[2]=='*' or x[2] in KU]      # answers are per person, so other people can be left out
ok=lambda k: k[1]!='user' or k[2]=='*' or k[2] in KU
print('facts in the sample closure',len(sub),'people',len(KU),flush=True)
rows,n,e,res,c=shipped(G.schema_text(world),frozenset(),sub,True,False)
names={(b.tname[b.etype[x]],b.names[x]) for x in pick}
want={k:v for k,v in e.items() if (k[1][1],k[1][2]) in names}
wres={k:(v[0],v[1],v[2]) for k,v in res.items() if (k[1],k[2]) in names}
o=sqlite3.connect(out); got={}; gres={}
ids={b.base[f]+b.ordinal[x] for x in pick for f in b.base if f[0]==b.tname[b.etype[x]]}
blocks=collections.defaultdict(set)
for i in ids: blocks[i>>12].add(i)
K={}
def key(i):
    if i not in K: K[i]=b.key_of(i)
    return K[i]
fw=0
for k,s in blocks.items():
    z=o.execute('select body from rev where block=?',(k,)).fetchone()
    if z:
        ee=reader.edges_into(b,k,z[0],s)
        for (a,x),v in ee.items():
            if x in s: got[(key(a),key(x))]=v
    z=o.execute('select body from res where block=?',(k,)).fetchone()
    if z:
        t,ix=json.loads(zlib.decompress(z[0]))
        for lo,i in ix:
            x=(k<<12)|lo
            if x in s: w,ne,u=t[i]; gres[key(x)]=(frozenset((key(q)[1],key(q)[0]) for q in w),frozenset(map(key,ne)),frozenset(map(key,u)))
# the forward direction, for every subject that occurs
inv={v:k for k,v in K.items()}; bad=0; subj={k[0] for k in want}|{key(i) for i in range(1,b.WSPAN)}
chk=collections.defaultdict(set)
for (a,x) in got: chk[inv[a]].add(inv[x])
I=reader.BitMap(ids); have=collections.defaultdict(set); cs={i>>16 for i in ids}
for x,c_,z in o.execute('select subject,chunk,objs from fwd'):
    if c_ in cs:
        m=reader.BitMap.deserialize(z)&I
        if m: have[x].update(m)
fw=len(have); bad=sum(have.get(x,set())!=chk.get(x,set()) for x in set(have)|set(chk))
got={k:v for k,v in got.items() if ok(k[0])}; gres={k:(w,frozenset(x for x in n_ if ok(x)),u) for k,(w,n_,u) in gres.items()}
print('objects',N,'constructor',c,'pairs',len(want),'equal',want==got,'residues',len(wres),'equal',wres==gres,'forward subjects',fw,'wrong',bad)
