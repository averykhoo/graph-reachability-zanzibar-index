"""upgrade on odd stores"""
from common import *
from sqlalchemy.exc import *
import psycopg2
from zanzibar.store import rebuild_index
from tests.test_tk353_edge_foreign_keys import history,SCHEMA
from tests.test_postgres_ha import _table_form
fk=lambda e:[x for x in _table_form(e) if 'zanzibar_node(' in x or 'node_store_id' in x]
e=pg('d')
# 1 cross-store edge in an old database
old(e)
with Session(e) as s:
    history(s); st=Store(s,'h',schema=SCHEMA); st.add_tuple('user:u1','viewer','doc:d9')
    a=s.exec(text("select id from zanzibar_node where store_id='g' limit 1")).one()[0]; b=s.exec(text("select id from zanzibar_node where store_id='h' limit 1")).one()[0]
    s.exec(text(f"insert into zanzibar_edge(store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived) values('g',{a},{b},0,1,false)")); s.commit()
bf=_table_form(e)
try: up(e); print('1 upgraded?!')
except Exception as x: print('1 refused:',str(x).replace('\n',' | ')[:260])
print('  unchanged',_table_form(e)==bf)
with Session(e) as s:
    try: rebuild_index(s,'g'); s.commit(); up(e); print('  after rebuild_index(g) upgraded', fk(e))
    except Exception as x: print('  rebuild failed',type(x).__name__,str(x)[:300])
# 2 other schema via search_path
with e.begin() as c: c.execute(text('drop schema if exists app cascade; create schema app'))
e2=create_engine(U+'d?options=-csearch_path%3Dapp',isolation_level='READ COMMITTED')
from tests.test_tk353_edge_foreign_keys import make_0_1_tables
SQLModel.metadata.create_all(e2); make_0_1_tables(e2)
with Session(e2) as s: history(s)
up(e2);up(e2); print('2 schema app',fk(e2))
# 3 half upgraded by hand: only one new key, plus old
old(e)
with e.begin() as c: c.execute(text('create unique index ix_zanzibar_node_store_id_id on zanzibar_node(store_id,id); alter table zanzibar_edge add constraint zanzibar_edge_store_object_fkey foreign key (store_id,object_id) references zanzibar_node(store_id,id)'))
up(e); print('3 partial',fk(e))
# 4 fresh new: no-op; lock on live fresh ok
fresh(e); f=_table_form(e); up(e); print('4 noop on new',f==_table_form(e))
# 5 two stores, old form renamed keys (naming convention)
old(e)
with e.begin() as c: c.execute(text('alter table zanzibar_edge rename constraint zanzibar_edge_subject_id_fkey to "fk Odd"'))
up(e); print('5 renamed',f==_table_form(e))
