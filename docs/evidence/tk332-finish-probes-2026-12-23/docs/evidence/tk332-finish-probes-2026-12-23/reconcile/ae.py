import warnings,os; warnings.simplefilter('ignore')
from sqlalchemy import create_engine,text,delete,func,select
from sqlmodel import Session,SQLModel
from zanzibar.setengine.engine import SetEngine
from zanzibar.store import Store,TupleSource
from zanzibar.store.models import TupleLog
from zanzibar.setengine.models import RelationTuple
from zanzibar.bitmapengine import BitmapEngine,BmEntity,BmSubj,BmStore,BmObj
S='type user\ntype doc\n  relations\n    define blocked: [user]\n    define viewer: [user] but not blocked\n'
def E(p):
    if os.path.exists(p): os.remove(p)
    e=create_engine('sqlite:///'+p); SQLModel.metadata.create_all(e); return e
# E1 other front door writes, graph Store sync=True reads
e=E('a1.db'); a,b=Session(e),Session(e)
st=Store(a,'x',schema=S); st.add_tuple('user:u','viewer','doc:d'); 
src=TupleSource(b,'x'); src.remove('user:u','viewer','doc:d'); b.commit()
print('E1 sync Store after revoke by second door:',st.check('user:u','viewer','doc:d'),'lag',st.lag(),'stalled',st.index_stalled,'reopened Store:',Store(Session(e),'x').check('user:u','viewer','doc:d'))
# E3 adopted store: tuples, empty log
e=E('a3.db'); a=Session(e); se=SetEngine(a,'y',S); se.add_tuple('...','user','u','blocked','doc','d'); a.commit()
Store.adopt(a,'y',schema=S); a.commit(); st=Store(a,'y')
print('E3 log rows',a.execute(select(func.count()).select_from(TupleLog)).scalar(),'RelationTuple',a.execute(select(func.count()).select_from(RelationTuple)).scalar())
st.add_tuple('user:u','viewer','doc:d'); print('  Store check',st.check('user:u','viewer','doc:d'))
from zanzibar.bitmapengine.storage import BitmapStore
from zanzibar.bitmapengine.evaluator import Evaluator
from zanzibar.schema import parse_openfga_schema
# emulate the plan: empty view created on the empty log, then log row applied
v=BitmapStore(a,'y'); a.execute(BmStore.__table__.insert().values(store_id='y',format_version=1,encoding='roaring-portable',epoch=1,watermark=0,generation=1,fingerprint='0'*64))
v.apply_add('...','user','u','viewer','doc','d')
print('  view born empty on an empty log, check =',Evaluator(v,se.ast).check('...','user','u','viewer','doc','d'))
# E4 generation repeats
S2='type user\ntype doc\n  relations\n    define viewer: [user]\n'
e=E('a4.db'); a=Session(e); b=BitmapEngine(a,'z',S2); a.commit()
for op,u,d in [('add','x','secret'),('add','u','ok')]: getattr(b,op)('...','user',u,'viewer','doc',d)
b.remove('...','user','x','viewer','doc','secret'); b.add('...','user','x','viewer','doc','secret'); a.commit()
g0=b.store.generation(); held=set(b.lookup_ordinals('...','user','u','doc','viewer')); print('E4 held',g0,held,b.store.names('doc',held))
for m in (BmStore,BmEntity,BmSubj,BmObj): a.execute(delete(m.__table__))
b.store.rebuild(); a.commit(); print('  view rows dropped and rebuilt:',b.store.generation(),b.store.names('doc',held))
# E5
e=E('a5.db'); a=Session(e)
S5='type user\ntype group\n  relations\n    define member: [user]\n    define base: [group:*#member]\n    define v: base but not member\n'
b=BitmapEngine(a,'w',S5,object_wildcard_shapes=frozenset({('group','base')})); b.add('member','group','*','base','group','*'); b.add('...','user','q','member','group','other');a.commit()
r=b.lookup('member','group','g'); print('E5 markers',r.markers,'excl keys',b.excluded_keys(r),'check self',b.check('member','group','g','v','group','g'),'entity row',b.store.ordinal('group','g'))
for ex in ('[]','[7]'):
    print('E5 NULL ordinal under outer join, excluded',ex,a.execute(text("select NULL not in (select value from json_each(:x))"),{'x':ex}).scalar())
