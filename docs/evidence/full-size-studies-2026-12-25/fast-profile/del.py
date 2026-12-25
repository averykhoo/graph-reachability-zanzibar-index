import psycopg2, fp
for db in ('t1000i','z1000if','z1000ic'):
    c=psycopg2.connect(f'host=127.0.0.1 port=56011 user=postgres dbname={db}'); k=c.cursor(); pid=c.get_backend_pid()
    cy="insert into zanzibar_node(store_id,predicate,type,name,wildcard,implicit,reference_count) select 'gidx','zz','ticket','n'||i,'',true,0 from generate_series(1,21) i returning id"
    k.execute(cy); ids=[x[0] for x in k.fetchall()]
    a=fp.backend(pid); k.execute('delete from zanzibar_node where id = any(%s)',(ids,)); print(db,'delete 21 nodes',round((fp.backend(pid)-a)*1e3,1),'ms server'); 
    k.execute(cy); ids=[x[0] for x in k.fetchall()]; k.execute("select id from zanzibar_node order by id limit 4000"); s=[x[0] for x in k.fetchall()]
    a=fp.backend(pid); k.execute("insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'gidx',s,%s,0,1,false from unnest(%s) s",(ids[0],s)); print(db,'insert 4000 edges',round((fp.backend(pid)-a)*1e3,1)); k.execute('set constraints all immediate'); c.rollback()
