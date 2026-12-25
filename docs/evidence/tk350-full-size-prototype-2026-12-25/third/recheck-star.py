"""lookups with and without the residue star index, on a store built by the prototype; sizes as argument"""
import sys,os,random,time,warnings; warnings.simplefilter('ignore')
R=os.getcwd(); sys.path[:0]=[R,R+'/tests',R+'/benchmarks']
from sqlalchemy import text
from sqlmodel import Session
from benchmarks import closure_sets as C, closure_sets_scale as Z
src,g,ot,*rels=sys.argv[1:]
e=Z.open_db(g); rs=Z.schema_of(src); s=Session(e); r=random.Random(1); pg='://' in g
us=[x[0] for x in s.execute(text("select name from zanzibar_node where store_id='s' and type='user' and predicate='...' and wildcard='' order by id limit 1000"))]; us=r.sample(us,9)
cur=s.connection().connection.cursor(); srv=lambda: Z.server(cur) if pg else 0
def go(tag):
    W=C.open_sets(s,'s',rs)
    for rel in rels:
        L=[]; ans=[]
        for u in us:
            a=time.process_time(); v=srv(); x,_=W._forward_names('...','user',u,ot,rel); L.append((time.process_time()-a+srv()-v)*1e3); ans.append(len(x))
        print(tag,rel,'answers',sorted(ans)[4],'ms client+server mean',round(sum(L)/9,2),flush=True)
print('residues',s.execute(text('select count(*) from zanzibar_residue')).scalar()); go('with index')
s.execute(text('drop index ix_zanzibar_residue_star')); go('WITHOUT (what create_all leaves on an existing database)'); s.rollback()
