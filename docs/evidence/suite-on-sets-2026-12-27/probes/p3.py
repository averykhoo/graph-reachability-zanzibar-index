import sys, warnings
warnings.filterwarnings('ignore')
from sqlalchemy import text
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store
exec(open(__file__.replace('p3.py','p2.py')).read().split('def run')[0].split('from zanzibar.store import Store')[1])
def state(s):
    c = s.connection()
    live = {n[0]:f'{n[1]}:{n[2]}#{n[3]}' for n in c.execute(text('select id,type,name,predicate from zanzibar_node'))}
    res = c.execute(text('select object_node_id,neg from zanzibar_residue')).all()
    import json
    return {live.get(o,f'DEAD{o}'): [live.get(i,f'DEAD{i}') for i in json.loads(n)] for o,n in res}, sorted((i,v) for i,v in live.items() if v.startswith('user'))
for par in ('off','residue','full'):
  for sync in (True, False):
    e = create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        st = Store(s,'st',schema=SCHEMA,sync=sync,paranoia=par)
        print('---', 'sync' if sync else 'async', par)
        def do(label, f):
            try: f(); print(' ', label, state(s))
            except Exception as ex: print(' ', label, 'RAISED', type(ex).__name__, str(ex)[:170]); s.rollback()
        do('add star', lambda: st.add_tuple('user:*','entry','page:p'))
        do('add a blocked', lambda: st.add_tuple('user:a','blocked','page:p'))
        if not sync: do('catch_up', st.catch_up)
        do('remove a blocked', lambda: st.remove_tuple('user:a','blocked','page:p'))
        do('add a blocked', lambda: st.add_tuple('user:a','blocked','page:p'))
        if not sync: do('catch_up', st.catch_up)
        do('lookup_reverse', lambda: st.lookup_reverse('view','page:p'))
        print('  check a', st.check('user:a','view','page:p'), 'lag', st.lag())
