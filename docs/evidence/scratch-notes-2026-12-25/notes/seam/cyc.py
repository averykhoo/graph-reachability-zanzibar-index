import sys,os,gc,functools,time,warnings,tempfile
warnings.simplefilter('ignore'); sys.path[:0]=[os.getcwd(),os.getcwd()+'/src']
import tests.test_tk347_interrupted_write as T
from pathlib import Path
from tests.dbengine import shared_engine
from sqlalchemy import event
import sqlite3
W=sys.argv[1] if len(sys.argv)>1 else 'block'
e=shared_engine(Path(tempfile.mkdtemp(dir='/tmp/claude-0/s/625499367457/scratchpad/notes/seam')),'x.db')
event.listen(e,'connect',lambda raw,_:raw.execute('PRAGMA busy_timeout=50'))
w=T.World(e); w.open(W); seen,_=w.hook.run(functools.partial(T.World.write,w)); w.close()
print(len(seen)); bad=[]
gc.collect(); gc.freeze(); gc.disable()
for at in range(1,len(seen)+1):
    w.open(W); gc.collect()
    w.hook.run(functools.partial(T.World.write,w),at)
    n=gc.collect(0) if 0 else 0
    gc.set_debug(gc.DEBUG_SAVEALL); gc.collect(); g=[x for x in gc.garbage]; gc.set_debug(0); gc.garbage.clear()
    cur=[x for x in g if isinstance(x,sqlite3.Cursor)]
    if cur:
        bad.append(at)
        if len(bad)==1:
            from collections import Counter
            print(at,seen[at-1],Counter(type(x).__name__ for x in g).most_common(30))
            for x in g:
                if type(x).__name__=='frame': print('  frame',x.f_code.co_qualname,x.f_lineno)
                if isinstance(x,BaseException): print('  exc',type(x),[type(r).__name__ for r in gc.get_referrers(x) if r is not g])
    del g,cur
    w.close(); gc.collect()
print(len(bad),bad[:20])
