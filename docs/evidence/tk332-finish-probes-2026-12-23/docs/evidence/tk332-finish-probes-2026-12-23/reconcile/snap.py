# reconcile probes: snapshot reads. SQLite: explicit BEGIN; PostgreSQL: REPEATABLE READ READ ONLY per transaction
import warnings,os,sys; warnings.simplefilter('ignore')
from sqlalchemy import create_engine,event,text
from sqlmodel import Session,SQLModel
from zanzibar.bitmapengine import BitmapEngine
from zanzibar.bitmapengine.storage import BitmapStore
from zanzibar.bitmapengine.evaluator import Evaluator
T='type user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define viewer: [user, group#member]\n'
def run(e,label,opener):
    SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e); w=Session(e)
    bw=BitmapEngine(w,'z',T); bw.add('...','user','u','member','group','g'); w.commit()
    r=Session(e); opener(r); v=BitmapStore(r,'z'); v.generation(); orig=v.subj_rows; n=[0]
    def hook(*a,**k):
        if not n[0] and a[1]=='viewer':
            n[0]=1
            bw.remove('...','user','u','member','group','g'); w.commit()
            bw.add('member','group','g','viewer','doc','d'); w.commit()
        return orig(*a,**k)
    v.subj_rows=hook
    try: print(label,'torn ALLOW:',Evaluator(v,bw.ast).check('...','user','u','viewer','doc','d'),'writer ran',n[0])
    except Exception as x: print(label,type(x).__name__,str(x)[:150])
    r.close(); w.close()
    with e.connect() as c: print('   level after return to pool:',c.get_isolation_level())
if len(sys.argv)>1 or os.environ.get('PGU'):
    e=create_engine('postgresql+psycopg2://postgres@127.0.0.1:55991/postgres',isolation_level='READ COMMITTED')
    run(e,'PG read committed',lambda r:None)
    run(e,'PG repeatable read, read only',lambda r:r.connection(execution_options=dict(isolation_level='REPEATABLE READ',postgresql_readonly=True)))
    # psycopg2 client memory: plain vs stream
    import tracemalloc,resource
    with e.connect() as c:
        c.execute(text('create table big as select i, repeat(md5(i::text),4) t from generate_series(1,600000) i')); c.commit()
    for lab,opt in (('yield_per',dict(yield_per=10000)),('plain',{})):
        with e.connect() as c:
            m0=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            it=c.execution_options(**opt).execute(text('select * from big order by t')); next(iter(it)); print(lab,'peak RSS growth MB',(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss-m0)//1024)
else:
  for wal in (1,0):
    p='snap%d.db'%wal
    if os.path.exists(p): os.remove(p)
    e=create_engine('sqlite:///'+p,connect_args=dict(timeout=2))
    @event.listens_for(e,'connect')
    def f(c,_,wal=wal): c.execute('PRAGMA journal_mode='+('WAL' if wal else 'DELETE'))
    run(e,'SQLite wal=%d autocommit selects'%wal,lambda r:None)
    run(e,'SQLite wal=%d explicit BEGIN'%wal,lambda r:r.connection().exec_driver_sql('BEGIN'))
