import sqlite3, duckdb, pyarrow as pa, os, json
from pathlib import Path
from benchmarks import atlassian_scale_gen as g
W=Path('/var/tmp/duckw')
w=g.make_world('jira',0.05,seed=1,profile='scoped',n_users=10000); T=list(g.generate(w)); print(len(T), w.counts)
cols=['sp','st','sn','rel','ot','o']
f=W/'tup.duckdb'; f.unlink(missing_ok=True); c=duckdb.connect(str(f),config=dict(threads=1,memory_limit='2GB'))
src=pa.table({n:[t[i] for t in T] for i,n in enumerate(cols)})
c.execute('create table tuple as select row_number() over () id,* from src'); c.execute("create table log as select row_number() over () id,'add' op,* from src"); c.execute('checkpoint'); print('duckdb tuples+log',f.stat().st_size)
c.execute('create unique index u on tuple(ot,o,rel,st,sn,sp)'); c.execute('checkpoint'); print('duckdb with unique index',f.stat().st_size)
import clickhouse_connect as cc
h=cc.get_client(host='127.0.0.1',port=55941)
for t,o in (('tup','ot,rel,o,st,sn,sp'),('tlog','id')):
    h.command(f'drop table if exists {t}'); h.command(f'create table {t} (id UInt64, '+', '.join(f'{x} {"String" if x in ("sn","o") else "LowCardinality(String)"}' for x in cols)+f') engine=MergeTree order by ({o})')
    h.insert(t,[(i,*x) for i,x in enumerate(T)],column_names=['id']+cols); h.command(f'optimize table {t} final')
print('clickhouse',h.query("select table,sum(bytes_on_disk) from system.parts where active and table in ('tup','tlog') group by table").result_rows)
from benchmarks.atlassian_scale_bench import make_engine, seed
p=W/'tup.sqlite'; p.unlink(missing_ok=True); e=make_engine(p); seed(e,'src',g.schema_text('jira'),T); e.dispose()
k=sqlite3.connect(p); print('sqlite',k.execute("select name,sum(pgsize) from dbstat group by 1 order by 2 desc limit 6").fetchall())
