# faults everywhere: python h1.py kind seed0 nseeds ops
import faulthandler; faulthandler.dump_traceback_later(900,exit=False)
from common import *
import signal, collections
from sqlalchemy.exc import OperationalError
kind,s0,ns,ops=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]),int(sys.argv[4])
class Boom(BaseException): pass
class Cut:
    """raise exc at the nth event: before/after execute, commit, or a line of the traced modules"""
    FILES=('store/bitmap.py','bitmapengine/storage.py','zanzibar/_interrupt.py','store/source.py','bitmapengine/admission.py')
    def __init__(s,e,n,exc,lines,repeat=False): s.e,s.n,s.exc,s.lines,s.fired,s.repeat=e,n,exc,lines,0,repeat
    def hit(s,*a):
        s.n-=1
        if s.n==0 or (s.repeat and s.n==-3): s.fired+=1; raise s.exc
    def tr(s,f,k,a):
        if f.f_code.co_filename.endswith(s.FILES): return s.ln
    def ln(s,f,k,a):
        if k=='line': s.hit()
        return s.ln
    def __enter__(s):
        for n in ('before_cursor_execute','after_cursor_execute','commit','rollback'): event.listen(s.e,n,s.hit)
        if s.lines: sys.settrace(s.tr)
    def __exit__(s,*a):
        sys.settrace(None)
        for n in ('before_cursor_execute','after_cursor_execute','commit','rollback'): event.remove(s.e,n,s.hit)
facts=fired=0; seen=collections.Counter()
e=engine(kind,pool=NullPool); clean=create_engine(e.url,poolclass=NullPool) 
for seed in range(s0,s0+ns):
    r=random.Random(seed); sch=good_schema(r); sid=f'h{seed}'
    A,B,C=Session(e),Session(e),Session(clean)
    BitmapStore(C,sid,schema=sch); a,b,c=BitmapStore(A,sid),BitmapStore(B,sid,ops=zanzibar.setengine.ALL_SETOPS[seed%2]),BitmapStore(C,sid)
    model=frozenset(); held=None
    for i in range(ops):
        w,ws=r.choice([(a,A),(b,B)])
        t=rtuple(r) if (not model or r.random()<.62) else r.choice(sorted(model)); 
        op=r.choice(['add']*3+['rm']*2+['rebuild','catch','read'])
        if op=='rm' and model: t=r.choice(sorted(model))
        fn={'add':lambda:w.add_tuple(*t),'rm':lambda:w.remove_tuple(*t),'rebuild':w.rebuild,'catch':w.catch_up,'read':lambda:w.check_many(GRID)}[op]
        after=model|{t} if op=='add' else model-{t} if op=='rm' else model
        mode=r.choice(['plain','kbd','kbd','kbd2','err','sp'])
        out=None; import time; t0=time.time()
        try:
            if mode=='plain': fn()
            elif mode=='sp':
                # savepoint of the caller, rolled back after
                sp=ws.begin_nested()
                try: fn()
                finally:
                    try: sp.rollback()
                    except Exception as x: seen['sp:'+type(x).__name__]+=1
            else:
                lines=r.random()<.5
                n=int(r.expovariate(1/(400 if lines else 12)))+1
                exc=OperationalError('x',{},Exception('planted')) if mode=='err' else KeyboardInterrupt()
                cut=Cut(e,n,exc,lines,mode=='kbd2')
                try:
                    with cut: fn()
                finally: fired+=cut.fired; seen[(op,mode,cut.fired)]+=1
            out='ok'
        except KeyboardInterrupt: out='int'
        except zanzibar.AdmissionRejected: out='rej'; after=model
        except (zanzibar.ZanzibarError,OperationalError) as x: out=type(x).__name__; seen[out]+=1
        except Exception as x:
            if mode in('plain',): raise
            out=type(x).__name__; seen[out]+=1
        if time.time()-t0>1: print('slow',seed,i,op,mode,out,w is a,round(time.time()-t0,1),'prev',prev,flush=True)
        if out not in('ok','rej') and os.environ.get('GC')=='2': print('  A',A.in_transaction(),'B',B.in_transaction())
        prev=(op,mode,out,w is a)
        if out=='int' and True: import gc; exc=cut=None; gc.collect()
        if os.environ.get('LOGOPS'): print(seed,i,op,mode,out,'a' if w is a else 'b',flush=True)
        how=r.choice(['commit','nothing','nothing','rollback'])
        try:
            if how=='commit': ws.commit()
            if how=='rollback': ws.rollback()
        except Exception as x: seen['commit:'+type(x).__name__]+=1
        now,head,wm=state(clean,sid)
        assert now in (model,after),(seed,i,op,mode,out,now^model)
        assert wm==head,(seed,i,op,mode,out,head,wm)
        if out=='ok' and op in('add','rm') : assert now==after,(seed,i,op,mode,how)
        model=now
        if out!='ok' or r.random()<.35:
            for x in ((c,) if r.random()<.5 else (w,)):
                try: facts+=surfaces(x,sch,model,r)
                except zanzibar.ZanzibarError as z:
                    raise AssertionError((seed,i,op,mode,out,how,'read refused',z))
        if r.random()<.05: facts+=c.verify()
    facts+=c.verify()
    for s in (A,B,C): s.close()
print(kind,'seeds',s0,ns,'facts',facts,'fired',fired,dict(seen))
