import warnings,threading,time; warnings.simplefilter('ignore')
from sqlalchemy import create_engine,text
from sqlmodel import Session,SQLModel
from zanzibar.bitmapengine import BitmapEngine
from zanzibar.bitmapengine.storage import BitmapStore,SUBJ
from zanzibar.bitmapengine.evaluator import Evaluator
from zanzibar.setengine.models import RelationTuple
u='postgresql+psycopg2://postgres@127.0.0.1:55991/postgres'
e=create_engine(u,isolation_level='READ COMMITTED'); SQLModel.metadata.create_all(e)
# 1 share jumps a waiting exclusive
with e.begin() as c: c.execute(text('create table l(i int primary key)')); c.execute(text('insert into l values(1)'))
r1,w,r2=e.connect(),e.connect(),e.connect()
r1.execute(text('select * from l for share')); done=[]
def wr(): w.execute(text('select * from l for update')); done.append(time.time()); w.rollback()
t=threading.Thread(target=wr); t.start(); time.sleep(.5)
r2.execute(text("set lock_timeout='1s'"))
try: r2.execute(text('select * from l for share')); print('1 second FOR SHARE got in ahead of the waiting writer'); 
except Exception as x: print('1 second share waited',type(x.orig).__name__)
r1.rollback(); time.sleep(.5); print('  first reader gone, writer in?',bool(done)); r2.rollback(); t.join(); print('  after 2nd',bool(done))
for q in range(1):
    pass
# 2 rebuild that holds only the source lock, against a catch_up worker that holds the BmStore row
S='type user\ntype doc\n  relations\n    define viewer: [user]\n'
a=Session(e); b=BitmapEngine(a,'s',S)
for n in 'pqr': b.add('...','user',n,'viewer','doc','d0')
b.add('...','user','u','viewer','doc','d0'); b.add('...','user','z','viewer','doc','d1')
for n in 'pqr': b.remove('...','user',n,'viewer','doc','d0')
b.remove('...','user','u','viewer','doc','d0')
b.add('...','user','z','viewer','doc','d0')
a.commit()
# another door committed a RelationTuple; the view lags
a.add(RelationTuple(store_id='s',subject_predicate='...',subject_type='user',subject_name='u',relation='viewer',object_type='doc',object_name='d1')); a.commit()
c=Session(e); vc=BitmapStore(c,'s'); c.execute(text("select * from zanzibar_bm_store for update")); vc.apply_add('...','user','u','viewer','doc','d1')
err=[]
def reb():
    s=Session(e)
    try: BitmapStore(s,'s').rebuild(); s.commit()
    except Exception as x: err.append(str(x)[:200])
t=threading.Thread(target=reb); t.start(); time.sleep(1); print('2 rebuild waiting',t.is_alive()); 
try: c.commit()
except Exception as x: print('worker',str(x)[:200])
t.join(); print('  rebuild error',err)
v=BitmapStore(a,'s'); a.rollback()
print('  orphan rows',[k for k in v._load_all(SUBJ)], 'ord u',v.ordinal('user','u'))
from zanzibar.schema import parse_openfga_schema
for i in range(4):
    v.apply_add('...','user',f'new{i}','viewer','doc','other')
a.commit()
ev=Evaluator(v,b.ast)
print('  granted only doc:other; check on d0,d1:',{f'new{i}':[ev.check('...','user',f'new{i}','viewer','doc',d) for d in('d0','d1')] for i in range(4)})
