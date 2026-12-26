import warnings,sys; warnings.simplefilter('ignore')
from sqlmodel import Session,SQLModel,create_engine; from sqlalchemy.pool import StaticPool; from zanzibar.store import Store
import zanzibar.graphindex.overlay as ov, inspect
src,first=inspect.getsourcelines(ov.write_call.__wrapped__); L=first+next(i for i,x in enumerate(src) if 'overlays.get(store_id) is m' in x)
T="model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define b: [user]\n    define v: [user] but not b\n"
e=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False}); SQLModel.metadata.create_all(e); s=Session(e); st=Store(s,'x',schema=T); s.commit(); n=[0]
def tr(f,ev,a):
    if f.f_code.co_filename.endswith('overlay.py') and f.f_code.co_name=='write_call':
        def loc(f,ev,a):
            if ev=='line' and f.f_lineno==L and n[0]==0: n[0]=1; sys.settrace(None); raise KeyboardInterrupt
            return loc
        return loc
for mode in ('commit','rollback'):
    n[0]=0; sys.settrace(tr)
    try: st.add_tuple('...','user','u','v','doc','d')
    except KeyboardInterrupt: print('cut')
    finally: sys.settrace(None)
    try: s.commit() if mode=='commit' else s.rollback(); print(mode,'done')
    except BaseException as x: print(mode,type(x).__name__,str(x)[:100]); s.rollback()
    print('after',st.check('...','user','u','v','doc','d'),st.source.check('...','user','u','v','doc','d')); s.rollback()
st.add_tuple('...','user','u','v','doc','d'); st.add_tuple('...','user','u','b','doc','d'); print(st.check('...','user','u','v','doc','d'),st.lag())
