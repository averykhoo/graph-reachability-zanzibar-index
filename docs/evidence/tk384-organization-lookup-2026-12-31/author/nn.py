import warnings; warnings.simplefilter('ignore')
from sqlmodel import SQLModel, Session, create_engine
from zanzibar import Store
from tests.oracle import Oracle, OracleTuple
import tests.test_tk384_self_sets as m, tests.test_tk356_group_reads as g
text = g._text(m._ORG, g._type('doc', org='[org]', grp='[org#can_use]', view='grp and member from org'))
print(text)
T=[('can_use','org','1','grp','doc','1'), ('...','org','1','org','doc','1')]
e=create_engine('sqlite://'); SQLModel.metadata.create_all(e)
with Session(e) as s:
    st=Store(s,'x',schema=text)
    for t in T: st.add_tuple(*t)
    s.commit()
    o=Oracle(text,[OracleTuple(*t) for t in T])
    for rel in ('grp','view'):
        q=('member','org','1',rel,'doc','1'); print(rel, o.check(*q), st.check(*q))
    r=st.lookup('member','org','1'); print(st.result_keys(r), r.implicit_keys)
