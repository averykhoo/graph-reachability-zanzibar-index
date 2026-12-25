"""creation races: BitmapStore / Store / TupleSource / SetEngine, same or other schema, processes. args url rounds"""
from cm import *
import multiprocessing as mp
def work(url,sid,k,at,q):
    e=eng(url,tmo=20); x=Session(e); time.sleep(max(0,at-time.time()))
    s=S2 if k=='other' else S1
    try:
        if k=='graph': b=Store(x,sid,schema=s)
        else: b=BitmapStore(x,sid,schema=s)
        got='open'
        try: b.add_tuple('...','user',f'p{os.getpid()}','viewer','doc','d'); got='wrote'
        except zanzibar.GraphIndexOwnsWrites: got='owned'
    except Exception as z: got=type(z).__name__+(' '+str(z)[:60] if isinstance(z,RuntimeError) else '')
    q.put((k,got))
if __name__=='__main__':
    url,N=sys.argv[1],int(sys.argv[2]); e=eng(url,fresh=True,poolclass=NullPool); c=collections.Counter()
    r=random.Random(5)
    for i in range(N):
        ks=r.choice([['bm']*4,['bm','bm','other','other'],['bm','bm','graph'],['bm']*5]); q=mp.Queue(); at=time.time()+.9
        ps=[mp.Process(target=work,args=(url,f'c{i}',k,at+r.random()*.004,q)) for k in ks]; [p.start() for p in ps]; res=sorted(q.get() for _ in ps); [p.join() for p in ps]
        c[str(collections.Counter(res))]+=1
        with Session(e) as x:
            if wm(e,f'c{i}') is None: assert all(k=='graph' or g.startswith('RuntimeError') for k,g in res),res; build_bitmap_view(x,f'c{i}')
            b=BitmapStore(x,f'c{i}'); b.catch_up(); b.verify()
            st=stored(e,f'c{i}'); assert len(st)==sum(g=='wrote' for _,g in res),(res,st)
            assert replay(logof(e,f'c{i}'))[-1][1]==st
    print(url); [print('  ',v,k) for k,v in c.items()]
