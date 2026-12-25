import sys, time, resource, warnings, json, os; warnings.simplefilter('ignore')
sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/wtsb/benchmarks')
import sqlite3
from atlassian_scale_gen import schema_text
from zanzibar.schema import parse_openfga_schema
from sb import Builder; from sinks import Blocks
world,src=sys.argv[1:3]; out=sys.argv[3] if len(sys.argv)>3 else None
if out and os.path.exists(out): os.remove(out)
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024
def cpu(): return round(time.process_time(),1)
CAP=int(os.environ.get('CAP','4000'))
rs=parse_openfga_schema(schema_text(world)); print('idle rss',rss(),flush=True)
def prog(d,n,b):
    s=b.sink.st; print(f'  {d}/{n} cpu {cpu()} rss {rss()} pairs {s["pairs"]:,} rev {s["rev_bytes"]>>20}MB fwd {s["fwd_bytes"]>>20}MB open rev {len(b.sink.rev)} S {len(b.S)} M {len(b.M)}',flush=True)
    if rss()>CAP: print('memory cap'); os._exit(2)
b=Builder(rs,rs.schema_info,Blocks(out),progress=prog)
b.load(sqlite3.connect(src).execute('select sp,st,sn,rel,ot,onm from t order by id')); print('load',cpu(),rss(),flush=True)
b.plan(); print('plan',cpu(),rss(),flush=True)
b.inst_types=set(); b.layout(); print('layout',cpu(),rss(),flush=True)
b.run(); print('run',cpu(),rss())
print(json.dumps({**b.st,**b.sink.st,'max_id':b.max_id,'cpu':cpu(),'peak_mb':rss(),'file':os.path.getsize(out) if out else 0}))
