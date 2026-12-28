"""The claims of the 0.1.4 user documentation about a running server, each run (``python -I``,
the 0.1.4 wheel).

    claims.py PG_URL_WITHOUT_A_DATABASE      (a superuser: it sends CHECKPOINT and creates databases)
"""
import sys
import time
import warnings

warnings.simplefilter('ignore')

from sqlalchemy import text
from sqlmodel import SQLModel, Session, create_engine

from zanzibar import InvariantViolation, Store
from zanzibar.graphindex.core import one_state
from zanzibar.graphindex.invariants import check_residue_hygiene
from zanzibar.graphindex.wildcard import WildcardIndex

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
    define viewer: [user, user:*, group#member] but not blocked
"""

PG = sys.argv[1].replace('postgresql:', 'postgresql+psycopg2:')
admin = create_engine(PG + '/postgres', isolation_level='AUTOCOMMIT')


def database(name, template=None):
    with admin.connect() as c:
        c.exec_driver_sql(f'DROP DATABASE IF EXISTS {name} WITH (FORCE)')
        c.exec_driver_sql(f'CREATE DATABASE {name}' + (f' TEMPLATE {template}' if template else ''))
    return f'{PG}/{name}'


def make(url, **settings):
    options = ' '.join(f'-c {k}={v}' for k, v in settings.items())
    return create_engine(url, connect_args={'options': options} if options else {})


url = database('claims')
engine = make(url)
SQLModel.metadata.create_all(engine)
with Session(engine) as s:
    store = Store(s, 'my-app', schema=SCHEMA)
    store.add_tuple('user:alice', 'member', 'group:eng')
    for i in range(1500):
        store.add_tuple(f'user:u{i}', 'viewer', f'doc:d{i % 50}')
    store.add_tuple('group:eng#member', 'viewer', 'doc:d0')

print('== WAL bytes of one add_tuple')
with admin.connect() as c:
    print('full_page_writes', c.exec_driver_sql('SHOW full_page_writes').scalar(),
          '; server', c.exec_driver_sql('SHOW server_version').scalar())
for compression in ('off', 'lz4'):
    with Session(make(url, wal_compression=compression)) as s:
        store = Store(s, 'my-app')
        with admin.connect() as c:
            c.exec_driver_sql('CHECKPOINT')
        sizes = []
        for i in range(2):
            with admin.connect() as c:
                before = c.exec_driver_sql('SELECT pg_current_wal_insert_lsn()').scalar()
            store.add_tuple(f'user:new{compression}{i}', 'viewer', 'doc:d1')
            with admin.connect() as c:
                sizes.append(int(c.execute(text(
                    'SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(), :b)'), {'b': before}).scalar()))
        print(f'wal_compression={compression}: first write after a checkpoint {sizes[0]}, the next {sizes[1]}')

print('== a group lookup while another connection holds the store row')
real_position = WildcardIndex._position
ticks = iter(range(10 ** 6))
WildcardIndex._position = lambda self: next(ticks)          # "the index moved" at every look
for settings in ({'lock_timeout': '500ms'}, {'statement_timeout': '500ms'}):
    with Session(make(url, **settings)) as s:
        reader = Store(s, 'my-app')
        with make(url).connect() as holder:
            holder.exec_driver_sql("SELECT 1 FROM zanzibar_store WHERE id = 'my-app' FOR UPDATE")
            start = time.monotonic()
            try:
                reader.lookup('group:eng#member')
                said = 'answered'
            except Exception as exc:
                said = f'{type(exc).__name__}: {str(exc).splitlines()[0][-200:]}'
            print(settings, f'after {time.monotonic() - start:.1f} s:', said)

print('== the hold itself, reader statement_timeout=500ms, two statements 1 s apart')
with Session(make(url, statement_timeout='500ms')) as s:
    with one_state(s, 'my-app') as why_not:
        s.connection().exec_driver_sql('SELECT 1')
        time.sleep(1.0)
        s.connection().exec_driver_sql('SELECT 1')
        print('reader not cancelled, holding since 1 s, why_not', why_not)
        with Session(make(url, lock_timeout='500ms')) as w:
            try:
                Store(w, 'my-app').add_tuple('user:late', 'viewer', 'doc:d2')
                print('writer: wrote')
            except Exception as exc:
                print('writer with lock_timeout=500ms:', type(exc).__name__,
                      str(exc).splitlines()[0][:90])
WildcardIndex._position = real_position


def audit(u):
    """What the documentation says to run on a copy."""
    with Session(create_engine(u)) as session:
        store = Store(session, 'my-app')
        check_residue_hygiene(session, 'my-app', store.widx.schema_info)


print('== check_residue_hygiene on a copy')
for e in (engine,):
    e.dispose()
with Session(make(url)) as s:
    store = Store(s, 'my-app')
    store.add_tuple('user:*', 'viewer', 'doc:d3')
    store.add_tuple('user:bad', 'blocked', 'doc:d3')
    s.close()
with admin.connect() as c:
    c.exec_driver_sql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'claims'")
copy = database('claims_copy', template='claims')
audit(copy)
print('healthy copy: passes')
damaged = create_engine(copy)
with damaged.begin() as c:
    print('rows damaged:', c.exec_driver_sql(
        "UPDATE zanzibar_residue SET neg = '[999999999]' WHERE neg <> '[]'").rowcount)
damaged.dispose()
try:
    audit(copy)
    print('damaged copy: PASSES (wrong)')
except InvariantViolation as exc:
    print('damaged copy: InvariantViolation', str(exc)[:110])
