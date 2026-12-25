import sys,warnings; warnings.simplefilter('ignore')
from sqlmodel import Session,create_engine,SQLModel
from storm import eng,U,S; from zanzibar.store import Store,save_schema,build_index; from zanzibar.store.bitmap import BitmapStore
m=create_engine(U); lm='sqlite:////tmp/claude-0/s/625499367457/scratchpad/notes/verify-E6/ro.db'; l=create_engine(lm); SQLModel.metadata.create_all(l)
for e,r in ((m,eng('ro',True)),(l,create_engine('sqlite:///file:/tmp/claude-0/s/625499367457/scratchpad/notes/verify-E6/ro.db?mode=ro&uri=true'))):
    with Session(e) as s:
        for i in('roA','roB'):
            save_schema(s,i,S); s.commit()
        try: Store(s,'roA').add_tuple('user:u','viewer','doc:d')
        except Exception as x: print('setup',x)
    for i in ('missing','roB','roA'):
        with Session(r) as s:
            try: g=Store(s,i); print(e.dialect.name,i,'open',g.check('user:u','viewer','doc:d'))
            except Exception as x: print(e.dialect.name,i,type(x).__name__,str(x)[:110].replace('\n',' '))
