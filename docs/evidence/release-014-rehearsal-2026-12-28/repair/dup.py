import sys, warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
from sqlalchemy import text
import zanzibar
from zanzibar import Store
from zanzibar.store.source import TupleSource
SC='''
model
  schema 1.1
type user
type doc
  relations
    define blocked: [user]
    define viewer: [user] but not blocked
'''
e=create_engine(sys.argv[1]); SQLModel.metadata.create_all(e)
def look():
    with e.connect() as c:
        return tuple(c.execute(text('select count(*) from zanzibar_'+t)).scalar() for t in ('relation_tuple','tuple_log','edge','node','residue','delta_outbox'))
for sync, level in ((True, None), (True, 'full'), (False, None)):
    with Session(e) as s:
        st = Store(s, f'd{sync}{level}', schema=SC, sync=sync, paranoia=level)
        st.add_tuple('user:a','viewer','doc:1'); st.add_tuple('user:a','blocked','doc:1')
        was, ans, mark = look(), st.check('user:a','viewer','doc:1'), st.watermark()
        for r in ('viewer','blocked'):
            st.add_tuple('user:a', r, 'doc:1')
        print(zanzibar.__version__, f'sync={sync} paranoia={level}: (tuples, log, edges, nodes, residues, outbox)', was, '->', look(), 'check', ans, '->', st.check('user:a','viewer','doc:1'), 'token', mark, '->', st.watermark())
