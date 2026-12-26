"""load.py WORLD DB: copies a bench base from SQLite into PostgreSQL (COPY), ids and sequences too."""
import csv,io,os,sqlite3,sys
sys.path[:0]=['/tmp/claude-0/s/625499367457/scratchpad/wtseam','/tmp/claude-0/s/625499367457/scratchpad/wtseam/src']
sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'); os.environ.setdefault('WORK','/tmp/claude-0/s/625499367457/scratchpad/notes/seam/work')
import bench
from sqlalchemy import Boolean, text
from sqlmodel import SQLModel, create_engine
import zanzibar.store, zanzibar.store.bitmap
world,db=sys.argv[1:3]; u=f"postgresql+psycopg2://postgres@127.0.0.1:{os.environ['PGPORT']}/"
a=create_engine(u+'postgres',isolation_level='AUTOCOMMIT')
with a.connect() as c: c.execute(text(f'drop database if exists {db}')); c.execute(text(f'create database {db}'))
e=create_engine(u+db); SQLModel.metadata.create_all(e); src=sqlite3.connect(f'file:{bench.base_of(world)}?mode=ro',uri=True)
have={r[0] for r in src.execute("select name from sqlite_master where type='table'")}
raw=e.raw_connection(); cur=raw.cursor()
for t in SQLModel.metadata.sorted_tables:
    if t.name not in have: continue
    cols=[r[1] for r in src.execute(f'pragma table_info({t.name})') if r[1] in t.c]; bools=[isinstance(t.c[c].type,Boolean) for c in cols]
    rows=src.execute(f"select {','.join(cols)} from {t.name}"); n=0
    while chunk:=rows.fetchmany(50000):
        f=io.StringIO(); w=csv.writer(f)
        for r in chunk: w.writerow(['\\N' if v is None else (bool(v) if b else v) for v,b in zip(r,bools)])
        f.seek(0); cur.copy_expert(f"copy {t.name} ({','.join(cols)}) from stdin with (format csv, null '\\N')",f); n+=len(chunk)
    if 'id' in cols and t.c.id.autoincrement and str(t.c.id.type).startswith(('INT','BIG')): cur.execute(f"select setval(pg_get_serial_sequence('{t.name}','id'),(select coalesce(max(id),1) from {t.name}))")
    print(t.name,n)
raw.commit(); raw.close()
with a.execution_options().connect() as c: pass
e2=create_engine(u+db,isolation_level='AUTOCOMMIT')
with e2.connect() as c: c.execute(text('vacuum analyze'))
