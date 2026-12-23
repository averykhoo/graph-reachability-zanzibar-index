"""rows by table per single write on a tiny jira world, plus path count distribution (counts only)"""
import sys, collections, signal
signal.alarm(170)
W='/tmp/claude-0/s/625499367457/scratchpad/wtroar'
sys.path[:0]=[W+'/src',W]
from sqlalchemy import event, text
from sqlmodel import SQLModel, Session, create_engine
import benchmarks.atlassian_scale_gen as gen
from benchmarks.atlassian_scale_bench import seed, Writer
from zanzibar.store.build import build_index
from zanzibar.graphindex.processor import DeltaProcessor
users,f=int(sys.argv[1]),float(sys.argv[2])
w=gen.make_world('jira',f,profile='team',n_users=users,issue_mult=float(sys.argv[3]))
e=create_engine('sqlite://')
n=seed(e,'src',gen.schema_text('jira'),gen.generate(w)); print('tuples',n,w.counts)
s=Session(e)
_,be,rs=build_index(s,'src',index_store_id='gidx',bulk=True)
proc=DeltaProcessor(be,rs.compiled)
from zanzibar.graphindex.core import ReachabilityIndex as RI
depth=[0]
_o=RI._add_direct_edge_unsafe
def _w(*a,**k):
    depth[0]+=1; stm[('call','direct_edge')]+=1
    try: return _o(*a,**k)
    finally: depth[0]-=1
RI._add_direct_edge_unsafe=_w
def snap(): return {(a,b):(c,d) for a,b,c,d in s.execute(text('select subject_id,object_id,direct_edge_count,indirect_edge_count from zanzibar_edge'))}
print('edges',s.execute(text('select count(*), sum(derived), sum(direct_edge_count>0) from zanzibar_edge')).one())
print('path count hist',s.execute(text("select min(indirect_edge_count,9) c,count(*) from zanzibar_edge group by 1")).all())
print('by object shape',s.execute(text("select n.type||'#'||n.predicate, count(*), max(indirect_edge_count) from zanzibar_edge e join zanzibar_node n on n.id=e.object_id group by 1 order by 2 desc limit 14")).all())
stm=collections.Counter(); rec=collections.Counter()
@event.listens_for(e,'before_cursor_execute')
def b(c,cur,st,params,ctx,many):
    t=st.split(None,1)[0].upper()
    tab=next((x for x in ('zanzibar_edge','zanzibar_delta_outbox','zanzibar_residue_ref','zanzibar_residue','zanzibar_node') if x in st),'other')
    stm[(t,tab)]+=1; stm[('phase','closure' if depth[0] else 'rest')]+=1
    if t in('INSERT','UPDATE','DELETE'): rec[(t,tab)]+=(len(params) if many else max(1,st.count('), (')+1 if t=='INSERT' else 1))
for nm in ('_reconcile','_reconcile_subject'):
    o=getattr(DeltaProcessor,nm)
    def mk(o,nm):
        def g(*a,**k):
            stm[('call',nm)]+=1; return o(*a,**k)
        return g
    setattr(DeltaProcessor,nm,mk(o,nm))
wr=Writer('graph',be,s,rs,proc); ix=w.index
u=ix.users

from pyroaring import BitMap
E=s.execute(text('select subject_id,object_id,direct_edge_count,indirect_edge_count from zanzibar_edge')).all()
for nm,pos in (('subject->objects',(0,1)),('object->subjects',(1,0))):
    for lab,mp in (('as is',lambda x:x),('scattered control',lambda x:(x*2654435761)%(1<<32))):
        b=collections.defaultdict(list)
        for r in E: v=mp(r[pos[1]]); b[(r[pos[0]],v>>16)].append(v&65535)
        z=[len(BitMap(v).serialize()) for v in b.values()]
        print(nm,lab,'rows',len(E),'blobs',len(b),'payload bytes',sum(z),'bytes/pair',round(sum(z)/len(E),2),'pairs/blob',round(len(E)/len(b),1))
