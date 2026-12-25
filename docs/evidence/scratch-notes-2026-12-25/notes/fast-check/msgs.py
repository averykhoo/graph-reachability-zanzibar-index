"""per write: events as the author counts them, and the statements the server really received (its log)."""
import sys, os; EV=os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[EV]
import re, bench; v,world,db,log=sys.argv[1:5]; w=bench.World(v,world,db)
from sqlalchemy import text
def size(): return os.path.getsize(log)
for kind,ops in bench.writes(world).items():
    for step,todo in (('do',ops),('undo',bench.back(ops))):
        w.count=0; a=size(); w.write(todo); c=w.count; import time; time.sleep(.3)
        with open(log,'rb') as f: f.seek(a); t=f.read().decode('utf8','replace')
        st=re.findall(r'LOG:  statement: (.*)',t); up=sum('UPDATE' in x for x in st)
        print(v,world,kind,step,'counted',c,'server received',len(st),'of which UPDATE',up,flush=True)
w.close()
