"""Do reads beside ``rebuild_index`` allow a banned user? (``python -I``, PostgreSQL)

    rebuild_race.py DSN SECONDS
"""
import sys
import threading
import time
import warnings

warnings.simplefilter('ignore')

import zanzibar
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store
from zanzibar.store import rebuild_index

SCHEMA = """
model
  schema 1.1
type user
type doc
  relations
    define banned: [user]
    define viewer: [user:*] but not banned
"""
engine = create_engine(sys.argv[1], pool_size=8)
SQLModel.metadata.create_all(engine)
with Session(engine) as s:
    store = Store(s, 'my-app', schema=SCHEMA)
    store.add_tuple('user:*', 'viewer', 'doc:1')
    store.add_tuple('user:al', 'banned', 'doc:1')
stop = False
kinds = {}
count = {'checks': 0, 'banned user allowed by check': 0, 'lookups': 0,
         'banned user listed as allowed by lookup': 0, 'rebuilds': 0, 'errors': 0}


def reader():
    with Session(engine) as s:
        store = Store(s, 'my-app')
        while not stop:
            try:
                count['checks'] += 1
                count['banned user allowed by check'] += store.check('user:al', 'viewer', 'doc:1')
                res = store.lookup('user:al', object_type='doc')
                count['lookups'] += 1
                yes, no = store.result_keys(res), store.excluded_keys(res)
                count['banned user listed as allowed by lookup'] += any(
                    tuple(k) == ('doc', '1', 'viewer') for k in yes) and not any(
                    tuple(k) == ('doc', '1', 'viewer') for k in no)
            except Exception as exc:
                count['errors'] += 1
                kinds[type(exc).__name__] = kinds.get(type(exc).__name__, 0) + 1
            s.rollback()


def rebuilder():
    with Session(engine) as s:
        while not stop:
            try:
                rebuild_index(s, 'my-app')
                count['rebuilds'] += 1
            except Exception as exc:
                count['errors'] += 1
                kinds[type(exc).__name__] = kinds.get(type(exc).__name__, 0) + 1
                s.rollback()
            time.sleep(0.02)


threads = [threading.Thread(target=f) for f in (reader, reader, rebuilder)]
for t in threads:
    t.start()
time.sleep(float(sys.argv[2]))
stop = True
for t in threads:
    t.join()
print(zanzibar.__version__, count, 'errors by type:', kinds)
