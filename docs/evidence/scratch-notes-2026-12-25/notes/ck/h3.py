# races: python h3.py kind secs seed mode ; mode own | graph
from common import *
import threading,time,traceback,collections,bisect
kind,secs,seed,mode=sys.argv[1],float(sys.argv[2]),int(sys.argv[3]),sys.argv[4]
e=engine(kind,**({'pool':NullPool} if kind!='pg' else {}))
if kind=='pg': e=create_engine(PG,isolation_level='READ COMMITTED',pool_size=40,connect_args={'options':'-c lock_timeout=20000'})
r0=random.Random(seed); sch=good_schema(r0); sid=f'r{seed}'
with Session(e) as s:
    BitmapStore(s,sid,schema=sch); BitmapStore(s,'other',schema=sch)
    if mode=='graph': build_index(s,sid)
stop=time.time()+secs; errs=[]; seen=collections.Counter(); reads=[]; toks=[]
def guard(f):
    def g(*a):
        try: f(*a)
        except BaseException as x: errs.append(''.join(traceback.format_exception(x))[-1800:])
    return g
@guard
def writer(i,name,cls):
    r=random.Random(seed*100+i)
    with Session(e) as s:
        w=cls(s,name) if cls is BitmapStore else cls(s,name,paranoia=False); mine=[]
        while time.time()<stop:
            try:
                if mine and r.random()<.48:
                    t=mine.pop(r.randrange(len(mine))); k=w.remove_tuple(*t)
                else:
                    t=rtuple(r); k=w.add_tuple(*t); mine.append(t)
                if name==sid: 
                    toks.append(k)
                    if r.random()<.2 and cls is BitmapStore: 
                        lo=w.watermark(); assert lo>=k
                seen['w']+=1
            except zanzibar.AdmissionRejected: seen['rej']+=1
            except Exception as x:
                if 'locked' in str(x): seen['locked']+=1
                else: raise
@guard
def reader(i):
    r=random.Random(seed*100+50+i)
    with Session(e) as s:
        b=BitmapStore(s,sid)
        while time.time()<stop:
            k=toks[-1] if toks and r.random()<.5 else None
            try:
                lo=max(b.watermark(),k or 0) if k is None else k
                surf=r.choice(['many','lookup','rev','expand'])
                q=r.choice([g for g in GRID if g[2]!='*'])
                if surf=='many': got=b.check_many(GRID,at_least=k)
                elif surf=='expand': x=b.expand(*q[3:],at_least=k); got=(x.keys,x.markers,x.excluded_keys)
                else:
                    L=b.lookup(*q[:3],at_least=k) if surf=='lookup' else b.lookup_reverse(*q[3:],at_least=k)
                    got=(b.result_keys(L),L.markers,b.excluded_keys(L))
                hi=b.watermark(); reads.append((lo,hi,surf,q,got))
            except zanzibar.StaleLookupIds: seen['stale']+=1
            except zanzibar.ZanzibarError as x: seen[type(x).__name__]+=1; seen[str(x)[-160:]]+=1
@guard
def rebuilder(i):
    r=random.Random(i)
    with Session(e) as s:
        while time.time()<stop:
            time.sleep(r.random()*float(os.environ.get('RB','.15')))
            try: build_bitmap_view(s,sid); seen['rebuild']+=1
            except Exception as x:
                if 'locked' in str(x): seen['locked']+=1
                else: raise
@guard
def follower(i):
    with Session(e) as s:
        b=BitmapStore(s,sid)
        while time.time()<stop:
            try: seen['caught']+=b.catch_up(batch=1+i%3)
            except Exception as x:
                if 'locked' in str(x): seen['locked']+=1
                else: raise
            time.sleep(.002)
W=[threading.Thread(target=writer,args=(i,sid,BitmapStore if mode=='own' else Store)) for i in range(3 if mode=='own' else 2)]
W+=[threading.Thread(target=writer,args=(9,'other',BitmapStore))]
W+=[threading.Thread(target=reader,args=(i,)) for i in range(3)]+[threading.Thread(target=rebuilder,args=(i,)) for i in range(2)]
W+=[threading.Thread(target=follower,args=(i,)) for i in range(2)]
[t.start() for t in W]; [t.join(120) for t in W]; assert not any(t.is_alive() for t in W),'hung'
for x in errs[:3]: print(x)
state(e,sid)  # replays log == tuples
with Session(e) as s:
    rows=s.execute(select(LOG.c.id,LOG.c.op,*[LOG.c[c] for c in COL]).where(LOG.c.store_id==sid).order_by(LOG.c.id)).all()
    b=BitmapStore(s,sid); v=b.verify()
ids=[x[0] for x in rows]; pre=[frozenset()]
for x in rows: pre.append(pre[-1]|{tuple(x[2:])} if x[1]=='ADD' else pre[-1]-{tuple(x[2:])})
bad=facts=0; r0.shuffle(reads); t0=time.time()
def ok(surf,q,got,T):
    if surf=='many': return got==truth(sch,T)
    W=dict(zip(GRID,truth(sch,T))); K,M,X=got
    if surf=='lookup': return all(((g[4],g[5],g[3]) in K or ((g[4],g[3]) in M and (g[4],g[5],g[3]) not in X))==W[g] for g in GRID if g[:3]==q[:3])
    return all(((g[1],g[2],g[0]) in K or ((g[1],g[0]) in M and (g[1],g[2],g[0]) not in X))==W[g] for g in GRID if g[3:]==q[3:] and g[2]!='*')
n=0;width=0
for lo,hi,surf,q,got in reads:
    if time.time()-t0>60: break
    a,z=bisect.bisect_right(ids,lo),bisect.bisect_right(ids,hi); n+=1; width+=z-a+1
    if not any(ok(surf,q,got,pre[j]) for j in range(a,z+1)): bad+=1; print('BAD',lo,hi,surf,q) if bad<4 else 0
    facts+=len(GRID) if surf=='many' else 12
print(kind,mode,seed,'errs',len(errs),'BAD',bad,'reads judged',n,'of',len(reads),'mean window',round(width/max(n,1),1),'facts',facts,'log',len(rows),'agree',v,dict(seen))
