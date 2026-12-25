"""adopt / build beside a FIRST Store open and beside live Store/TupleSource writers: errors? args url rounds"""
from cm import *
import threading
url,N=sys.argv[1],int(sys.argv[2]); e=eng(url,fresh=True,pool_size=20); c=collections.Counter(); r=random.Random(3)
for i in range(N):
    sid=f'd{i}'
    with Session(e) as x: BitmapStore(x,sid,schema=S1).add_tuple('user:a','viewer','doc:d')
    out=[]; bar=threading.Barrier(2)
    def go(k,dl):
        with Session(e) as y:
            y.connection(); y.rollback(); bar.wait(); time.sleep(dl)
            try:
                if k=='adopt': Store.adopt(y,sid)
                elif k=='build': build_index(y,sid)
                else: Store(y,sid)
                out.append((k,'ok'))
            except Exception as z: out.append((k,type(z).__name__+' '+str(z).split('\n')[0][:80]))
    p=[threading.Thread(target=go,args=(k,r.random()*.03)) for k in (['adopt','build'][i%2],'open')]
    [t.start() for t in p]; [t.join() for t in p]; c[tuple(sorted(out))]+=1
for k,v in c.items(): print(v,k)
