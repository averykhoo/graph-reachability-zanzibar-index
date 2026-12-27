import warnings; warnings.filterwarnings('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store
S="""model
  schema 1.1
type user
type doc
  relations
    define granted: [user]
    define banned: [user]
    define can_view: granted but not banned
"""
for par in ('residue','full'):
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        st=Store(s,'st',schema=S,paranoia=par); st.add_tuple('user:u','granted','doc:1')
        try:
            st.widx.idx.add_edge('...','user','evil','can_view','doc','1'); s.commit()
            print(par,'committed; check evil =', st.check('user:evil','can_view','doc:1'))
        except Exception as ex: print(par,'refused', type(ex).__name__, str(ex)[:150])
