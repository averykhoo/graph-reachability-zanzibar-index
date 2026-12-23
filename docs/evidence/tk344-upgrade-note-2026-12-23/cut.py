"""How a Store write can be cut off, and whether its retry is stored.

Liveness: FROZEN as of 2026-12-23. Evidence for the 0.1.4 "Upgrading" note (TK-344).
Run: from the repo root, with a Python that has the release to test (`pip install zanzibar-index==0.1.3`):
  python docs/evidence/tk344-upgrade-note-2026-12-23/cut.py   (as root, with a throwaway
  PostgreSQL 16 cluster in $PGROOT/d on port 55447 with a database "up"; it is KILLED repeatedly)

0.1.3, SQLite and PostgreSQL, sync and async. The retry returns a token and stores nothing (the blocked
user is allowed, live and reopened) after KeyboardInterrupt or SystemExit plus rollback(), and after a
server that stays down past the Store's own recovery. It is stored after: an ordinary failed commit or
statement, a killed connection with the server up, a server restarted at once, a KeyboardInterrupt
with no rollback(). A refused write (AdmissionRejected, ClosureFanoutExceeded) was run apart: stored.
0.1.4 (branch wt/tk344): stored in every case. 0.1.0 to 0.1.2, SQLite: lost in the same 8 cases.
"""
import os,tempfile,sys,subprocess,warnings,time,logging
warnings.simplefilter('ignore'); logging.disable(50)
from sqlmodel import SQLModel,Session,create_engine,select
from sqlalchemy import event,text
from sqlalchemy.pool import StaticPool
import zanzibar; from zanzibar import Store
from zanzibar.setengine import RelationTuple
R=os.environ.get('PGROOT','/var/tmp/tk344pg')   # a THROWAWAY server: this script stops and starts it
def pg(*a): subprocess.run(cwd='/var/tmp',args=['su','postgres','-c',f"/usr/lib/postgresql/16/bin/pg_ctl -D {R}/d -l {R}/log -o '-p 55447 -k {R}' -w "+' '.join(a)],stdout=subprocess.DEVNULL)
S='type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n'
class Boom(Exception): pass
print(zanzibar.__version__, 'case | database, mode, where | first call | retry | live check | reopened check (True = the blocked user is ALLOWED)')
def case(name,db,sync,where,act,after=(),explicit_rollback=True,retryop=None):
    url='postgresql+psycopg2://postgres@127.0.0.1:55447/up' if db=='pg' else f'sqlite:///{tempfile.mkdtemp()}/x.db'
    e=create_engine(url)
    SQLModel.metadata.create_all(e); sid=f'{name}{time.time()}'
    s=Session(e); st=Store(s,sid,schema=S,sync=sync); st.add_tuple('user:bob','viewer','doc:1')
    if not sync: st.catch_up()
    armed=[1]
    if where=='commit':
        @event.listens_for(e,'commit')
        def _c(conn):
            if armed: armed.clear(); act(e,conn)
    else:
        @event.listens_for(e,'before_cursor_execute')
        def _b(conn,cur,q,*a):
            if armed and q.lower().startswith(where): armed.clear(); act(e,conn)
    first='ok'
    try: st.add_tuple('user:bob','banned','doc:1')
    except BaseException as x: first=type(x).__name__+(' (while handling '+type(x.__context__).__name__+')' if x.__context__ is not None and 'refresh_evaluator' in str([f.name for f in __import__('traceback').extract_tb(x.__traceback__)]) else '')
    armed.clear()
    for f in after: f()
    if explicit_rollback:
        try: s.rollback()
        except Exception as x: first+=' rollback:'+type(x).__name__
    retry=None
    for _ in range(4):
        try: retry=st.add_tuple('user:bob','banned','doc:1'); break
        except Exception as x: retry=type(x).__name__
    if not sync:
        try: st.catch_up()
        except Exception: pass
    live=st.check('user:bob','viewer','doc:1')
    s2=Session(e); st2=Store(s2,sid,sync=sync);
    if not sync: st2.catch_up()
    n=len(s2.exec(select(RelationTuple).where(RelationTuple.store_id==sid)).all())
    print(f"{name:38}| {db} {'sync' if sync else 'async'} {where[:26]:26}| {first:52}| {str(retry):18}| {live!s:5} | {st2.check('user:bob','viewer','doc:1')} rows={n}",flush=True)
    s.close(); s2.close()
def ki(e,c): raise KeyboardInterrupt
def sx(e,c): raise SystemExit
def boom(e,c): raise Boom
def stop(e,c): pg('stop','-m','immediate')
def bounce(e,c): pg('stop','-m','immediate'); pg('start')
def term(e,c):
    a=create_engine('postgresql+psycopg2://postgres@127.0.0.1:55447/postgres',isolation_level='AUTOCOMMIT')
    pid=c.connection.driver_connection.info.backend_pid
    with a.connect() as k: k.execute(text(f'select pg_terminate_backend({pid})')); time.sleep(.3)
start=lambda: pg('start')
for db in ('sqlite','pg'):
  for sync in (True,False):
    case('ordinary failed commit',db,sync,'commit',boom)
    case('ordinary failed statement',db,sync,'insert into zanzibar_tuple_log',boom)
    for w in ('commit','insert into zanzibar_tuple_log','insert into zanzibar_relation_tuple'):
        case('KeyboardInterrupt, rollback',db,sync,w,ki)
    case('SystemExit, rollback',db,sync,'commit',sx)
    case('KeyboardInterrupt, NO rollback',db,sync,'commit',ki,explicit_rollback=False)
    case('KeyboardInterrupt, refresh()',db,sync,'commit',ki,explicit_rollback=True) if 0 else None
    if db=='pg':
        for w in ('commit','insert into zanzibar_tuple_log'):
            case('server down, back later',db,sync,w,stop,after=[start])
            case('connection killed, server up',db,sync,w,term)
            case('server restarted at once',db,sync,w,bounce)
