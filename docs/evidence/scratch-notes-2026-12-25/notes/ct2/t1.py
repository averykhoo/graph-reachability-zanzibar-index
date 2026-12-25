# every statement of every op x fault kinds x aftermath. args: url seed0 n
import faulthandler; faulthandler.dump_traceback_later(3400,exit=True)
from cm import *
from sqlalchemy.exc import OperationalError
url,s0,n=sys.argv[1],int(sys.argv[2]),int(sys.argv[3])
e=eng(url,fresh=True,poolclass=NullPool); ok=eng(url,poolclass=NullPool)
seen=collections.Counter(); facts=0
class Cut:
    def __init__(s,k,kind): s.k,s.kind,s.n,s.fired=k,kind,0,False
    def b(s,conn,cur,stmt,par,ctx,many):
        s.n+=1
        if s.n==s.k and not s.fired and s.kind!='after' : s.go(conn)
    def a(s,conn,cur,stmt,par,ctx,many):
        if s.n==s.k and not s.fired and s.kind=='after': s.go(conn)
    def com(s,conn):
        s.n+=1
        if s.n==s.k and not s.fired: s.go(conn)
    def go(s,conn):
        s.fired=True
        if s.kind in('kbd','after'): raise KeyboardInterrupt
        if s.kind=='op': raise OperationalError('planted',{},Exception('planted'))
        if s.kind=='val': raise ValueError('planted')
        if s.kind=='kill':
            conn.connection.driver_connection.close()   # a lost connection
    def __enter__(s): event.listen(e,'before_cursor_execute',s.b); event.listen(e,'after_cursor_execute',s.a); event.listen(e,'commit',s.com); return s
    def __exit__(s,*a): event.remove(e,'before_cursor_execute',s.b); event.remove(e,'after_cursor_execute',s.a); event.remove(e,'commit',s.com)
OPS=['add','remove','rebuild','create','catch','catchb','read','readrev','keys','wlag','open']
for seed in range(s0,s0+n):
  r=random.Random(seed); s=(S1,S2)[seed%2]
  for op in OPS:
    for kind in ('kbd','after','op','val','kill'):
      k=0
      while True:
        k+=1; sid=f'{op}{kind}{seed}_{k}'
        if k>14 and k%3 and seed%3: 
            if k>120: break
            continue      # thin out the long ones on two of three seeds
        A,O,Gs=Session(e),Session(ok),Session(ok)
        mode=r.choice(['commit','next','rollback'])
        if op=='create':
            fn=lambda: BitmapStore(A,sid,schema=s); model=after=frozenset()
        else:
            w=BitmapStore(O,sid,schema=s); model=frozenset()
            follow=op in('catch','catchb','read','readrev','wlag')
            for _ in range(7):
                q=rt(r,s)
                try: w.add_tuple(*q); model|={q}
                except zanzibar.AdmissionRejected: pass
            a=BitmapStore(A,sid,ops=ALL_SETOPS[k%2])
            src=None
            if follow:
                if op=='wlag': src=TupleSource(Gs,sid)
                else: build_index(Gs,sid); src=Store(Gs,sid)
                for _ in range(3):
                    if model and r.random()<.5: q=r.choice(sorted(model)); (src.remove if op=='wlag' else src.remove_tuple)(*q); model-={q}
                    else:
                        q=rt(r,s)
                        try: (src.add if op=='wlag' else src.add_tuple)(*q); model|={q}
                        except zanzibar.AdmissionRejected: pass
                    Gs.commit()
            q=rt(r,s); after=model
            while op in('add','wlag') and q in model: q=rt(r,s)
            if op in('add','wlag'): after=model|{q}; fn=lambda:a.add_tuple(*q)
            elif op=='remove': q=r.choice(sorted(model)); after=model-{q}; fn=lambda:a.remove_tuple(*q)
            elif op=='rebuild': fn=a.rebuild
            elif op=='catch': fn=a.catch_up
            elif op=='catchb': fn=lambda:a.catch_up(1)
            elif op=='read': fn=lambda: tuple(a.check_many(GR[s]))
            elif op=='open': fn=lambda: BitmapStore(A,sid)
            else:
                g=r.choice(GR[s])
                def fn():
                    v=a.lookup_reverse(*g[3:]); return members(s,a.result_keys(v),v.markers,a.excluded_keys(v),g[3:],True)
        c=Cut(k,kind); res=None
        try:
            with c: res=fn(); out='ok'
        except KeyboardInterrupt: out='int'; assert kind in('kbd','after')
        except zanzibar.AdmissionRejected: out='rej'
        except Exception as x: out=type(x).__name__
        if kind in('kbd','after') and c.fired: assert out in('int','rej'),(sid,out)
        if out=='ok' and c.fired and kind!='kill': seen['swallowed '+op+' '+kind]+=1
        W=dict(zip(GR[s],truth(s,model)))
        if out=='ok' and op=='read': assert res==truth(s,model),sid
        if out=='ok' and op in('readrev','keys'): assert all(W[x]==y for x,y in res.items()),sid
        if c.fired: seen[(op,kind,out)]+=1
        if k==1: print(op,kind,flush=True)
        import gc; gc.collect() if kind in ("kbd","after") else 0
        if mode=='commit':
            try: A.commit()
            except Exception as x: seen['commit:'+type(x).__name__]+=1
        if mode=='rollback':
            try: A.rollback()
            except Exception as x: seen['rb:'+type(x).__name__]+=1
        if op=='create':
            a=BitmapStore(A,sid,schema=s)
        now=stored(ok,sid); log=logof(ok,sid); assert replay(log)[-1][1]==now
        assert now in(model,after),(sid,out,mode); 
        if out=='ok': assert now==after,(sid,mode)
        elif out=='rej': assert now==model
        head=log[-1][0] if log else 0; at=wm(ok,sid)
        assert at and at[0]<=head
        # the other session reads at once, then the cut session writes on
        kw={}
        o2=BitmapStore(O,sid)
        for who in (o2,a) if k%2 else (a,o2):
            try: facts+=full(who,s,now,r)
            except zanzibar.IndexStalled:
                assert kind=='val' and out!='ok',(sid,out,mode); seen['stall read']+=1
                o2.catch_up(); facts+=full(who,s,now,r)
        if src is None or op=='wlag':
            for _ in range(2):
                z=rt(r,s)
                try:
                    if z in now: a.remove_tuple(*z); now-={z}
                    else: a.add_tuple(*z); now|={z}
                except zanzibar.AdmissionRejected: pass
            facts+=full(o2,s,now,r)
        if k%4==1: facts+=o2.verify()
        for x in(A,O,Gs): x.close()
        if not c.fired: break
print(url,s0,n,'facts',facts,'fired',sum(v for k,v in seen.items() if isinstance(k,tuple)))
for k,v in sorted(seen.items(),key=str): print('  ',v,k)
