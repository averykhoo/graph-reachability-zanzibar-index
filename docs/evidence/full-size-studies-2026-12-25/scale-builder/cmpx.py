"""Exact equality of the prototype with the shipped builder (or, on a recursive schema, the shipped incremental load)."""
import sys, warnings, time; warnings.simplefilter('ignore')
W='/tmp/claude-0/s/625499367457/scratchpad/wtsb'
sys.path[:0]=[W+'/benchmarks',W+'/tests',W]
from sqlmodel import SQLModel, Session, create_engine, insert
import zanzibar.store.build as B
from zanzibar.store import build_index
from zanzibar.setengine.models import RelationTuple
from zanzibar.schema import parse_openfga_schema
import test_bulk_build as T
from sb import Builder, Unsupported
from sinks import Collect
def shipped(schema, owc, raws, bulk=True, via_source=True):
    en=create_engine('sqlite:///:memory:'); SQLModel.metadata.create_all(en)
    with Session(en) as s:
        rows=T._seed_source(s,'src',schema,owc,raws) if via_source else None
        if not via_source:
            T.save_schema(s,'src',schema,owc)
            s.execute(insert(RelationTuple),[dict(store_id='src',subject_predicate=a,subject_type=b,subject_name=c,relation=d,object_type=e,object_name=f) for a,b,c,d,e,f in raws]); s.commit(); rows=raws
        rep=build_index(s,'src',index_store_id='i',bulk=bulk)
        return [tuple(r) if isinstance(r,tuple) else (r.subject_predicate,r.subject_type,r.subject_name,r.relation,r.object_type,r.object_name) for r in rows], T._nodes_proj(s,'i'),T._edges_proj(s,'i'),T._residues_proj(s,'i'),rep.constructor
def compare(schema, owc, raws, via_source=True, ver=None, bulk=True):
    rows,n,e,r,c=shipped(schema,owc,raws,bulk,via_source)
    rs=parse_openfga_schema(schema,object_wildcard_shapes=owc or None) if owc else parse_openfga_schema(schema)
    k=Collect(); b=Builder(rs,rs.schema_info,k).build(rows)
    out=[]
    if ver is None: ver = c=='bulk'
    if not ver: r={a:(x[0],x[1],x[2],1) for a,x in r.items()}
    for nm,a,z in (('nodes',n,k.nodes),('edges',e,k.edges_),('residues',r,k.res)):
        if a!=z:
            d=[(q,a.get(q),z.get(q)) for q in set(a)|set(z) if a.get(q)!=z.get(q)]
            out.append((nm,len(d),sorted(d,key=repr)[:4]))
    return out,(len(rows),len(n),len(e),len(r),c,dict(b.st))
if __name__=='__main__':
    print(T.CORPORA[0][:1] if hasattr(T,'CORPORA') else '')
