import sys,warnings; warnings.simplefilter('ignore')
sys.path.insert(0,'benchmarks')
from atlassian_scale_gen import schema_text
from zanzibar.schema import parse_openfga_schema
import zanzibar.schema as z
for w in ('jira','confluence'):
    rs=parse_openfga_schema(schema_text(w))
    rs=rs[0] if isinstance(rs,tuple) else rs
    print(w,type(rs)); c=rs.compiled
    print([len(s) for s in c.strata]); print(c.sccs)
    si=getattr(rs,'schema_info',None); print(si)
    for s in c.strata:
        for k in s:
            p=c.plans[k]; print(k); 
            for sp,n in zip(p.leaves,p.leaf_nodes): print('    ',sp.kind,sp.predicate,'+' if sp.positive else '-',n)
