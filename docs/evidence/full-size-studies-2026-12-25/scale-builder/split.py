"""CPU of the closure alone (nothing kept) beside CPU with the blocks written; and with one feature off at a time."""
import sys,sqlite3,time,warnings; warnings.simplefilter('ignore'); sys.path.insert(0,'/tmp/claude-0/s/625499367457/scratchpad/wtsb/benchmarks')
from atlassian_scale_gen import make_world,generate,schema_text; from zanzibar.schema import parse_openfga_schema
from sb import Builder; from sinks import Blocks
class Null:
    def __init__(s): s.st={'pairs':0}
    def node_in(s,o,r): pass
    def edges(s,o,p,d): s.st['pairs']+=len(p[0])
    def derived(s,o,S): s.st['pairs']+=len(S)
    def residue(s,*a): pass
    def finish(s,b): pass
if __name__!='__main__': sys.argv=['x','jira','0','open']
w,f,p=sys.argv[1],float(sys.argv[2]),sys.argv[3]; rows=list(generate(make_world(w,f,profile=p))); rs=parse_openfga_schema(schema_text(w))
for n,k in () if __name__!='__main__' else (('closure only',Null()),('with blocks',Blocks())):
    b=Builder(rs,rs.schema_info,k); t=time.process_time(); b.load(rows); a=time.process_time(); b.plan(); b.inst_types=set(); b.layout(); c=time.process_time(); b.run(); print(w,f,p,n,'load',round(a-t,1),'order+ids',round(c-a,1),'run',round(time.process_time()-c,1),k.st['pairs'],flush=True)
