"""checks and lookups on one built Confluence / Jira world: rows as shipped, and by reference. statements and CPU."""
import sys,os,time,warnings,statistics; warnings.simplefilter('ignore')
EV='/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[EV]
import bench; from sqlalchemy import text
world=sys.argv[1]; W=bench.H/'w'; path=W/f'rd-{world}{bench.FORM}.sqlite'
from benchmarks.atlassian_scale_bench import seed
from sqlmodel import Session,create_engine; from zanzibar.store import build_index
from zanzibar.store.schema_io import open_graph_index
import shutil
if not path.exists():
    src=bench.base_of(world,''); shutil.copyfile(src,path); e=create_engine(f'sqlite:///{path}')
    if bench.FORM:
        from zanzibar.store import rebuild_index
        import inspect
        import sqlite3; c=sqlite3.connect(path)
        c.close()
        import subprocess; subprocess.run([sys.executable,EV+'/upgrade_by_reference.py',f'sqlite:///{path}',world],check=True,env={**os.environ})
e=create_engine(f'sqlite:///{path}'); s=Session(e); w,_=open_graph_index(s,'gidx',ruleset=bench.rules_of(world)); n=[0]
from sqlalchemy import event; event.listen(e,'before_cursor_execute',lambda *a: n.__setitem__(0,n[0]+1))
obj=('page','P5','can_view') if world=='conf' else None
if world!='conf':
    q=s.execute(text("select predicate,type,name from zanzibar_node where type like '%issue%' or type like '%ticket%'")).all(); pr=sorted({(a,b) for a,b,_ in q}); print(bench.FORM or 'rows',pr[:40] if len(sys.argv)>2 else '')
    t=q[0][1]; nm=sorted({c for _,_,c in q if c!='*'})[7]
    rel=[r for (ty,r) in bench.rules_of(world).compiled.plans if ty==t]; obj=(t,nm,None)
rels=[r for (ty,r) in bench.rules_of(world).compiled.plans if ty==obj[0]]
u='u5'
def m(name,f):
    f(); xs=[]
    for _ in range(9):
        s.expire_all(); n[0]=0; t=time.process_time(); r=f(); xs.append(time.process_time()-t)
    print(world,bench.FORM or 'as shipped',name,'statements',n[0],'CPU ms',round(min(xs)*1e3,2),'result',r,flush=True)
z=lambda r:(len(r.node_ids),len(r.excluded_node_ids))
for r in rels[:int(os.environ.get("RELS",4))]:
    m(f'check {r}',lambda:w.check('...','user',u,r,obj[0],obj[1])); m(f'who has {r}',lambda:z(w.lookup_reverse(r,obj[0],obj[1])))
m('all of a person',lambda:z(w.lookup('...','user',u)))
