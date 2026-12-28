import os, warnings
from sqlmodel import SQLModel, Session, create_engine
import zanzibar
from zanzibar import Store
warnings.simplefilter('ignore')
if os.path.exists('b.db'): os.remove('b.db')
e = create_engine('sqlite:///b.db'); SQLModel.metadata.create_all(e)
S="""model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, group#member] but not banned
"""
def t(label, f):
    try: print(label, '->', repr(f()))
    except Exception as ex: print(label, '!!', type(ex).__name__, str(ex)[:400])
with Session(e) as s:
    st = Store(s,'a',schema=S)
    st.add_tuple('user:alice','viewer','doc:1')
    for lab,a in [('no colon',('alice','viewer','doc:1')),('empty',('','viewer','doc:1')),('None rel',('user:a',None,'doc:1')),('None user',(None,'viewer','doc:1')),
        ('bad rel',('user:a','vewer','doc:1')),('bad type',('usr:a','viewer','doc:1')),('wrong restriction',('doc:1','viewer','doc:1')),
        ('space',('user:a b','viewer','doc:1')),('long',('user:'+'a'*300,'viewer','doc:1')),('star obj',('user:a','viewer','doc:*')),('star banned',('user:*','banned','doc:1')),
        ('userset undeclared',('group:g#admin','viewer','doc:1')),('derived write',('user:a','viewer','doc:1')),('two args',('user:a','viewer')),('int', (1,2,3)),('unicode',('user:josé','viewer','doc:1')),
        ('email',('user:a@b.com','viewer','doc:1')),('colon in id',('user:a:b','viewer','doc:1')),('hash id',('user:a','viewer','doc:1#viewer'))]:
        t('add '+lab, lambda:st.add_tuple(*a)); t('check '+lab, lambda:st.check(*a))
    t('remove absent', lambda: st.remove_tuple('user:zz','viewer','doc:1'))
    t('still works', lambda: (st.check('user:alice','viewer','doc:1'), st.watermark(), st.lag()))
    t('future token', lambda: st.check('user:alice','viewer','doc:1', at_least=10**9))
    t('neg token', lambda: st.check('user:alice','viewer','doc:1', at_least=-1))
    t('str token', lambda: st.check('user:alice','viewer','doc:1', at_least='1'))
    t('cycle', lambda: (st.add_tuple('group:x#member','member','group:y'), st.add_tuple('group:y#member','member','group:x')))
    t('after cycle', lambda: st.check('group:x#member','member','group:y'))
    t('lookup unknown', lambda: st.lookup('user:ghost'))
    t('lookup bad', lambda: st.lookup('usr:ghost'))
    t('lookup filter typo', lambda: st.lookup('user:alice', object_type='dcc'))
    t('rev typo', lambda: st.lookup_reverse('vewer','doc:1'))
    t('expand typo', lambda: st.expand('vewer','doc:1'))
    t('feed key back', lambda: st.check(*('user','alice','...'),'viewer','doc','1'))
for lab,sch in [('empty',''),('dangling','model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define v: [user] or w\n'),
   ('bad syntax','model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define v: [user] orr w\n'),
   ('cond','model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define v: [user with c]\ncondition c(x: int) { x > 1 }\n'),
   ('userset tupleset','model\n  schema 1.1\ntype user\ntype g\n  relations\n    define m: [user]\ntype doc\n  relations\n    define p: [g#m]\n    define v: m from p\n'),
   ('cycle','model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define a: b\n    define b: a\n')]:
    with Session(e) as s: t('schema '+lab, lambda: type(Store(s,'s_'+lab.replace(' ','_'),schema=sch)).__name__)
with Session(e) as s: t('ops bad', lambda: Store(s,'a',ops='pysets'))
with Session(e) as s: t('sync bad', lambda: Store(s,'a',sync=None))
with Session(e) as s: t('paranoia bad', lambda: Store(s,'a',paranoia='lots'))
with Session(e) as s: t('store id bad', lambda: Store(s,123,schema=S))
e2 = create_engine('sqlite:///fresh.db')
with Session(e2) as s: t('no create_all', lambda: Store(s,'a',schema=S))
