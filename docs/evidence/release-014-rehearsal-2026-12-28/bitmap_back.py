"""A store kept only as a ``BitmapStore`` (0.1.4), then opened by 0.1.3, which has no such class
(``python -I``).   bitmap_back.py DSN write | read"""
import sys
import warnings

warnings.simplefilter('ignore')

import zanzibar
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store

SCHEMA = """
model
  schema 1.1
type user
type doc
  relations
    define blocked: [user]
    define viewer: [user] but not blocked
"""
engine = create_engine(sys.argv[1])
ASKED = [(f'user:{u}', 'viewer', 'doc:1') for u in ('alice', 'bob')]
if sys.argv[2] == 'write':
    from zanzibar.store.bitmap import BitmapStore
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        store = BitmapStore(s, 'my-app', schema=SCHEMA)
        store.add_tuple(*ASKED[0])
        store.add_tuple(*ASKED[1])
        store.add_tuple('user:bob', 'blocked', 'doc:1')
        print(zanzibar.__version__, 'BitmapStore:', [store.check(*q) for q in ASKED])
else:
    with Session(engine) as s:
        try:
            store = Store(s, 'my-app')
        except Exception as exc:
            print(zanzibar.__version__, 'Store(...) raised', type(exc).__name__, str(exc)[:200])
            sys.exit()
        print(zanzibar.__version__, 'Store: lag', store.lag(), 'check', [store.check(*q) for q in ASKED])
        store.catch_up()
        print(zanzibar.__version__, 'after catch_up(): lag', store.lag(), 'check', [store.check(*q) for q in ASKED])
