import warnings; warnings.filterwarnings('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store, rebuild_index
S="""model
  schema 1.1
type user
type page
  relations
    define entry: [user, user:*]
    define blocked: [user]
    define view: entry but not blocked
"""
def t(label,f):
    try: print(' ',label, f())
    except Exception as ex: print(' ',label,'RAISED',type(ex).__name__,str(ex)[:120]); s.rollback()
for par in ('off','residue'):
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        a=Store(s,'st',schema=S,paranoia=par)
        a.add_tuple('user:*','entry','page:p'); a.add_tuple('user:a','blocked','page:p')
        b=Store(s,'st',sync=False,paranoia=par)
        b.remove_tuple('user:a','blocked','page:p'); b.add_tuple('user:a','blocked','page:p')
        print('sync write over a foreign backlog, paranoia', par)
        t('sync add', lambda: a.add_tuple('user:b','blocked','page:q') and 'ok')
        t('lookup_reverse', lambda: sorted(a.lookup_reverse('view','page:p').excluded_node_ids))
        t('check a, b', lambda: (a.check('user:a','view','page:p'), a.check('user:b','view','page:p')))
        t('remove a', lambda: a.remove_tuple('user:a','blocked','page:p') and 'ok')
        t('lookup_reverse after', lambda: sorted(a.lookup_reverse('view','page:p').excluded_node_ids))
        t('rebuild', lambda: rebuild_index(s,'st') and 'ok')
        t('lookup_reverse rebuilt', lambda: sorted(Store(s,'st',paranoia=par).lookup_reverse('view','page:p').excluded_node_ids))
