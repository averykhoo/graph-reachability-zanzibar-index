"""The blocks hold exactly the pairs the comparison sink saw, in both directions."""
import sqlite3, os, sys
from cmpx import *; from sinks import Blocks; import reader
import atlassian_scale_gen as G
P='/tmp/claude-0/s/625499367457/scratchpad/notes/scale-builder/data/t3.db'
def chk(schema,rows,owc=frozenset()):
    rs=parse_openfga_schema(schema,object_wildcard_shapes=owc) if owc else parse_openfga_schema(schema)
    k=Collect(); Builder(rs,rs.schema_info,k).build(rows)
    if os.path.exists(P): os.remove(P)
    q=Blocks(P); b=Builder(rs,rs.schema_info,q).build(rows)
    db=sqlite3.connect(P); e={}
    for kk,body in db.execute('select * from rev'): e.update(reader.edges_into(b,kk,body))
    f={(s,o) for s,c,z in db.execute('select * from fwd') for o in reader.BitMap.deserialize(z)}
    r={}
    for kk,body in db.execute('select * from res'):
        t,ix=json.loads(zlib.decompress(body)); r.update({(kk<<12)|lo:tuple(map(tuple,t[i]))+(1,) for lo,i in ix})
    n={i:(q.dout.get(i,0)) for i in b.exists}
    return e==k.e, f==set(k.e), r==k.r, all(n[i]==k.dout.get(i,0) for i in n), len(e)
import json, zlib, sinks
if __name__=='__main__':
    for w,f,pr in (('jira',.0003,'open'),('jira',.0003,'scoped'),('confluence',.001,'open')):
        print(w,pr,chk(G.schema_text(w),list(G.generate(G.make_world(w,f,profile=pr)))))
    sinks.SMALL=1
    for n,s,o,t,g in T._CORPORA: print(n,chk(s,t,o))
    import sb; sb.CHUNK_BITS=16
