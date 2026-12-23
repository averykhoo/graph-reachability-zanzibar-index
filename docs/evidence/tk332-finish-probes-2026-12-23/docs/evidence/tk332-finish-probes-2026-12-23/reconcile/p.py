import sys,warnings; warnings.simplefilter('ignore')
from sqlalchemy import create_engine,event,text,insert,delete
from sqlmodel import SQLModel,Session,select
from zanzibar.store import Store,rebuild_index
from zanzibar.graphindex.models import *
import os
S='''type user
type group
  relations
    define member: [user, group:*#member]
type folder
  relations
    define banned: [user]
    define viewer: [user, user:*] but not banned
type doc
  relations
    define parent: [folder]
    define viewer: viewer from parent
'''
HDR='model\n  schema 1.1\n'
def eng(n):
    if os.path.exists(n): os.remove(n)
    e=create_engine('sqlite:///'+n); SQLModel.metadata.create_all(e); return e
def opn(s,**k): 
    try: return Store(s,'x',schema=S,**k)
    except Exception as ex: print('open',ex); return Store(s,'x',schema=HDR+S,**k)
e=eng('a.db'); s=Session(e); a=opn(s,paranoia=False) if 0 else opn(s)
a.add_tuple('user:alice','member','group:g1')
a.add_tuple('user:bob','member','group:g2')
print('A: lookup markers alice', a.lookup('user:alice').markers, 'check g2', a.check('user:alice','member','group:g2'))
# with object-side shape
# B stale cursor in 2nd instance
for eoc in (True,False):
    s2=Session(e,expire_on_commit=eoc); b=opn(s2); b.lookup('user:zed')
    c0=b.cursor.applied_log_id
    a.add_tuple('user:zed'+str(eoc),'viewer','folder:f1')
    r=b.result_keys(b.lookup('user:zed'+str(eoc)))
    print('B: expire_on_commit',eoc,'B in-memory cursor',b.cursor.applied_log_id,'DB cursor',s2.connection().execute(text('select applied_log_id from zanzibar_index_cursor')).all(),'yet B sees',r)
    s2.close()
# C rebuild same answers
a.add_tuple('user:*','viewer','folder:f2'); a.add_tuple('user:bob','banned','folder:f2'); a.add_tuple('folder:f2','parent','doc:d1')
subs=['alice','bob','ghost','*']
f=lambda st:{u:st.result_keys(st.lookup('user:'+u)) for u in subs}
x=f(a); rebuild_index(s,'x'); print('C: answers same after rebuild', x==f(a), 'cursor',a.cursor.applied_log_id)
# D
from zanzibar.store.source import _require_clean_session
s.commit()
s.execute(text("create table app(x int)")); s.commit()
s.execute(text("insert into app values (1)"))
_require_clean_session(s,'lookup_bitmap'); print('D: guard passes with an uncommitted app write'); s.commit()
s3=Session(e); print('   app rows visible to others after the commit',s3.execute(text('select count(*) from app')).scalar()); s3.close()
