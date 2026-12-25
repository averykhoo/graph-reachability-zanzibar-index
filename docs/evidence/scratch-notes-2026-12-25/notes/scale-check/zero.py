import sys,os,random,time,warnings; warnings.simplefilter('ignore')
R=os.getcwd(); sys.path[:0]=[R,R+'/tests',R+'/benchmarks']
from sqlalchemy import text
from sqlmodel import Session
from benchmarks import closure_sets as C, closure_sets_scale as Z
src,g=sys.argv[1:3]; e=Z.open_db(g); rs=Z.schema_of(src); s=Session(e); W=C.open_sets(s,'s',rs); r=random.Random(1)
us=[x[0] for x in s.execute(text("select name from zanzibar_node where store_id='s' and type='user' and predicate='...' and wildcard='' order by id limit 1000"))]; us=r.sample(us,15)
ot=sys.argv[3]
for t,rel in sorted(W._declared_keys()):
    if t!=ot: continue
    L=[]
    for u in us:
        a=time.process_time(); x,ev=W._forward_names('...','user',u,t,rel); L.append(((time.process_time()-a)*1e3,len(x)))
    L.sort(); print(t,rel,'median ms %.2f answers %d; fewest answers %d'%(*L[7],min(x[1] for x in L)),flush=True)
print('rows of reach_out per person',s.execute(text("select avg(c) from (select count(*) c from zanzibar_reach_out o join zanzibar_node n on n.id=o.subject_id where n.type='user' and n.predicate='...' and n.wildcard='' group by subject_id)")).scalar())
