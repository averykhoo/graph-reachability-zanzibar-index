import warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store
from tests.oracle import Oracle, OracleTuple
import tests.test_tk356_group_reads as g
U='...'
K={
'another-instance-holds-it':(g._text(g._type('org',a='[user]',n='[user]',b='a but not n'),g._type('team',a='[user]',b='[user, team:*#a] or a'),g._type('doc',src='[org, team:*]',banned='[user]',view='b from src but not banned')),
  [('a','team','*','b','team','t2'),(U,'team','*','src','doc','1')],('a','team','ghost'),('view','doc','1')),
'own-stored-but-refused':(g._text(g._type('org',member='[user]',can='member',ok='[user, org#member] but not can'),g._type('doc',up='[org]',banned='[user]',view='ok from up but not banned')),
  [('member','org','1','ok','org','1'),(U,'org','1','up','doc','1'),('member','org','1','ok','org','2'),(U,'org','2','up','doc','2')],('member','org','1'),('view','doc','1')),
'own-shape-star-of-unmentioned':(g._text(g._type('team',a='[user]',b='a'),g._type('doc',src='[doc]',grp='[team:*#a]',x='[team#b]',banned='[user]',view='(grp or x) but not banned')),
  [('a','team','*','grp','doc','1')],('a','team','ghost'),('view','doc','1')),
}
bad=0
for n,(S,T,s,q) in K.items():
    e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
    with Session(e) as ses:
        st=Store(ses,'x',schema=S); [st.add_tuple(*t) for t in T]; ses.commit()
        o=Oracle(S,[OracleTuple(*t) for t in T]).check(*s,*q); l=(q[1],q[2],q[0]) in set(st.result_keys(st.lookup(*s)))
        en=st.source.engine
        print(n,'oracle',o,'check',st.check(*s,*q),'set',en.check(*s,*q),'lookup',l,'' if l==o else '<<< WRONG'); bad+=l!=o
raise SystemExit(bool(bad))
