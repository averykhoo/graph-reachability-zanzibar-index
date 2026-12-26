import sys,os,gc,functools,warnings,tempfile
warnings.simplefilter('ignore'); sys.path[:0]=[os.getcwd(),os.getcwd()+'/src']
import tests.test_tk347_interrupted_write as T
from pathlib import Path
from tests.dbengine import shared_engine
from sqlalchemy import event
import sqlite3
W='block'
e=shared_engine(Path(tempfile.mkdtemp(dir='/tmp/claude-0/s/625499367457/scratchpad/notes/seam')),'x.db')
@event.listens_for(e,'before_cursor_execute')
def f(c,cur,s,*a):
    if 'busy_timeout' not in s: c.connection.driver_connection.execute('PRAGMA busy_timeout=50').close()
w=T.World(e); w.open(W); seen,_=w.hook.run(functools.partial(T.World.write,w)); w.close()
print(len(seen))

def probe():
    c=sqlite3.connect(e.url.database,timeout=0)
    try: c.execute('BEGIN IMMEDIATE'); c.rollback(); return False
    except sqlite3.OperationalError: return True
    finally: c.close()



import types
at=33
w.open(W); w.hook.run(functools.partial(T.World.write,w),at); gc.collect()
print(probe())

G=globals()
def refs(o,skip=()):
    return [r for r in gc.get_referrers(o) if r is not G and not isinstance(r,list) and not (isinstance(r,types.FrameType) and r.f_code.co_name in('refs','<module>','<listcomp>'))]
for o in [o for o in gc.get_objects() if isinstance(o,(KeyboardInterrupt,sqlite3.Cursor))]:
    print(type(o).__name__)
    for r in refs(o):
        print('  ',type(r).__name__,getattr(getattr(r,'f_code',None),'co_qualname',''),getattr(r,'f_lineno',''),list(r)[:4] if isinstance(r,dict) else '')
        for q in refs(r): print('       ',type(q).__name__,getattr(getattr(q,'f_code',None),'co_qualname',''),getattr(q,'f_lineno',''),str(list(q)[:4])[:90] if isinstance(q,dict) else '')
