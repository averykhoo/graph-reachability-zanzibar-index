import sys, json, itertools, warnings
warnings.filterwarnings('ignore')
from sqlalchemy import text
from sqlmodel import SQLModel, Session, create_engine
from zanzibar.store import Store
SCHEMA = """model
  schema 1.1
type user
type page
  relations
    define entry: [user, user:*]
    define blocked: [user]
    define view: entry but not blocked
"""
def run(label, sync, paranoia, extra=()):
    e = create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as s:
        st = Store(s, 'st', schema=SCHEMA, sync=sync, paranoia=paranoia)
        try:
            st.add_tuple('user:*', 'entry', 'page:p')
            st.add_tuple('user:a', 'blocked', 'page:p')
            if not sync: st.catch_up()
            st.remove_tuple('user:a', 'blocked', 'page:p')
            st.add_tuple('user:a', 'blocked', 'page:p')
            if not sync: st.catch_up()
        except Exception as ex:
            print(label, 'RAISED', type(ex).__name__, str(ex)[:200]); return
        def dump(tag):
            c = s.connection()
            nodes = c.execute(text('select id,type,name,predicate,wildcard from zanzibar_node')).all()
            live = {n[0] for n in nodes}
            res = c.execute(text('select object_node_id,relation,stars,neg,upos from zanzibar_residue')).all()
            by = c.execute(text('select * from zanzibar_residue_by_subject')).all()
            print(' ', tag, 'nodes', [(n[0], n[2], n[3]) for n in nodes])
            print(' ', tag, 'residues', res, '\n ', tag, 'by_subject', by)
        dump('after')
        print(label, 'check a view', st.check('user:a','view','page:p'), 'graph', st.widx.check('...','user','a','view','page','p'),
              'b', st.check('user:b','view','page:p'), 'lookup_reverse', st.lookup_reverse('view','page:p') if hasattr(st,'lookup_reverse') else None)
        for op in extra:
            try:
                getattr(st, op[0])(*op[1:])
                if not sync: st.catch_up()
            except Exception as ex:
                print('  then', op, 'RAISED', type(ex).__name__, str(ex)[:200]); return
            print('  then', op, 'check a', st.check('user:a','view','page:p'), 'c', st.check('user:c','view','page:p'))
        dump('end')
for par in ('off','residue','full'):
    run(f'sync {par}', True, par)
    run(f'async {par}', False, par, extra=[('remove_tuple','user:a','blocked','page:p'), ('add_tuple','user:c','blocked','page:p')])
