"""a graph index is made (4 ways) while BitmapStores revoke; threads. args: url rounds seed"""
from cm import *
import threading
from zanzibar.store.apply import advance_index, ensure_cursor
from zanzibar.store.schema_io import open_graph_index
from zanzibar.graphindex import DeltaProcessor
url,N,seed=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); r=random.Random(seed)
e=eng(url,fresh=True,pool_size=20)
c=collections.Counter(); bad=0
for i in range(N):
    how=['build','adopt','open','openasync','two','hand'][i%6]; sid=f'k{i}'; s=S1
    x=Session(e); b=BitmapStore(x,sid,schema=s); us=[f'v{j}' for j in range(12)]
    for u in us: b.add_tuple('...','user',u,'viewer','doc','d')
    gone=[]; res=[]; end=[]
    def rev(k):
        q=random.Random(i*7+k)
        with Session(e) as y:
            z=BitmapStore(y,sid)
            for u in us[k::2]:
                time.sleep(q.random()*.012)
                try: z.remove_tuple('...','user',u,'viewer','doc','d'); gone.append(u)
                except zanzibar.GraphIndexOwnsWrites: end.append('refused'); return
                except DBAPIError as p: end.append(type(p).__name__+str(p)[:90]); return
    def mk(h,dl):
        time.sleep(dl)
        with Session(e) as y:
            try:
                if h=='build': build_index(y,sid); g=Store(y,sid)
                elif h=='adopt': g,_=Store.adopt(y,sid)
                elif h=='open': g=Store(y,sid,schema=s)
                elif h=='openasync': g=Store(y,sid,sync=False)
                elif h=='hand':
                    w,rs=open_graph_index(y,sid); cur=ensure_cursor(y,sid,sid)
                    advance_index(y,cur,w,rs,DeltaProcessor(w,rs.compiled)); y.commit(); g=Store(y,sid)
                res.append((h,'ok'))
            except Exception as p: res.append((h,type(p).__name__+' '+str(p).split('\n')[0][:110])); y.rollback()
    ts=[threading.Thread(target=rev,args=(k,)) for k in (0,1)]
    hs=[how] if how!='two' else r.choice([['adopt','open'],['build','open'],['adopt','adopt'],['open','open'],['build','adopt']])
    ts+=[threading.Thread(target=mk,args=(h,r.random()*.05)) for h in hs]
    [t.start() for t in ts]; [t.join() for t in ts]
    c[(tuple(hs),tuple(sorted(res)))]+=1
    for z in end: c[z]+=1
    x.rollback()
    if any(k[1]=='ok' for k in res):
        with Session(e) as y:
            g=Store(y,sid); lag=g.lag()
            for u in us:
                if u in gone and g.check('...','user',u,'can','doc','d'): bad+=1; print('STALE',hs,u,'lag',lag)
                if u in gone and b.check('...','user',u,'can','doc','d'): bad+=1; print('STALE bitmap')
            g.catch_up() 
            for u in us: assert g.check('...','user',u,'can','doc','d')==(u not in gone)==b.check('...','user',u,'can','doc','d'),(hs,u,gone)
            try: b.remove_tuple('...','user','zz','viewer','doc','d'); assert 0
            except zanzibar.GraphIndexOwnsWrites: pass
    x.close()
print(url,'rounds',N,'stale',bad)
for k,v in sorted(c.items(),key=str): print('  ',v,k)
