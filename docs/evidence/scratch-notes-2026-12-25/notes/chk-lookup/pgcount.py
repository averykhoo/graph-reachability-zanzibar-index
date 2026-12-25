"""copy the Confluence site into my PostgreSQL, then measure.py counts it there"""
import sys; from sqlalchemy import create_engine, MetaData, select, insert, text
src=create_engine('sqlite:///file:/tmp/claude-0/s/625499367457/scratchpad/notes/one-pass/w/conf-300-40.sqlite?mode=ro&uri=true')
dst=create_engine(sys.argv[1])
from sqlmodel import SQLModel; import zanzibar.store.models, zanzibar.setengine.models, zanzibar.graphindex.models
with dst.begin() as c: c.exec_driver_sql('drop schema public cascade; create schema public')
SQLModel.metadata.create_all(dst)
m=MetaData(); m.reflect(src)
with src.connect() as a, dst.begin() as b:
    for t in SQLModel.metadata.sorted_tables:
        if t.name not in m.tables: continue
        cols=[c.name for c in t.columns if c.name in m.tables[t.name].c]
        rows=[dict(r._mapping) for r in a.execute(select(*[t.c[x] for x in cols]))]
        for i in range(0,len(rows),5000): b.execute(insert(t),rows[i:i+5000])
with dst.begin() as c: c.exec_driver_sql('analyze')
