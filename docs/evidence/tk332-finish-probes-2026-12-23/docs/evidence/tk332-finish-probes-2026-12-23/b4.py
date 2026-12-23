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
w=gen.make_world('jira',f,profile='team',n_users=users,issue_mult=0.05)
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
import random; r=random.Random(1)
ordinary=[p for p,k in enumerate(ix.proj_kind) if k=='ordinary']
p=ordinary[0]; g=sorted(ix.proj_teams[p])[0]; mem=sorted(ix.group_users[g]); out=[x for x in ix.users if x not in ix.group_users[g]][0]
iss=lambda P,T,a,b:[('add',('...','project',f'P{P}','project','ticket',T)),('add',('...','user',a,'reporter','ticket',T)),('add',('...','user',b,'assignee','ticket',T))]
print('issues in P',p,ix.proj_range[p],'team',g,len(mem))
ops=[('add_ordinary_issue',iss(p,'TW',mem[0],mem[1])),('add_public_issue',iss(ix.pub_project,'TP',mem[0],mem[1])),
 ('add_team_member',[('add',('...','user',out,'member','group',g))]),('revoke_team_member',[('remove',('...','user',mem[2],'member','group',g))])]
for nm,o in ops:
    stm.clear();rec.clear()
    wm=s.execute(text('select max(id) from zanzibar_delta_outbox')).scalar()
    A=snap(); stm.clear(); wr.apply(o); st0=dict(stm); B=snap(); stm.clear(); stm.update(st0)
    print('==',nm); print('  stmts',sum(v for k,v in stm.items() if k[0] not in('call','phase')),dict(stm)); D=[k for k in A.keys()|B.keys() if A.get(k)!=B.get(k)]
    print('  closure rows changed net',len(D),'flips',len(A.keys()^B.keys()),'subj blobs',len({(a,b>>16) for a,b in D}),'obj blobs',len({(b,a>>16) for a,b in D}))
    q="select count(*),count(distinct subject_node_id),count(distinct object_node_id),count(distinct subject_node_id||'/'||object_node_id) from zanzibar_delta_outbox where id>:w"
    print('  outbox rows, distinct subj, distinct obj, pairs',s.execute(text(q),dict(w=wm)).one())
    print('  outbox by kind',s.execute(text("select case when instr(object_predicate,'.')>0 then 'leaf' else object_type||'#'||object_predicate end, action, count(*) from zanzibar_delta_outbox where id>:w group by 1,2 order by 3 desc limit 10"),dict(w=wm)).all(),flush=True)
