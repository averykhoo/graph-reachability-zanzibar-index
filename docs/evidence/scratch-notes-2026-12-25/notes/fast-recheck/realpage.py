"""read one side of one group (its people) in stretches as wide() does, on the real Jira stores; same thing by into()"""
import sys,os,time,warnings; warnings.simplefilter('ignore'); w=sys.argv[1]; db=sys.argv[2]; sys.argv=['b']
import bench,seam; from sqlalchemy import create_engine,text
url=f'sqlite:///file:{bench.base_of(w,"")}?mode=ro&uri=true' if db=='sqlite' else bench.PGU+db
e=create_engine(url); c=e.connect()
if db!='sqlite': c.execute(text('set jit=off'))
pid=c.connection.driver_connection.get_backend_pid() if db!='sqlite' else None
cpu=lambda: time.process_time()+(int(open(f'/proc/{pid}/schedstat').read().split()[0])/1e9 if pid else 0)
tot=c.execute(text("select count(*) from zanzibar_edge where store_id='gidx'")).scalar()
k,n=c.execute(text("select e.object_id,count(*) c from zanzibar_edge e join zanzibar_node n on n.id=e.object_id where e.store_id='gidx' and n.type like '%group%' and n.predicate='member' group by e.object_id having count(*) between 50 and 299 order by c desc limit 1")).one()
r=seam.Rows(c,'gidx'); r.into([k])
for _ in range(2):
    t=cpu(); after=-1; m=calls=0
    while True:
        g=r.page(k,0,after,300); m+=len(g); calls+=1
        if len(g)<300: break
        after=g[-1][0]
    t1=cpu()-t; t=cpu(); x=len(r.into([k])); t2=cpu()-t
print(w,db,'edges in store',tot,'people of the group',n,'| page():',calls,'calls',m,'rows',round(t1*1e3,1),'ms | into():',x,'rows',round(t2*1e3,2),'ms')
print(*(tuple(q)[-1] for q in c.exec_driver_sql(('explain (analyze,costs off) ' if pid else 'explain query plan ')+f"SELECT subject_id, indirect_edge_count FROM zanzibar_edge WHERE store_id='gidx' AND object_id={k} AND subject_id > -1 ORDER BY subject_id LIMIT 300")),sep='\n')
