from common import *
import threading,subprocess,time,traceback,collections
from tests.test_bitmap_read_isolation import SCHEMA,U_VIEWS_D,U_BLOCKED,X_VIEWS_D
OK=U_VIEWS_D[:3]+('ok','doc','d')
kind=sys.argv[1]; e=engine(kind,pool=NullPool)
def case(f):
    try: print(f.__name__,'->',f())
    except BaseException as x: print(f.__name__,'RAISED',type(x).__name__,str(x)[:300].replace('\n',' ')); traceback.print_exc() if '-v' in sys.argv else 0
def S(): return Session(e)
@case
def first_open_race():
    c=collections.Counter()
    for k in range(25):
        ba=threading.Barrier(3)
        def go():
            with S() as s:
                ba.wait()
                try: BitmapStore(s,f'fo{k}',schema=SCHEMA).add_tuple(*U_VIEWS_D); c['ok']+=1
                except Exception as x: c[type(x).__name__+str(x)[:90]]+=1
        T=[threading.Thread(target=go) for _ in range(3)]; [t.start() for t in T]; [t.join() for t in T]
        with S() as s: b=BitmapStore(s,f'fo{k}'); assert b.check(*OK); b.verify(); state(e,f'fo{k}')
    return dict(c)
@case
def store_first_open_race():
    c=collections.Counter()
    for k in range(8):
        ba=threading.Barrier(3)
        def go():
            with S() as s:
                ba.wait()
                try: Store(s,f'so{k}',schema=SCHEMA).add_tuple(*U_VIEWS_D); c['ok']+=1
                except Exception as x: c[type(x).__name__+str(x)[:90]]+=1
        T=[threading.Thread(target=go) for _ in range(3)]; [t.start() for t in T]; [t.join() for t in T]
    return dict(c)
@case
def graph_built_during_a_revoke():
    """build_index while a BitmapStore revocation is in flight"""
    with S() as a,S() as b:
        w=BitmapStore(a,'race',schema=SCHEMA); w.add_tuple(*U_VIEWS_D)
        done=[]
        def at(conn):
            if not done:
                done.append(1)
                try: build_index(b,'race'); done.append('built')
                except Exception as x: done.append(type(x).__name__+str(x)[:80])
        event.listen(e,'commit',at)
        try: w.remove_tuple(*U_VIEWS_D)
        finally: event.remove(e,'commit',at)
        if 'built' not in done: return done
        g=Store(b,'race',paranoia=False); return done,'graph says',g.check(*OK),'bitmap says',w.check(*OK),'graph lag',g.lag()
@case
def rr_session():
    if kind!='pg': return 'n/a'
    with S() as a,S() as b:
        w=BitmapStore(a,'rr',schema=SCHEMA); x=BitmapStore(b,'rr'); 
        a.rollback(); a.connection(execution_options={'isolation_level':'REPEATABLE READ'}); a.execute(select(func.count()).select_from(LOG))
        x.add_tuple(*U_BLOCKED)
        try: r=w.add_tuple(*U_VIEWS_D)
        except Exception as z: r=type(z).__name__+str(z)[:120]
        a.rollback(); return r,w.check(*OK),w.verify()>0,state(e,'rr')[1:]
@case
def pinned_caller_snapshot_then_write():
    with S() as a,S() as b:
        w=BitmapStore(a,'pin',schema=SCHEMA); x=BitmapStore(b,'pin')
        a.execute(select(func.count()).select_from(LOG)).all(); x.add_tuple(*U_BLOCKED)
        assert w.check(*OK) is False
        x.add_tuple(*U_VIEWS_D); assert w.check(*U_VIEWS_D)
        try: r=w.remove_tuple(*U_BLOCKED)
        except Exception as z: r=type(z).__name__+str(z)[:120]; a.rollback()
        return r,w.check(*OK),state(e,'pin')[1:]
@case
def savepoint():
    with S() as a:
        w=BitmapStore(a,'sp',schema=SCHEMA); out=[]
        try:
            with a.begin_nested(): w.add_tuple(*U_VIEWS_D); raise ValueError
        except Exception as x: out.append(type(x).__name__)
        a.rollback(); out.append((w.check(*OK),state(e,'sp')[1:]))
        sp=a.begin_nested()
        try: w.remove_tuple(*X_VIEWS_D)
        except zanzibar.AdmissionRejected: out.append('rej')
        a.rollback(); w.add_tuple(*U_BLOCKED); out.append(w.check(*OK)); w.verify(); return out
@case
def latched_set_engine():
    from zanzibar.setengine import SetEngine
    with S() as a,S() as b:
        se=SetEngine(a,'lat',SCHEMA); se.add_tuple(*U_VIEWS_D); a.commit()
        try: BitmapStore(b,'lat',schema=SCHEMA); return 'opened!'
        except RuntimeError as x: m=str(x)[:60]
        pass
        from zanzibar.store.models import SchemaRecord
        with S() as c: assert c.get(SchemaRecord,'lat') is None
        save_schema(b,'lat',SCHEMA); b.commit(); build_bitmap_view(b,'lat'); w=BitmapStore(b,'lat')
        try: se.add_tuple(*U_BLOCKED); a.commit(); r='plain write went in'
        except Exception as x: a.rollback(); r=type(x).__name__
        return m,r,w.check(*OK)
@case
def changed_schema():
    with S() as a:
        BitmapStore(a,'cs',schema=SCHEMA)
        try: BitmapStore(a,'cs',schema=SCHEMA.replace('viewer but not blocked','viewer')); return 'opened!'
        except zanzibar.SchemaMismatch: return 'SchemaMismatch',a.in_transaction()
@case
def tokens():
    with S() as a,S() as b:
        x=BitmapStore(a,'t1',schema=SCHEMA); y=BitmapStore(b,'t2',schema=SCHEMA)
        k=x.add_tuple(*U_VIEWS_D); j=y.add_tuple(*U_VIEWS_D); out=[]
        for t in (k,j,j+1,10**12,2**70):
            try: out.append(x.check(*OK,at_least=t))
            except Exception as z: out.append(type(z).__name__)
        return out
@case
def killed_processes():
    code='''
import sys,os,random; sys.argv=[sys.argv[0],"%s"]
from common import *
e=engine("%s",fresh=False,path=%r,pool=NullPool); n=[0]; r=random.Random(); k=r.randrange(1,60)
def h(*a):
    n[0]+=1
    if n[0]==k: os.kill(os.getpid(),9)
s=Session(e); b=BitmapStore(s,"kill")
event.listen(e,"before_cursor_execute",h); event.listen(e,"commit",h)
while 1:
    try: b.add_tuple(*rtuple(r))
    except zanzibar.AdmissionRejected: pass
    if r.random()<.3: b.rebuild()
'''
    code=code%(kind,kind,getattr(e,'path',None)); sch=SCHEMA
    r=random.Random(5); sch=good_schema(r)
    with S() as s: BitmapStore(s,'kill',schema=sch)
    n=0
    for _ in range(25):
        p=subprocess.run([sys.executable,'-c',code],capture_output=True,env={**os.environ,'PYTHONPATH':os.environ['PYTHONPATH']+':'+os.path.dirname(os.path.abspath(__file__))},timeout=60); assert p.returncode==-9,p.stderr[-500:]
        t,h,w=state(e,'kill'); assert h==w
        with S() as s: b=BitmapStore(s,'kill'); n+=surfaces(b,sch,t,r); b.verify()
    return n,'facts; log',h
@case
def backend_terminated():
    if kind!='pg': return 'n/a'
    e2=create_engine(PG,isolation_level='READ COMMITTED',pool_size=3); out=collections.Counter()
    admin=create_engine(PG,isolation_level='AUTOCOMMIT')
    with S() as s: BitmapStore(s,'bt',schema=SCHEMA); build_index(s,'bt')
    with S() as gs, Session(e2) as a:
        g=Store(gs,'bt',paranoia=False); b=BitmapStore(a,'bt')
        for k in range(1,40):
            (g.remove_tuple if k%2==0 else g.add_tuple)(*U_VIEWS_D); n=[0]
            def h(conn,*_):
                n[0]+=1
                if n[0]==k:
                    pid=conn.connection.driver_connection.info.backend_pid
                    with admin.connect() as c: c.exec_driver_sql(f'select pg_terminate_backend({pid})')
                    time.sleep(.05)
            event.listen(e2,'before_cursor_execute',h)
            try: got=b.check(*OK); assert got==(k%2==1); out['ok']+=1
            except Exception as x: out[type(x).__name__]+=1
            finally: event.remove(e2,'before_cursor_execute',h)
            try: assert b.check(*OK)==(k%2==1); out['then ok']+=1
            except zanzibar.ZanzibarError as x: out['then '+type(x).__name__]+=1; b.catch_up(); assert b.check(*OK)==(k%2==1)
        b.verify()
    return dict(out)
@case
def small_pool():
    if kind!='pg': return 'n/a'
    e1=create_engine(PG,isolation_level='READ COMMITTED',pool_size=1,max_overflow=0,pool_timeout=2)
    with Session(e1) as s:
        try: BitmapStore(s,'sp').check(*OK); return 'ok'
        except Exception as x: return 'open with pool of one:',type(x).__name__
