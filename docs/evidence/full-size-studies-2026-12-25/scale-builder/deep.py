"""Search page graphs whose component needs many rounds, then compare just those with the shipped load; with and without the loop."""
import random,sys
from cmpx import *; import sb, test_hypothesis as H
def world(r):
    text=H._rec_schema('and',False,False,False,False,True)[0]; n=14; ds=[f'd{i}' for i in range(n)]
    p=[('...','doc',r.choice(ds),'parent','doc',d) for d in ds for _ in range(r.choice((1,2,2,3)))]
    p+=[('...','user',u,'ok','doc',d) for u in('u1','u2') for d in ds if r.random()<.9]+[('...','user',f'u{j}','entry','doc',r.choice(ds)) for j in(1,2)]
    p=[x for x in dict.fromkeys(p) if x[2]!=x[5]]; r.shuffle(p); return text,p
best=[]
for s in range(4000):
    t,p=world(random.Random(s)); rs=parse_openfga_schema(t); b=Builder(rs,rs.schema_info,Collect()).build(p)
    if b.st['fixpoints']==1: best.append((b.st['fixpoint_rounds'],s))
best.sort(reverse=True); print('rounds',[x[0] for x in best[:8]],len(best)); src=open(sb.__file__).read()
for k,s in best[:12]:
    t,p=world(random.Random(s)); print(k,s,compare(t,frozenset(),p)[0] or 'equal',end=' | ')
    ns={}; m=type(sb)('x'); exec(compile(src.replace("if not ch: break","break"),'x','exec'),m.__dict__)
    rs=parse_openfga_schema(t); a=Collect(); Builder(rs,rs.schema_info,a).build(p); q=Collect(); m.Builder(rs,rs.schema_info,q).build(p); print('one round only: edges', 'same' if a.edges_==q.edges_ else 'DIFFER')
