import sys, time, resource, warnings, json, os; warnings.simplefilter('ignore')
sys.path.insert(0, os.path.join(os.getcwd(), 'benchmarks'))
import sqlite3
from atlassian_scale_gen import schema_text
from zanzibar.schema import parse_openfga_schema
from sb import Builder; from u_sink import InPlace
world,src=sys.argv[1:3]; out=sys.argv[3] if len(sys.argv)>3 else None
if out and os.path.exists(out): os.remove(out)
def rss(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024
def cpu(): return round(time.process_time(),1)
CAP=int(os.environ.get('CAP','2800'))
rs=parse_openfga_schema(schema_text(world))
def prog(d,n,b):
    u=b.sink.u; print(f'  {d}/{n} cpu {cpu()} rss {rss()} pairs {b.sink.st["pairs"]:,} in rows {u["in_rows"]:,} {u["in_bytes"]>>20}MB out rows {u["out_rows"]:,} {u["out_bytes"]>>20}MB',flush=True)
    if rss()>CAP: print('memory cap'); os._exit(2)
b=Builder(rs,rs.schema_info,InPlace(out),progress=prog)
b.load(sqlite3.connect(src).execute('select sp,st,sn,rel,ot,onm from t order by id')); b.plan(); b.inst_types=set(); b.layout(); print('layout',cpu(),rss(),flush=True)
b.run()
if out:
    import pickle; pickle.dump({'base':b.base,'cnt':list(b.cnt),'types':dict(b.types)}, open(out+'.layout','wb'))
print(json.dumps({**{k:v for k,v in b.sink.st.items()},**b.sink.u,'hist_log2_bytes':dict(sorted(b.sink.hist.items())),'cpu':cpu(),'peak_mb':rss(),'file':os.path.getsize(out) if out else 0}))
