"""BitmapEngine opened on an EMPTY id that a Store then takes: no refusal, stale answers."""
import warnings; warnings.simplefilter('ignore')
from sqlalchemy import insert, text
from sqlmodel import Session, SQLModel, create_engine
from zanzibar.bitmapengine import BitmapEngine, BmEntity
from zanzibar.bitmapengine.storage import MAX_ORDINAL
from zanzibar.store import Store
S='''type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
    define blocked: [user]
    define ok: viewer but not blocked
'''
def db():
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e); return Session(e)
def att(l,f):
    try: print(l,'->',f())
    except Exception as x: print(l,'-> RAISED',type(x).__name__,str(x)[:150])
from zanzibar.setengine import SetEngine
V=('...','user','a','viewer','doc','d')
for cls in (BitmapEngine, SetEngine):
    print(cls.__name__)
    s=db(); b=cls(s,'x',S); s.commit()
    st=Store(s,'x',schema=S); st.source.add(*V); s.commit()
    att(' granted through the Store; live check',lambda:b.check(*V))
    att(' live rebuild()',b.rebuild); s.commit(); att(' live check',lambda:b.check(*V))
    st.source.remove(*V); s.commit()
    att(' revoked through the Store; live check',lambda:b.check(*V)); att(' Store says',lambda:st.check('...','user','a','viewer','doc','d'))
