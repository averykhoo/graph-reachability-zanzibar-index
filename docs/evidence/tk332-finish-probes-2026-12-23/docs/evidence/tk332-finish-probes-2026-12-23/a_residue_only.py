import sys
sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/wtroar/src')
import zanzibar; print(zanzibar.__file__)
from sqlmodel import SQLModel, Session, create_engine, select
from zanzibar.store import Store
from zanzibar.graphindex.models import DeltaOutbox, Residue
from zanzibar.graphindex.outbox import outbox_watermark
S='''model
  schema 1.1
type user
type folder
  relations
    define banned: [user]
    define viewer: [user, user:*] but not banned
type doc
  relations
    define parent: [folder]
    define viewer: viewer from parent
'''
e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
s=Session(e); st=Store(s,'t',schema=S)
def show(tag,wm):
    print('--',tag)
    for r in s.exec(select(DeltaOutbox).where(DeltaOutbox.id>wm)).all():
        print('   ',r.action,f'{r.subject_type}:{r.subject_name}#{r.subject_predicate} -> {r.object_type}:{r.object_name}#{r.object_predicate}')
    print('    residues',[(r.relation,r.object_node_id,r.stars,r.neg) for r in s.exec(select(Residue)).all()])
    for u in ('alice','ghost'):
        res=st.lookup('user:'+u,object_type='doc',relation='viewer')
        print('   ',u,'doc viewer:',st.result_keys(res), 'check', st.check('user:'+u,'viewer','doc:d'))
def w(f,*a):
    wm=outbox_watermark(s,'t'); f(*a); show(' '.join((f.__name__,)+a),wm)
w(st.add_tuple,'user:*','viewer','folder:f')
w(st.add_tuple,'user:bob','banned','folder:f')
w(st.add_tuple,'folder:f','parent','doc:d')
w(st.remove_tuple,'folder:f','parent','doc:d')
