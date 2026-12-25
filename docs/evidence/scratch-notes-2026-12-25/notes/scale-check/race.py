"""two writers (adds and removals, family rows, some rollbacks) and one reader; real chunk sizes; model kept under the same lock order"""
import sys,os,random,threading,collections,warnings; warnings.simplefilter('ignore')
R=os.getcwd(); sys.path[:0]=[R,R+'/tests',R+'/benchmarks']
from sqlalchemy import text
from sqlmodel import Session
from benchmarks import closure_sets as C, closure_sets_check as K
from zanzibar.graphindex.models import IndexStore
url=sys.argv[1]; en=K.engine(url,'a')
with Session(en) as s: s.add(IndexStore(id='i',description='')); s.commit()
c=en.raw_connection(); C.create(c.cursor(),True); c.commit(); c.close()
model={}; st=collections.Counter(); stop=False; err=[]
subs=[1,2,3,65535,65536,65537,131072]; objs=[4094,4095,4096,4097,8191,8192,12000]
def w(me):
    r=random.Random(me)
    try:
        for k in range(150):
            with Session(en) as s:
                x=C.Reach(s.connection(),'i'); x.lock(); ch={}
                for _ in range(r.randint(1,12)):
                    p=(r.choice(subs),r.choice(objs)); d,q=model.get(p,(0,0))
                    if q and r.random()<.5: ch[p]=(-d,-q)
                    else: a=r.randint(0,2); ch[p]=(a,a+r.randint(0 if a else 1,3))
                f=x.apply(ch); st['tx']+=1
                if r.random()<.3: s.rollback(); st['rolled back']+=1; continue
                for p,(d,q) in ch.items():
                    a,b=model.get(p,(0,0)); model[p]=(a+d,b+q)
                    if not b+q: del model[p]
                s.commit(); st['pairs changed']+=len(ch)       # model touched before the lock is released
    except Exception as e: err.append(repr(e)[:300])
def rd():
    try:
        while not stop:
            with Session(en) as s:
                s.connection(execution_options={'isolation_level':'REPEATABLE READ'}); a,b,_=C.Reach(s.connection(),'i').everything(); st['snapshots']+=1
                if set(a)!=b: st['TORN']+=1
                s.rollback()
    except Exception as e: err.append('reader '+repr(e)[:300])
T=[threading.Thread(target=w,args=(m,)) for m in (1,2)]; q=threading.Thread(target=rd); q.start(); [t.start() for t in T]; [t.join() for t in T]; stop=True; q.join()
with Session(en) as s: a,b,_=C.Reach(s.connection(),'i').everything()
print('final equal',a==model,'both tables',set(a)==b,'pairs',len(a),dict(st),err)
