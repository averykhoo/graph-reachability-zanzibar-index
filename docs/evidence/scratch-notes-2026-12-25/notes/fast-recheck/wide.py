"""one group of N people granted on one doc (region N): the default bound, and no cutting at all. Members are inserted directly as rows."""
import sys,os,time,warnings; warnings.simplefilter('ignore')
import seam, glue; glue.install()
from tests import cascade_world as W; from sqlalchemy import event,text,insert
from sqlmodel import SQLModel,create_engine
from zanzibar.graphindex.models import Node,Edge,DeltaOutbox
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define e: [group#member]\n'
dsn=os.environ.get('DSN')
for n in map(int,sys.argv[1:]):
    if dsn: eng=create_engine(dsn); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
    else: eng=W._memory_engine(None)
    w=W.World(eng,S,paranoia='off'); w.widx.idx.max_closure_fanout=0
    glue.write(w.widx,w.proc,w.rs,[('add',W.bare('u','member','group:g'))]); w.session.commit(); s=w.session
    c=s.connection(); g=c.execute(text("select id from zanzibar_node where type='group'")).scalar()
    c.execute(insert(Node.__table__),[dict(store_id='g',predicate='...',type='user',name=f'p{i}',wildcard='',implicit=True,reference_count=1) for i in range(n)])
    ids=[r[0] for r in c.execute(text("select id from zanzibar_node where name like 'p%'"))]
    c.execute(insert(Edge.__table__),[dict(store_id='g',subject_id=i,object_id=g,direct_edge_count=1,indirect_edge_count=1,derived=False) for i in ids]); c.execute(text('update zanzibar_node set reference_count=reference_count+:n where id=:g'),dict(n=n,g=g)); s.commit()
    if dsn:
        with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as k: k.execute(text('vacuum analyze'))
    else: s.execute(text('analyze')); s.commit()
    one=('member','group','g','e','doc','d')
    if n==int(sys.argv[1]):
        cc=s.connection(); lit=f"SELECT subject_id, indirect_edge_count FROM zanzibar_edge WHERE store_id='g' AND object_id={g} AND subject_id > -1 ORDER BY subject_id LIMIT 300"
        print(*(tuple(r) for r in cc.exec_driver_sql(('explain (analyze,buffers,costs off) ' if dsn else 'explain query plan ')+lit)),sep='\n'); s.rollback()
    def cpu():
        t=time.process_time()
        if dsn: t+=int(open(f'/proc/{pid}/schedstat').read().split()[0])/1e9
        return t
    pid=s.connection().connection.driver_connection.get_backend_pid() if dsn else None; s.commit()
    pt=[0,0]; rp=seam.Rows.page
    def page(self,*a): t=cpu(); r=rp(self,*a); pt[0]+=cpu()-t; pt[1]+=1; return r
    seam.Rows.page=page
    for how,b in (('bound 50,000 (default)',50_000),('no cutting',10**9)):
        seam.BOUND=b; res=[]
        for op in ('add','remove'):
            s.expunge_all(); pt[:]=[0,0]; seam.STAT.clear(); t=cpu(); glue.write(w.widx,w.proc,w.rs,[(op,one)]); s.commit(); res.append(f'{op} CPU s {cpu()-t:.2f} (pages {pt[1]}, {pt[0]:.2f} s) statements {seam.STAT["ex"]}')
        print('sqlite' if not dsn else 'pg',n,'people',how,*res,sep=' | ',flush=True)
    seam.BOUND=50_000
    if n==int(sys.argv[1]):
        t=cpu(); w.run(('add',one)) if False else None
    seam.Rows.page=rp; w.close(); eng.dispose()
