"""lookups whose answer is small, at two sizes: does the cost follow the answer or the site?"""
import sys,os,random,time,warnings,collections; warnings.simplefilter('ignore')
R=os.getcwd(); sys.path[:0]=[R,R+'/tests',R+'/benchmarks']
from sqlalchemy import text
from sqlmodel import Session
from benchmarks import closure_sets as C, closure_sets_scale as Z
from zanzibar.store.bitmap import BitmapStore
src,g,ot,*rels=sys.argv[1:]
e=Z.open_db(g); rs=Z.schema_of(src); s=Session(e); W=C.open_sets(s,'s',rs); bs=BitmapStore(Session(Z.open_db(src)),'s'); r=random.Random(1)
us=[x[0] for x in s.execute(text("select name from zanzibar_node where store_id='s' and type='user' and predicate='...' and wildcard='' order by id limit 1000"))]; us=r.sample(us,15)
for rel in rels:
    t_,rel=rel.split('#') if '#' in rel else (ot,rel); n=[];c=[]; bad=0
    for u in us+['ghost']:
        a=time.process_time(); x,ev=W._forward_names('...','user',u,t_,rel); c.append((time.process_time()-a)*1e3); n.append(len(x)); w={m for _,m,_ in bs.result_keys(bs.lookup('...','user',u,object_type=t_,relation=rel))}; bad+=(w!=x)
    print(t_,rel,'answers median/max',sorted(n)[len(n)//2],max(n),'ms median/max',round(sorted(c)[len(c)//2],2),round(max(c),2),'different',bad,flush=True)
print('residues with a star',s.execute(text("select relation,count(*) from zanzibar_residue where stars<>'[]' group by relation")).all())
