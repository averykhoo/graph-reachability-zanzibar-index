import sys, threading, random, time, warnings
warnings.filterwarnings('ignore')
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel
import zanzibar.store.models, zanzibar.bitmapengine.models, zanzibar.setengine.models
from zanzibar.graphindex import cascade_mark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.invariants import check_invariants
from zanzibar.store import Store, open_graph_index
from tests.oracle import Oracle, OracleTuple
E = create_engine(sys.argv[1], isolation_level='READ COMMITTED')
with E.begin() as c: c.exec_driver_sql('drop schema public cascade'); c.exec_driver_sql('create schema public')
SQLModel.metadata.create_all(E)
SCH = 'type user\ntype group\n  relations\n    define member: [user, group#member]\ntype doc\n  relations\n    define banned: [user, group#member]\n    define viewer: [user, user:*, group#member]\n    define view: viewer but not banned\n'
with Session(E) as s: Store(s, 's', schema=SCH)
seq = lambda: E.connect().exec_driver_sql('select change_seq from zanzibar_store_v2').scalar()
errs, done = [], []
def w(i):
    r = random.Random(i)
    with Session(E) as s:
        st = Store(s, 's'); mine = set()
        for _ in range(60):
            t = r.choice([('...', 'user', f'u{r.randint(0,3)}', 'member', 'group', f'g{i}'), ('member', 'group', f'g{i}', r.choice(['viewer', 'banned']), 'doc', f'd{r.randint(0,2)}'),
                          ('member', 'group', f'g{i}', 'member', 'group', f'g{i+1}') ])
            try:
                (st.remove_tuple if t in mine else st.add_tuple)(*t); mine ^= {t}
            except Exception as e: s.rollback(); errs.append(type(e).__name__ + str(e)[:120])
        done.append(mine)
a = seq(); ts = [threading.Thread(target=w, args=(i,)) for i in range(4)]; [t.start() for t in ts]; [t.join() for t in ts]
have = set().union(*done); oc = Oracle(SCH, [OracleTuple(*t) for t in have]).check; wrong = 0
with Session(E) as s:
    st = Store(s, 's')
    for sub in [('...', 'user', f'u{i}') for i in range(4)] + [('member', 'group', f'g{i}') for i in range(5)]:
        for r in ('view', 'viewer', 'banned'):
            for d in range(3): wrong += st.widx.check(*sub, r, 'doc', f'd{d}') != oc(*sub, r, 'doc', f'd{d}')
    check_invariants(s, 's', st.widx.schema_info)
print('4 writers x 60: errors', errs[:3], len(errs), 'seq', a, '->', seq(), 'wrong answers', wrong)
