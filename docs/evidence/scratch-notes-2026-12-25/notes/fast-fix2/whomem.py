import os,sys,time,tracemalloc
import seam; from sqlmodel import SQLModel,create_engine; from sqlalchemy import text; from tests import cascade_world as W
dsn=os.environ.get('DSN'); n=300000
eng=create_engine(dsn) if dsn else W._memory_engine(None)
SQLModel.metadata.drop_all(eng) if dsn else None; SQLModel.metadata.create_all(eng)
w=W.World(eng,'model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\n',paranoia='off'); s=w.session
s.execute(text("insert into zanzibar_node(id,store_id,predicate,type,name,wildcard,implicit,reference_count) values (1,'g','member','group','g','',true,1)"))
gen='generate_series(2,:n) i(i)' if dsn else '(with recursive c(i) as (select 2 union all select i+1 from c where i<:n) select i from c) i'
s.execute(text(f"insert into zanzibar_node(id,store_id,predicate,type,name,wildcard,implicit,reference_count) select i,'g','...','user','p'||i,'',true,1 from {gen}"),dict(n=n))
s.execute(text("insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'g',id,1,1,1,false from zanzibar_node where id>1")); s.commit()
r=seam.Rows(s.connection(),'g')
for f in ('who','into'):
    arg=1 if f=='who' else [1]; rss=lambda: int(open('/proc/self/statm').read().split()[1])*4096/1e6
    a=rss(); t=time.process_time(); x=getattr(r,f)(arg); t=time.process_time()-t; b=rss(); del x; tracemalloc.start(); x=getattr(r,f)(arg); m=tracemalloc.get_traced_memory(); tracemalloc.stop(); print('pg' if dsn else 'sqlite',n-1,f,'client ms',round(t*1e3),'RSS +MB',round(b-a,1),'traced kept/peak MB',round(m[0]/1e6,1),round(m[1]/1e6,1)); del x
