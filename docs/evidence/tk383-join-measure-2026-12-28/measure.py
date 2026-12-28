from common import *
import collections, cProfile, pstats, io, json
from pathlib import Path
from sqlalchemy import event
from zanzibar import Store
from zanzibar.graphindex import processor as P, blocks as B, overlay as O
fs.load_models()
scale=sys.argv[1]; mode=sys.argv[2] if len(sys.argv)>2 else 'count'
src=Path(D)/f'conf{scale}.db'; db=Path(D)/f'run{scale}{mode}.db'; shutil.copy(src,db)
w=world(float(scale)); collections.deque(gen.generate(w),0); eng=engine(db)
C=collections.Counter(); T=collections.Counter(); stack=[]
def timed(cls,name,label=None):
    f=getattr(cls,name); label=label or name
    def g(*a,**k):
        C[label]+=1; t=time.process_time(); stack.append(0.0)
        try: return f(*a,**k)
        finally:
            dt=time.process_time()-t; inner=stack.pop(); T[label]+=dt-inner
            if stack: stack[-1]+=dt
    setattr(cls,name,g)
P_=P.DeltaProcessor
for n in ['_map_deltas_to_keys','_fan_out_bumped','_evaluate_stratum','_solve_scc','_solve_cycle','_reconcile','_reconcile_subjects','_record_answers','_declare','_write_derived_people','_write_derived','_store_residue','_gc_public_node','_gc_subject_node','_scc_dependents','_scc_inputs','run_cascade','_clear_derived_key']:
    if hasattr(P_,n): timed(P_,n)
timed(P._SetContext,'__init__','SetContext')
from zanzibar.graphindex import pairsets
timed(pairsets.PairSets,'apply','PairSets.apply')
for n in ['send','find','read_block','read_into','read_out','read_records','load_nodes','_select_nodes']:
    if hasattr(O.Overlay,n): timed(O.Overlay,n,'ov.'+n)
# what the write visits
visited=collections.Counter(); changedkeys=collections.Counter(); scopesz=collections.Counter()
f=P_._reconcile
def rec(self,t,r,n):
    visited[(t,r)]+=1
    out=f(self,t,r,n)
    if out: changedkeys[(t,r)]+=1
    return out
P_._reconcile=rec
ff=P_._evaluate_stratum
def es(self,scopes):
    for k,s in scopes.items():
        visited[(k[0],k[1],'block')]+=1; scopesz['all' if s is None else len(s)]+=1
    return ff(self,scopes)
P_._evaluate_stratum=es
mm=P_._map_deltas_to_keys
def md(self,rows):
    C['outbox_rows_heard']+=len(rows); return mm(self,rows)
P_._map_deltas_to_keys=md
fsw=P_._solve_scc
def ss(self,sid,sch):
    C['scc_scheduled']+=len(sch); return fsw(self,sid,sch)
P_._solve_scc=ss
nstmt=[0]
@event.listens_for(eng,'before_cursor_execute')
def bc(*a): nstmt[0]+=1
def snapshot():
    with eng.connect() as c:
        o={t:c.execute(text(f'select count(*) from {t}')).scalar() for t,in c.execute(text("select name from sqlite_master where type='table' and name like 'zanzibar%'"))}
        o['outbox_max']=c.execute(text('select coalesce(max(id),0) from zanzibar_delta_outbox')).scalar()
        res={r[0]:tuple(r[1:]) for r in c.execute(text('select * from zanzibar_residue'))}
    return o,res
small,outside,n=small_group(w)
with Session(eng) as s:
    store=Store(s,fs.STORE); s.rollback()
    user=outside[0]
    for op in ('add','remove'):
        before,rb=snapshot(); C.clear(); T.clear(); visited.clear(); changedkeys.clear(); scopesz.clear(); nstmt[0]=0
        prof=cProfile.Profile() if mode=='prof' else None
        c=cpu(); t=time.time()
        if prof: prof.enable()
        (store.add_tuple if op=='add' else store.remove_tuple)('...','user',user,'member','group',small)
        if prof: prof.disable()
        c=cpu()-c; t=time.time()-t
        after,ra=snapshot()
        with eng.connect() as cn:
            pairs=cn.execute(text('select count(*) from zanzibar_delta_outbox where id>:m'),dict(m=before['outbox_max'])).scalar()
            cols=[r[1] for r in cn.execute(text('pragma table_info(zanzibar_delta_outbox)'))]
            byrel=cn.execute(text('select object_type,object_predicate,count(*),count(distinct object_name),count(distinct subject_name) from zanzibar_delta_outbox where id>:m group by 1,2'),dict(m=before['outbox_max'])).all()
        changed_res=sum(1 for k in set(rb)|set(ra) if rb.get(k)!=ra.get(k))
        print(json.dumps(dict(op=op,scale=scale,cpu_s=round(c,3),wall_s=round(t,3),statements=nstmt[0],outbox_pairs=pairs,residue_rows_changed=changed_res,rss_mb=rss(),
            pages_changed=len({1 for _ in []}),group=small,members=n)))
        print(' by relation (type,pred,pairs,objects,subjects):',[tuple(x) for x in byrel])
        print(' visited:',dict(visited))
        print(' changed by per-key reconcile:',dict(changedkeys),' block scope sizes:',dict(scopesz))
        print(' calls:',{k:v for k,v in C.items()})
        print(' self CPU s:',{k:round(v,2) for k,v in T.most_common()})
        if prof:
            s_=io.StringIO(); st=pstats.Stats(prof,stream=s_).sort_stats('tottime'); st.print_stats(30); print(s_.getvalue()[:6000])
