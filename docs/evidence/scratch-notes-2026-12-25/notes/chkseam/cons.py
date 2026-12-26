import sys,os,random,collections
A1=int(sys.argv[1]);A2=int(sys.argv[2]); H=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,H); sys.argv=['fz','widx','0','0','/dev/null']
exec(open(H+'/fz.py').read())
def grab(name):
    s=open(H+'/brk.py').read(); i=s.index('def '+name); j=min([k for k in (s.find('\ndef ',i+5),s.find('\nfor ',i+5)) if k>0]); return s[i:j]
from sqlalchemy import event
for n in ('eng0','raw'): exec(grab(n))
from zanzibar.graphindex.outbox import prune_outbox
C=collections.Counter(); EX={}
def note(k,*x): C[k]+=1; EX.setdefault(k,x)
def edges(s): return {(a,b) for a,b in s.connection().execute(select(Edge.subject_id,Edge.object_id).where(Edge.store_id=='s',Edge.indirect_edge_count>0))}
def run(seed):
    a,txt,ow,rs,r=schema(seed); ps=pool(a,ow); ps=r.sample(ps,min(40,len(ps)))
    e=eng0(); s=Session(e); s.add(IndexStore(id='s')); s.commit(); install_paranoia(s,'s',rs.schema_info,level=r.choice(['off','residue','full','fixpoint']))
    wx=WildcardIndex(ReachabilityIndex(s,store_id='s'),rs.schema_info); pr=DeltaProcessor(wx,rs.compiled); now=set(); past=[]; rep=set(); at=0
    for step in range(12):
        wm=outbox_watermark(s,'s'); tr=set(now)
        try:
            for op,t in pick(r,ps,now,past,r.choice([1,3,6])): raw(wx,rs,op,t); (tr.add if op=='add' else tr.discard)(t); r.random()<.2 and pr.run_cascade(wm)
            pr.run_cascade(wm)
            s.commit(); now=tr
        except AdmissionRejected: s.rollback(); pr._bumped.clear(); continue
        if r.random()<.6:
            for row in outbox_rows(s,'s',at):
                p=(row.subject_node_id,row.object_node_id)
                if (p in rep)==(row.action=='ADDED'): note('BAD replay',seed,step,p,row.action)
                (rep.add if row.action=='ADDED' else rep.discard)(p); at=row.id
                if '' in (row.subject_name,row.object_name): note('NAMELESS',seed,step)
            if rep!=edges(s): note('REPLICA',seed,step,len(rep^edges(s)))
            note('compared')
            if r.random()<.5: prune_outbox(s,'s',at); s.commit(); note('pruned')
    s.commit()
    # paranoia: damage a stored row by hand after the write, before the commit
    lvl=r.choice(['residue','full']); install_paranoia(s,'s',rs.schema_info,level='full')
    cand=[t for t in ps if t not in now]; 
    for kind in ('drop','count','neg'):
        t=r.choice(cand)
        try:
            wm=outbox_watermark(s,'s'); raw(wx,rs,'add',t); pr.run_cascade(wm); before=edges(s)
            last=s.connection().execute(text("select max(id) from zanzibar_edge")).scalar()
            if kind=='drop': s.execute(text('delete from zanzibar_edge where id=:i'),{'i':last})
            if kind=='count': s.execute(text('update zanzibar_edge set indirect_edge_count=indirect_edge_count+1 where id=:i'),{'i':last})
            if kind=='neg': s.execute(text("insert into zanzibar_residue_ref(store_id,subject_node_id,object_node_id) values('s',999,1)"))
            s.commit(); note(f'damage {kind} COMMITTED',seed); s.close(); os.unlink(e._f); return
        except AdmissionRejected: s.rollback(); pr._bumped.clear()
        except Exception as x: note(f'damage {kind} caught {type(x).__name__}'); s.rollback()
    s.close(); e.dispose(); os.unlink(e._f)
for i in range(A1,A1+A2): run(i)
print(dict(C)); [print('  ',k,str(v)[:500]) for k,v in EX.items() if v]
