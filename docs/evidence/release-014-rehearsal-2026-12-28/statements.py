"""SQL statements one read sends, after a first read of the same kind (``python -I``)."""
import os
import tempfile
import warnings

warnings.simplefilter('ignore')

import zanzibar
from sqlalchemy import event
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store

SCHEMA = """
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define blocked: [user]
    define viewer: [user, group#member]
    define can_view: viewer but not blocked
"""
engine = create_engine(f'sqlite:///{tempfile.mkdtemp()}/s.db')
SQLModel.metadata.create_all(engine)
with Session(engine) as s:
    store = Store(s, 'my-app', schema=SCHEMA)
    store.add_tuple('user:alice', 'member', 'group:eng')
    store.add_tuple('group:eng#member', 'viewer', 'doc:1')
READS = {
    'check, plain': lambda st: st.check('user:alice', 'viewer', 'doc:1'),
    'check, but not': lambda st: st.check('user:alice', 'can_view', 'doc:1'),
    'lookup of a user': lambda st: st.lookup('user:alice'),
    'lookup of a group': lambda st: st.lookup('group:eng#member'),
    'lookup_reverse': lambda st: st.lookup_reverse('viewer', 'doc:1'),
}
for sync in (True, False):
    with Session(engine) as s:
        store = Store(s, 'my-app', sync=sync)
        said = []
        for name, read in READS.items():
            read(store)
            seen = []
            listener = lambda *a: seen.append(1)
            event.listen(engine, 'before_cursor_execute', listener)
            read(store)
            event.remove(engine, 'before_cursor_execute', listener)
            said.append(f'{name} {len(seen)}')
        print(f'{zanzibar.__version__} sync={sync}: ' + ', '.join(said))
