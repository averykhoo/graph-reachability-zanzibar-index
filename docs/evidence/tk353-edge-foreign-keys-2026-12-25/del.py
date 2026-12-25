"""Server CPU of the statements alone, 1,000 issues: 21 nodes deleted, 4,000 edges inserted and their keys checked. Rolled back."""
import statistics, psycopg2
from pathlib import Path
backend = lambda p: int(Path(f'/proc/{p}/schedstat').read_text().split()[0]) / 1e6
MK = "insert into zanzibar_node(store_id,predicate,type,name,wildcard,implicit,reference_count) select 'gidx','zz','ticket','n'||i,'',true,0 from generate_series(1,21) i returning id"
for db in ('o1000i', 'n1000i', 'n1000i', 'o1000i', 'o1000i', 'n1000i'):
    c = psycopg2.connect(f'host=127.0.0.1 port=56411 user=postgres dbname={db}'); k = c.cursor(); p = c.get_backend_pid(); d = []; e = []
    for _ in range(5):
        k.execute(MK); ids = [x[0] for x in k.fetchall()]; a = backend(p); k.execute('delete from zanzibar_node where id = any(%s)', (ids,)); d.append(backend(p) - a)
        k.execute(MK); ids = [x[0] for x in k.fetchall()]; k.execute('select id from zanzibar_node order by id limit 4000'); s = [x[0] for x in k.fetchall()]; a = backend(p)
        k.execute("insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) select 'gidx',s,%s,0,1,false from unnest(%s) s", (ids[0], s)); e.append(backend(p) - a); c.rollback()
    print(db, f'delete 21 nodes {statistics.median(d):.1f} ms; insert 4000 edges {statistics.median(e):.1f} ms')
