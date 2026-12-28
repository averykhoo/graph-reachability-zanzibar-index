"""group 4 on SQLite: RelationTuple rows / Node rows held.  g4.py DSN break|repair"""
import sys, warnings; warnings.simplefilter('ignore')
import zanzibar
from sqlmodel import SQLModel, Session, create_engine, select
from sqlalchemy import text
from zanzibar import Store
from zanzibar.store import rebuild_index
from zanzibar.setengine.models import RelationTuple
from zanzibar.graphindex.models import Node
SC='''
model
  schema 1.1
type user
type doc
  relations
    define blocked: [user]
    define viewer: [user, user:*] but not blocked
'''
e=create_engine(sys.argv[1]); SQLModel.metadata.create_all(e)
B=('user:al','blocked','doc:1'); 
def look(tag):
    for sid in('a','b','c'):
        with Session(e) as s:
            if sid not in [r[0] for r in s.exec(text('select distinct store_id from zanzibar_relation_tuple'))]: continue
            st=Store(s,sid); print(' ',tag,sid,'al allowed:',st.check('user:al','viewer','doc:1'),'tuples:',sorted((r.subject_name,r.relation) for r in s.exec(select(RelationTuple).where(RelationTuple.store_id==sid))))
if sys.argv[2]=='break':
    # a: hold the ban's row, another session lifts the ban and writes something else (id reuse); then a Store opened here re-bans
    with Session(e) as s:
        st=Store(s,'a',schema=SC); st.add_tuple('user:*','viewer','doc:1'); st.add_tuple(*B)
    with Session(e) as s:
        held=s.exec(select(RelationTuple).where(RelationTuple.store_id=='a')).all()
        with Session(e) as o:
            st=Store(o,'a'); st.remove_tuple(*B); st.add_tuple('user:cy','viewer','doc:1')
        st=Store(s,'a')
        print('a: set engine says al blocked:', st.source.check(*B) if hasattr(st.source,'check') else '?')
        try: print('a: re-ban returned', st.add_tuple(*B))
        except Exception as x: print('a: re-ban raised', type(x).__name__, str(x)[:100])
    # b: the same, rebuild bulk=False on the holding session: a removed GRANT comes back
    with Session(e) as s:
        st=Store(s,'b',schema=SC); st.add_tuple('user:bo','viewer','doc:1'); st.add_tuple('user:al','viewer','doc:1')
    with Session(e) as s:
        held=s.exec(select(RelationTuple).where(RelationTuple.store_id=='b')).all()
        with Session(e) as o:
            st=Store(o,'b'); st.remove_tuple('user:al','viewer','doc:1'); st.add_tuple('user:cy','viewer','doc:1')
        rebuild_index(s,'b',bulk=False)
    look('0.1.3')
else:
    look('0.1.4 before')
    for sid in('a','b'):                    # rebuild every store
        with Session(e) as s: rebuild_index(s,sid)
    look('0.1.4 after rebuild')
    with Session(e) as s: Store(s,'a').add_tuple(*B)    # write the bans and grants again
    with Session(e) as s:
        for u in('bo','cy'): Store(s,'b').add_tuple('user:'+u,'viewer','doc:1')
    look('0.1.4 after writing again')
