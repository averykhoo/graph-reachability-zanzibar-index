import sys,time,resource,warnings; warnings.simplefilter('ignore')
import benchmarks.atlassian_scale_gen as G
from zanzibar.graphindex.closure_stream import ClosureBuilder,everybody
from zanzibar.schema import parse_openfga_schema
w,f,prof=sys.argv[1],float(sys.argv[2]),sys.argv[3]
rs=parse_openfga_schema(G.schema_text(w)); n=0
class S:
    pairs_=0;objs=0;res=0
    def pairs(s,node,pl,d): s.pairs_+=len(everybody(pl)); s.objs+=1
    def residue(s,*a): s.res+=1
    def restart(s): s.pairs_=0
kw=dict(profile=prof) if w=='jira' else {}
c=time.process_time(); facts=list(dict.fromkeys(G.generate(G.make_world(w,f,**kw)))); g=time.process_time()-c
k=S(); c=time.process_time(); b=ClosureBuilder(rs,rs.schema_info); b.load(facts); l=time.process_time()-c; b.run(k); t=time.process_time()-c
print(w,prof,f,'tuples',len(facts),'pairs',k.pairs_,'nodes',len(b.exists),'residues',k.res,f'gen {g:.1f} load {l:.1f} build {t:.1f}s peak {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss>>10} MB {t*1e6/k.pairs_:.2f} us/pair',flush=True)
