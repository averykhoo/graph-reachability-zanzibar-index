"""5,000 small writes on PostgreSQL. argv: dsn label. Needs a quiet cluster (WAL is cluster-wide)."""
import sys, time, warnings
warnings.filterwarnings('ignore')
from sqlalchemy import create_engine
from sqlmodel import Session, SQLModel
import zanzibar.store.models, zanzibar.bitmapengine.models, zanzibar.setengine.models
from zanzibar.graphindex import ReachabilityIndex, core
from zanzibar.graphindex.models import IndexStore
from zanzibar.store import Store
dsn, label = sys.argv[1:3]; N = 5000
def mk():
    E = create_engine(dsn, isolation_level='READ COMMITTED')
    with E.begin() as c: c.exec_driver_sql('drop schema public cascade'); c.exec_driver_sql('create schema public')
    SQLModel.metadata.create_all(E); return E
def q(E, s):
    with E.connect() as c: return c.exec_driver_sql(s).first()
def stat(E):
    q(E, 'select pg_stat_force_next_flush()'); time.sleep(1.2)
    r = q(E, "select n_tup_upd,n_tup_hot_upd,n_dead_tup,autovacuum_count from pg_stat_user_tables where relname='zanzibar_store_v2'")
    return tuple(r) + (q(E, "select pg_relation_size('zanzibar_store_v2')")[0],)
def go(E, name, f, n=N):
    c = create_engine(dsn, isolation_level='AUTOCOMMIT').connect(); c.exec_driver_sql('checkpoint')
    a = c.exec_driver_sql('select pg_current_wal_lsn()').scalar(); t = time.perf_counter(); s0 = stat(E)
    a = c.exec_driver_sql('select pg_current_wal_lsn()').scalar(); t = time.perf_counter()
    for i in range(n): f(i)
    dt = time.perf_counter() - t
    w = c.exec_driver_sql(f"select pg_current_wal_lsn() - '{a}'::pg_lsn").scalar(); s1 = stat(E); c.close()
    print(f'{label} {name}: {dt/n*1e3:.3f} ms, WAL {float(w)/n:.0f} B each; store row upd {s1[0]-s0[0]}, HOT {s1[1]-s0[1]}, dead now {s1[2]}, autovac {s1[3]}, size {s0[4]} -> {s1[4]} B', flush=True)
E = mk()
with Session(E) as s:
    s.add(IndexStore(id='s')); s.commit()
    idx = ReachabilityIndex(s, 's')
    go(E, 'lock+commit only', lambda i: (idx._lock_store(), s.commit()))
    # an old snapshot held open: nothing can be pruned
    h = create_engine(dsn, isolation_level='REPEATABLE READ').connect(); h.exec_driver_sql('select count(*) from zanzibar_store_v2')
    go(E, 'lock+commit, old snapshot held open', lambda i: (idx._lock_store(), s.commit()))
    t = time.perf_counter()
    for _ in range(500): idx.session.connection().exec_driver_sql("select description from zanzibar_store_v2 where id='s'").first(); s.commit()
    print(label, 'read of the store row then', round((time.perf_counter()-t)/500*1e3, 3), 'ms'); h.close()
    go(E, 'after it was closed', lambda i: (idx._lock_store(), s.commit()), 500)
E = mk()
with Session(E) as s:
    st = Store(s, 'k', schema='type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user]\n    define view: viewer but not banned\n')
    go(E, 'Store.add_tuple', lambda i: st.add_tuple(f'user:u{i%50}', 'viewer', f'doc:d{i}'))
