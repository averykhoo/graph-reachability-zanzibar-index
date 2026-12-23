"""A Store on a session bound to a Connection whose outer transaction the caller rolls back.

Liveness: FROZEN as of 2026-12-23. Evidence for the 0.1.4 "Upgrading" note (TK-344).
Run: from the repo root, with a Python that has the release to test (`pip install zanzibar-index==0.1.3`):
  python docs/evidence/tk344-upgrade-note-2026-12-23/outer.py

The retry is dropped on 0.1.3 AND on 0.1.4, in every join_transaction_mode tried, sync and async: a known
bound of src/zanzibar/setengine/write_journal.py, named in the note. Store.refresh() or a new Store
heals it. The second part, an interrupted REMOVAL: 0.1.3 refuses the retry with "is not stored" and
the tuple still gives access after reopening; 0.1.4 removes it.
"""
import tempfile,warnings,logging; warnings.simplefilter('ignore'); logging.disable(50)
from sqlmodel import *; from sqlalchemy import event; import zanzibar; from zanzibar import Store
S='type user\ntype doc\n  relations\n    define banned: [user]\n    define viewer: [user] but not banned\n'
from sqlalchemy.dialects import registry
def eng():
    e=create_engine(f'sqlite:///{tempfile.mkdtemp()}/x.db');
    @event.listens_for(e,'connect')
    def c(d,_): d.isolation_level=None
    @event.listens_for(e,'begin')
    def b(c): c.exec_driver_sql('BEGIN')
    SQLModel.metadata.create_all(e); return e
for sync in (True,False):
  for mode in ('conditional_savepoint','create_savepoint','rollback_only'):
    e=eng(); s0=Session(e); a=Store(s0,'s',schema=S,sync=sync); a.add_tuple('user:bob','viewer','doc:1'); sync or a.catch_up(); s0.close()
    c=e.connect(); t=c.begin(); s=Session(c,join_transaction_mode=mode); st=Store(s,'s',sync=sync)
    st.add_tuple('user:bob','banned','doc:1'); t.rollback(); s.rollback(); c.close(); s.bind=e
    try: r=st.add_tuple('user:bob','banned','doc:1')
    except Exception as x: r=type(x).__name__
    z=Store(Session(e),'s',sync=sync); sync or z.catch_up()
    print(zanzibar.__version__,'outer transaction rolled back',mode,'sync' if sync else 'async','retry',r,'reopened',z.check('user:bob','viewer','doc:1'))
  for ret in ('remove',):
    e=eng(); s=Session(e); st=Store(s,'s',schema=S,sync=sync); st.add_tuple('user:bob','viewer','doc:1'); sync or st.catch_up(); arm=[1]
    @event.listens_for(e,'commit')
    def k(c):
        if arm: arm.clear(); raise KeyboardInterrupt
    try: st.remove_tuple('user:bob','viewer','doc:1')
    except KeyboardInterrupt: pass
    s.rollback()
    try: r=st.remove_tuple('user:bob','viewer','doc:1')
    except Exception as x: r=type(x).__name__+': '+str(x)[:90]
    z=Store(Session(e),'s',sync=sync); sync or z.catch_up()
    print('  removal interrupted, retried ->',r,'| reopened allow',z.check('user:bob','viewer','doc:1'))
