import sys, os, re, warnings, sqlite3
warnings.filterwarnings('ignore')
from sqlalchemy import create_engine, event
from sqlmodel import Session, SQLModel
import zanzibar.store.models, zanzibar.bitmapengine.models, zanzibar.setengine.models
from zanzibar.graphindex import ReachabilityIndex, stored_pairs, core
core.SQLITE_BUSY_TIMEOUT_MS = 50; core.SQLITE_BUSY_RETRIES = 1
from zanzibar.store import Store, open_graph_index, build_index, rebuild_index
f = sys.argv[1]
if os.path.exists(f): os.remove(f)
E = create_engine('sqlite:///' + f, connect_args={'timeout': .05})
@event.listens_for(E, 'connect')
def c(d, r): d.execute('pragma journal_mode=wal')
SQLModel.metadata.create_all(E); log = []
@event.listens_for(E, 'before_cursor_execute')
def b(conn, cur, sql, p, ctx, m): log.append(re.sub(r'\s+', ' ', sql))
SCH = 'type user\ntype group\n  relations\n    define member: [user, group#member]\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user, user:*, group#member]\n    define view: viewer but not banned\n'
W = re.compile(r'^(UPDATE|INSERT|DELETE|update|insert|delete)')
def norm(l):
    l = l.replace('SET description=zanzibar_store_v2.description', 'SET <lock>').replace('SET change_seq=(zanzibar_store_v2.change_seq + ?)', 'SET <lock>').replace(' RETURNING id', '')
    return l[:90]
s = Session(E); H = {}
def call(name, fn, blocked=True):
    log.clear()
    try: fn(); r = 'ok'
    except Exception as e: s.rollback(); r = type(e).__name__
    s.commit(); ws = [(i, norm(l)) for i, l in enumerate(log) if W.match(l)]
    out = f'{name}: {r}; {len(log)} statements, writes {len(ws)}, first write at {ws[0] if ws else None}'
    if blocked:
        k = sqlite3.connect(f, isolation_level=None); k.execute('begin immediate')
        try: fn(); r = 'ok'
        except Exception as e: r = type(e).__name__ + (' locked' if 'locked' in str(e) else '')
        s.rollback(); k.execute('rollback'); k.close(); out += f'; beside a writer: {r}'
    print(out)
def op(): H['st'] = Store(s, 's', schema=SCH)
call('bootstrap', op, False); st = H['st']
st.add_tuple('user:a', 'viewer', 'doc:d'); st.add_tuple('user:a', 'member', 'group:g'); st.add_tuple('group:g#member', 'viewer', 'doc:d')
call('reopen', lambda: Store(s, 's')); w = st.widx
call('reopen async', lambda: Store(s, 's', sync=False))
call('open_graph_index', lambda: open_graph_index(s, 's'))
for n, fn in {'check': lambda: st.check('user:a', 'view', 'doc:d'), 'check userset': lambda: st.check('group:g#member', 'view', 'doc:d'), 'lookup': lambda: st.lookup('user:a'), 'lookup userset': lambda: st.lookup('group:g#member'),
  'lookup_reverse': lambda: st.lookup_reverse('view', 'doc:d'), 'lookup_bitmap': lambda: st.lookup_bitmap('user:a', object_type='doc', relation='view'), 'reverse_bitmap': lambda: st.lookup_reverse_bitmap('view', 'doc:d', subject_type='user'),
  'expand': lambda: st.expand('view', 'doc:d'), 'stored_pairs': lambda: list(stored_pairs(s, 's')), 'refresh': lambda: st.refresh(), 'bare lookup': lambda: w.lookup('...', 'user', 'a'),
  'catch_up idle': lambda: st.catch_up(), 'bare residue_records_node': lambda: w._residue_records_node(1), 'audit': lambda: __import__('zanzibar.graphindex.invariants', fromlist=['x']).check_invariants(s, 's', w.schema_info),
  }.items(): call(n, fn)
call('add', lambda: st.add_tuple('user:b', 'viewer', 'doc:d'), False)
call('add again', lambda: st.add_tuple('user:b', 'viewer', 'doc:d'))
call('remove missing', lambda: st.remove_tuple('user:zz', 'viewer', 'doc:d'))
call('add blocked', lambda: st.add_tuple('user:c%d' % len(log), 'viewer', 'doc:d'))
call('build_index', lambda: build_index(s, 's', index_store_id='i2'), False)
call('build incremental', lambda: build_index(s, 's', index_store_id='i3', bulk=False), False)
call('rebuild_index', lambda: rebuild_index(s, 's'))
call('rebuild incremental', lambda: rebuild_index(s, 's', bulk=False))
