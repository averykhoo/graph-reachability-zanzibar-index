"""Recount statements per timed call under the driver. argv: world db scale"""
import sys, os, json, re, itertools, contextlib, io, collections, time
from pathlib import Path
N=Path(os.environ['N']); world,db,scale=sys.argv[1:4]
from sqlalchemy import event
from benchmarks import atlassian_scale_bench as bench
C=bench.BitmapCell
seen=[]
LOG=Path((N/'pgdir').read_text().strip())/'log'
SKIP=re.compile(r'^\s*(BEGIN|COMMIT|ROLLBACK|SET TRANSACTION|SAVEPOINT|RELEASE)',re.I)
class T: n=0; other=collections.Counter()
def trace(sql):
    if SKIP.match(sql) : T.other[sql.split()[0]]+=1
    elif sql.startswith('--'): pass
    else: T.n+=1; 
def note(sql):
    last.append(sql)
last=[]
oseed=C.seed
def seed(self):
    oseed(self)
    if db=='sqlite':
        @event.listens_for(self.eng,'checkout')
        def co(d,r,p): d.set_trace_callback(trace)
C.seed=seed
pos=[0]
def mine():
    if db=='sqlite': return T.n
    time.sleep(0.02)
    with LOG.open() as fh:
        fh.seek(pos[0]); 
        for line in fh:
            m=re.search(r'LOG:  statement: (.*)',line)
            if m and f'pid={PID}' in line:
                trace(m.group(1))
        pos[0]=fh.tell()
    return T.n
PID=None
ocall=C.call; tag=[None]
def call(self,fn):
    a=mine(); o0=sum(T.other.values()); s,n,g=ocall(self,fn); b=mine(); 
    import inspect
    who=sys._getframe(1); who=who.f_code.co_name if who.f_code.co_name!='<listcomp>' else who.f_back.f_code.co_name
    if who=='repeat': who+=':'+sys._getframe(2).f_code.co_name+':'+str(fn.__code__.co_firstlineno)
    seen.append((who,n,b-a,sum(T.other.values())-o0)); return s,n,g
C.call=call
if db=='pg':
    # tag this process's connections
    os.environ['PGAPPNAME']='recount'
    import psycopg2
    class _P: pass
    c=psycopg2.connect('postgresql://postgres@127.0.0.1:55796/vb'); c.autocommit=True
    c.cursor().execute("alter system set log_statement='all'"); c.cursor().execute("alter system set log_line_prefix='pid=%a '"); c.cursor().execute('select pg_reload_conf()'); c.close(); time.sleep(1)
    PID='recount'; pos[0]=LOG.stat().st_size
out=N/f'count-{world}-{db}.jsonl'; out.unlink(missing_ok=True)
a=['b','--out',str(out),'--dbdir',str(N/'db'),'--world',world,'--scale',scale,'--users','200','--checks','700','--check-rounds','1','--write-reps','3','--lookup-reps','2','--free-floor-mb','1','--disk-floor-mb','1','--db',db,'--backend','bitmap']
if db=='pg': a+=['--dsn','postgresql+psycopg2://postgres@127.0.0.1:55796/vb']
sys.argv=a
with contextlib.redirect_stdout(io.StringIO()): rc=bench.main()
d=collections.defaultdict(list)
for w,n,m,o in seen: d[w].append((n,m,o))
print(world,db,'rc',rc)
for w,x in d.items(): print(f'{w:28} calls={len(x):4} bench={x[:3]} mismatched={sum(n!=m for n,m,_ in x)} ex={[q for q in x if q[0]!=q[1]][:3]}')
if db=='pg':
    c=psycopg2.connect('postgresql://postgres@127.0.0.1:55796/vb'); c.autocommit=True
    c.cursor().execute("alter system reset all"); c.cursor().execute('select pg_reload_conf()'); c.close()
