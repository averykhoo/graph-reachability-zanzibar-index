"""CPU milliseconds and statements of a few writes, do and undo. Run in the old and the new tree,
in turns:

    PYTHONPATH=<tree>:<tree>/src python timing.py

With ``ZANZIBAR_TEST_DSN`` set it uses that server (and WIPES it), else an SQLite file. The CPU
is this process's only; the server's is not counted.
"""
import os
import statistics
import tempfile
import time
import warnings

from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.store import Store

warnings.filterwarnings('ignore')
SCHEMA = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define blocked: [user]
    define granted: [group#member]
    define viewer: granted but not blocked
    define reader: [user, group#member]
'''
PEOPLE, DOCS, ROUNDS = 300, 100, 9

engine = create_engine(os.environ.get('ZANZIBAR_TEST_DSN')
                       or f'sqlite:///{tempfile.mkdtemp()}/t.db')
SQLModel.metadata.drop_all(engine)
SQLModel.metadata.create_all(engine)
session = Session(engine)
store = Store(session, 's', schema=SCHEMA, paranoia='off')
for i in range(DOCS):
    store.add_tuple('member', 'group', 'g', 'reader', 'doc', f'd{i}')
for i in range(PEOPLE):
    store.add_tuple('...', 'user', f'u{i}', 'member', 'group', 'h')
    store.add_tuple('...', 'user', f'u{i}', 'member', 'group', 'g')
session.commit()

statements = [0]


@event.listens_for(engine, 'before_cursor_execute')
def _count(*args):
    statements[0] += 1


CASES = {
    'a person joins a group on 100 documents': ('...', 'user', 'new', 'member', 'group', 'g'),
    '300 people get one document': ('member', 'group', 'h', 'reader', 'doc', 'd0'),
    '300 people get one derived relation': ('member', 'group', 'h', 'granted', 'doc', 'd0'),
    'one person is blocked': ('...', 'user', 'u0', 'blocked', 'doc', 'd0'),
}
for name, raw in CASES.items():
    spent = {'do': [], 'undo': []}
    seen = {}
    for _ in range(ROUNDS):
        for way, write in (('do', store.add_tuple), ('undo', store.remove_tuple)):
            statements[0] = 0
            start = time.process_time()
            write(*raw)
            session.commit()
            spent[way].append((time.process_time() - start) * 1000)
            seen[way] = statements[0]
    print(f'{name}: ' + ', '.join(
        f'{way} {statistics.median(ms):.1f} ms {seen[way]} statements'
        for way, ms in spent.items()))
