"""ONE fixed edge: a group of 300 people joins a group that leads to 200 docs (region 60,500: over the default bound of 50,000, under the default limit of 100,000).
Only unrelated pairs (other people x other docs) grow. Versions: shipped, prototype, prototype with no cutting."""
import sys,os,time,warnings; warnings.simplefilter('ignore')
import seam, glue; glue.install()
from tests import cascade_world as W; from sqlalchemy import event,text,insert
from sqlmodel import SQLModel,create_engine
from zanzibar.graphindex.models import Node,Edge
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]\ntype doc\n  relations\n    define e: [user, group#member]\n'
dsn=os.environ.get('DSN'); AN=os.environ.get('ANALYZE','1')=='1'
for n in map(int,sys.argv[1:]):
    if dsn: eng=create_engine(dsn); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
    else: eng=W._memory_engine(None)
    w=W.World(eng,S,paranoia='off'); s=w.session
    glue.write(w.widx,w.proc,w.rs,[('add',W.bare(f'm{i}','member','group:g')) for i in range(300)]+[('add',('member','group','h','e','doc',f'd{i}')) for i in range(200)]); s.commit()
    c=s.connection(); T=Node.__table__
    for t,p,k in (('user','...',n//500),('doc','e',500)):
        if n: c.execute(insert(T),[dict(store_id='g',predicate=p,type=t,name=f'x{i}',wildcard='',implicit=True,reference_count=500 if t=='user' else n//500) for i in range(k)])
    if n: c.execute(text("insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'g',u.id,d.id,1,1,false from zanzibar_node u, zanzibar_node d where u.type='user' and u.name like 'x%' and d.type='doc' and d.name like 'x%'"))
    s.commit()
    if AN:
        if dsn:
            with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as k: k.execute(text('vacuum analyze'))
        else: s.execute(text('analyze')); s.commit()
    pid=s.connection().connection.driver_connection.get_backend_pid() if dsn else None; s.commit()
    def cpu():
        t=time.process_time()
        if dsn: t+=int(open(f'/proc/{pid}/schedstat').read().split()[0])/1e9
        return t
    pt=[0,0]; rp=seam.Rows.page
    def page(self,*a): t=cpu(); r=rp(self,*a); pt[0]+=cpu()-t; pt[1]+=1; return r
    seam.Rows.page=page; one=('member','group','g','member','group','h')
    for how,b,p in (('shipped',50000,True),('prototype',50000,False),('prototype, no cutting',10**9,False)):
        if p and os.environ.get('NOSHIP'): continue
        seam.BOUND=b; w.widx.idx._plain=p; r=[]
        for k in range(2):
            for op in ('add','remove'):
                s.expunge_all(); pt[:]=[0,0]; seam.STAT.clear(); t=cpu(); (w.run((op,one)) if p else (glue.write(w.widx,w.proc,w.rs,[(op,one)]),s.commit())); x=f'{op} {cpu()-t:.2f} s'+('' if p else f' (of it page() {pt[0]:.3f} s in {pt[1]} calls, {seam.STAT["ex"]} statements)')
                if k or p: r.append(x)
            if p: break
        print('pg' if dsn else 'sqlite','analyze' if AN else 'no analyze',f'{n} unrelated pairs',how,*r,sep=' | ',flush=True)
    seam.BOUND=50000; seam.Rows.page=rp
    if n==int(sys.argv[-1]):
        g=s.execute(text("select id from zanzibar_node where type='group' and name='g'")).scalar()
        for r in s.connection().exec_driver_sql(('explain (analyze,buffers,costs off) ' if dsn else 'explain query plan ')+f"SELECT subject_id, indirect_edge_count FROM zanzibar_edge WHERE store_id='g' AND object_id={g} AND subject_id > -1 ORDER BY subject_id LIMIT 300"): print(tuple(r))
    w.close(); eng.dispose()
