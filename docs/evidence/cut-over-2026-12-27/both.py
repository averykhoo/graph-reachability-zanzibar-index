import sys, sqlite3
import zanzibar
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store, build_index
SCHEMA = """model
  schema 1.1
type user
type doc
  relations
    define banned: [user]
    define granted: [user, user:*]
    define viewer: granted but not banned
"""
db, cmd = sys.argv[1], sys.argv[2]
eng = create_engine('sqlite:///' + db, isolation_level=None) if False else create_engine('sqlite:///' + db)
SQLModel.metadata.create_all(eng)
s = Session(eng)
def q(st):
    return ' '.join(f"{u}={int(st.check('user:'+u,'viewer','doc:d'))}" for u in ('ann','bob'))
try:
    if cmd == 'build':
        r = build_index(s, 'st'); print('build ok, cursor', r.cursor.applied_log_id)
    elif cmd == 'born':
        Store(s,'st',schema=SCHEMA); print('born')
    else:
        st = Store(s, 'st', sync=('async' not in sys.argv))
        if cmd == 'add': st.add_tuple(*sys.argv[3:6])
        if cmd == 'rm': st.remove_tuple(*sys.argv[3:6])
        if cmd == 'catch_up': print('applied', st.catch_up(), end=' ')
        print(q(st), 'cursor', st.cursor.applied_log_id, 'lag', st.lag())
except Exception as e:
    print('RAISED', type(e).__name__, str(e)[:160])
