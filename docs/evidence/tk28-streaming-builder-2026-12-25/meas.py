"""meas.py seed|build world f db profile ; before/after chosen by PYTHONPATH"""
import sys,time,resource,os,warnings,gc; warnings.simplefilter('ignore')
from sqlmodel import Session,SQLModel,create_engine,insert,select
from sqlalchemy import text
import benchmarks.atlassian_scale_gen as G
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import save_schema, build_index
import zanzibar.store.models, zanzibar.graphindex.models
mode,w,f,db,prof=sys.argv[1],sys.argv[2],float(sys.argv[3]),sys.argv[4],sys.argv[5]
en=create_engine(db)
if mode=='seed':
    SQLModel.metadata.drop_all(en); SQLModel.metadata.create_all(en)
    kw={} if w=='confluence' else dict(profile=prof)
    rows=list(dict.fromkeys(G.generate(G.make_world(w,f,**kw))))
    with Session(en) as s:
        save_schema(s,'src',G.schema_text(w))
        for i in range(0,len(rows),20000):
            s.execute(insert(RelationTuple),[dict(store_id='src',subject_predicate=a,subject_type=b,subject_name=c,relation=d,object_type=e,object_name=g) for a,b,c,d,e,g in rows[i:i+20000]])
        s.commit()
    print('seeded',w,f,len(rows)); sys.exit()
def pgcpu(s):
    pid=s.connection().connection.driver_connection.info.backend_pid
    x=open(f'/proc/{pid}/stat').read().rsplit(')',1)[1].split(); return (int(x[11])+int(x[12]))/100
with Session(en) as s:
    pg='postgres' in db
    m0=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>>10
    if pg: s0=pgcpu(s)
    t=time.time(); c=time.process_time()
    rep=build_index(s,'src',index_store_id='i')
    t=time.time()-t; c=time.process_time()-c
    sc=pgcpu(s)-s0 if pg else 0
    m=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>>10
    n=s.execute(text("select (select count(*) from zanzibar_edge where store_id='i'),(select count(*) from zanzibar_node where store_id='i'),(select count(*) from zanzibar_residue where store_id='i')")).one()
import zanzibar
print(('BASE' if 'stream-build/base' in zanzibar.__file__ else 'NEW'),w,prof,f,'pg' if pg else 'sqlite',rep.constructor,'pairs',n[0],'nodes',n[1],'residues',n[2],f'wall {t:.1f} cpu {c:.1f} server {sc:.1f} rss_before {m0} peak {m} MB', f'{(c+sc)*1e6/max(1,n[0]):.1f} us/pair',flush=True)
