import warnings; warnings.filterwarnings('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store
S="""model
  schema 1.1
type user
type page
  relations
    define entry: [user, user:*]
    define blocked: [user]
    define view: entry but not blocked
"""
e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
with Session(e) as s:
    st=Store(s,'st',schema=S,sync=False,paranoia='off')
    st.add_tuple('user:*','entry','page:p'); st.add_tuple('user:a','blocked','page:p'); st.catch_up()
    st.remove_tuple('user:a','blocked','page:p'); st.add_tuple('user:a','blocked','page:p'); st.catch_up()
    for n,f in [('lookup_reverse_bitmap', lambda: st.lookup_reverse_bitmap('view','page:p',subject_type='user')),
                ('lookup_bitmap b', lambda: st.lookup_bitmap('user:b',object_type='page',relation='view')),
                ('lookup a', lambda: st.lookup('user:a')), ('lookup b', lambda: st.lookup('user:b'))]:
        try: print(n, f())
        except Exception as ex: print(n,'RAISED',type(ex).__name__, str(ex)[:220])
