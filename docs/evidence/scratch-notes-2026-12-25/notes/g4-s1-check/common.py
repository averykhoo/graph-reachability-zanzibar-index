import re,sys,random,warnings; warnings.simplefilter('ignore')
from pathlib import Path
from sqlmodel import SQLModel,Session,create_engine,text
from sqlalchemy import event
import zanzibar; from zanzibar.store import Store
W=Path('/tmp/claude-0/s/625499367457/scratchpad/g4s1chk')
SQL=re.findall(r'```postgresql\n(.*?)```',(W/'userdocs/how-to/postgresql.md').read_text(),re.S)[0]
U='postgresql+psycopg2://postgres@127.0.0.1:56416/'
def pg(db,**k): return create_engine(U+db,isolation_level='READ COMMITTED',**k)
def fresh(e):
    with e.begin() as c: c.execute(text('drop schema public cascade; create schema public'))
    SQLModel.metadata.create_all(e)
def old(e):
    from tests.test_tk353_edge_foreign_keys import make_0_1_tables; fresh(e); make_0_1_tables(e)
def up(e):
    r=e.raw_connection(); r.driver_connection.autocommit=True; c=r.cursor()
    try: c.execute(SQL)
    finally: c.execute('rollback'); r.driver_connection.autocommit=False; r.close()
