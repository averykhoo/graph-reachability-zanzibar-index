"""What one check and one lookup cost on the finished file (SQLite)."""
import sys,sqlite3,time,random; from pyroaring import BitMap
d=sqlite3.connect(sys.argv[1]); subs=[(s,c) for s,c in d.execute('select subject,chunk from fwd')]; r=random.Random(1); q=r.sample(subs,2000)
t=time.process_time()
for s,c in q:
    z=d.execute('select objs from fwd where subject=? and chunk=?',(s,c)).fetchone()[0]; ((c<<16)|77) in BitMap.deserialize(z)
print('check: us CPU', round((time.process_time()-t)/2000*1e6,1)); L=sorted(len(x[0]) for x in d.execute('select objs from fwd')); print('forward row bytes median/p99/max',L[len(L)//2],L[len(L)*99//100],L[-1],'rows',len(L))
L=sorted(len(x[0]) for x in d.execute('select body from rev')); print('reverse block bytes median/p99/max',L[len(L)//2],L[len(L)*99//100],L[-1],'rows',len(L))
import reader; ks=[k for k,b in d.execute('select block,length(body) from rev')]; t=time.process_time()
for k in r.sample(ks,100): reader.rev_block(d.execute('select body from rev where block=?',(k,)).fetchone()[0])
print('decode a whole reverse block: ms CPU', round((time.process_time()-t)*10,2))
