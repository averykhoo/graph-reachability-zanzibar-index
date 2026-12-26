"""brk.py FIRST N : cut writes off at random places, then roll back / roll back a savepoint / commit anyway."""
import sys,os,random,collections
argv=sys.argv; A1,A2=int(argv[1]),int(argv[2]); sys.argv=['fz','widx','0','0','/dev/null']
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
exec(open(os.path.dirname(os.path.abspath(__file__))+'/fz.py').read())
from sqlalchemy import event
import gc
class Boom(Exception): pass
C=collections.Counter(); EX={}
def note(k,*x):
    C[k]+=1; EX.setdefault(k,x)
FILES=('graphindex/overlay.py','graphindex/core.py','graphindex/processor.py','graphindex/wildcard.py','store/apply.py')
def build(rs,txt,ow,now,par='residue'):
    e=eng0(); s=Session(e); s.add(IndexStore(id='f')); s.commit()
    wx=WildcardIndex(ReachabilityIndex(s,store_id='f'),rs.schema_info); pr=DeltaProcessor(wx,rs.compiled)
    wm=0
    for t in sorted(now): raw(wx,rs,'add',t)
    pr.run_cascade(wm); s.commit(); c=canon(s,'f'); s.close(); e.dispose(); os.unlink(e._f); return c
def eng0():
    import tempfile; f=tempfile.mktemp(dir='/dev/shm',prefix='chkseam')
    e=create_engine('sqlite:///'+f,connect_args={'check_same_thread':False}); e._f=f
    @event.listens_for(e,'connect')
    def _c(d,_): d.isolation_level=None; d.execute('PRAGMA synchronous=OFF')
    @event.listens_for(e,'begin')
    def _b(c): c.exec_driver_sql('BEGIN')
    SQLModel.metadata.create_all(e); return e
def raw(wx,rs,op,t):
    fn=wx.add_tuple if op=='add' else wx.remove_tuple
    for d in rs.apply(RelationalTriple(Entity(t[1],t[2]),t[3],Entity(t[4],t[5]),Ellipsis if t[0]=='...' else t[0])):
        fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate,d.subject.type,d.subject.name,d.relation,d.object.type,d.object.name)
def run(seed):
    a,txt,ow,rs,r=schema(seed); ps=pool(a,ow); ps=r.sample(ps,min(45,len(ps)))
    e=eng() if DSN else eng0(); s=Session(e); sid='s'; s.add(IndexStore(id=sid)); s.commit(); install_paranoia(s,sid,rs.schema_info,level=PAR)
    wx=WildcardIndex(ReachabilityIndex(s,store_id=sid),rs.schema_info); pr=DeltaProcessor(wx,rs.compiled)
    st={'n':0,'at':None,'exc':None}
    def cut(*a):
        st['n']+=1
        if st['at']==st['n']: st['at']=None; note('fired stmt'); raise st['exc']('cut')
    event.listen(e,'before_cursor_execute',cut)
    def tracer(frame,ev,arg):
        if not frame.f_code.co_filename.endswith(FILES): return None
        def loc(fr,ev,arg):
            if ev=='line':
                st['l']-=1
                if st['l']==0: sys.settrace(None); note('fired line'); raise st['exc']('cut')
            return loc
        return loc
    now=set(); past=[]
    for step in range(14):
        ops=pick(r,ps,now,past,r.choice([1,2,4]) if step else 8)
        if not ops: continue
        mode=r.choice(['clean','stmt','stmt','line','line']) if step else 'clean'; after=r.choice(['rollback','commit','save','goon'])
        exc=r.choice([Boom,KeyboardInterrupt]); pre=canon(s,sid); s.commit()
        sp=s.begin_nested() if after=='save' else None
        failed=None; trial=set(now)
        wm=outbox_watermark(s,sid)
        try:
            st['exc']=exc
            if mode=='stmt': st['n']=0; st['at']=r.randint(1,r.choice([6,30,90]))
            if mode=='line': st['l']=r.randint(1,r.choice([300,3000,20000])); sys.settrace(tracer)
            for op,t in ops: raw(wx,rs,op,t); (trial.add if op=='add' else trial.discard)(t)
            pr.run_cascade(wm)
        except (Boom,KeyboardInterrupt) as x: failed=type(x).__name__
        except AdmissionRejected as x: failed='refused'
        except Exception as x:
            sys.settrace(None); note('OTHER '+type(x).__name__,seed,step,mode,after,str(x)[:300]); s.rollback(); pr._bumped.clear(); s.close(); return
        finally: sys.settrace(None); st['at']=None
        gc.collect()
        tag=f'{mode}/{failed}/{after}'
        if failed is None:
            if sp is not None: sp.commit()
            s.commit(); now=trial
        elif after=='rollback': s.rollback()
        elif after=='save':
            try:
                sp.rollback(); s.commit(); note('saved '+str(failed))
            except Exception as x: note('save-commit refused '+type(x).__name__,seed,step,tag,str(x)[:200]); s.rollback()
        else:
            if after=='goon':
                try:
                    for op,t in pick(r,ps,now,past,2): raw(wx,rs,op,t)
                    pr.run_cascade(wm)
                except BaseException as x: note('goon raised '+type(x).__name__,str(x)[:200])
            try:
                s.commit(); note(f'committed after {failed}',seed,step,tag)
                c=canon(s,sid)
                if c!=pre: note(f'committed partial after {failed}',seed,step,tag)
                # must hold structurally; stop this history
                try: assert_wildcard_invariants(wx); pr._bumped.clear(); pr.audit_fixpoint()
                except Exception as x: note('BROKEN '+str(failed),seed,step,tag,str(x)[:200])
                s.close(); return
            except AssertionError as x: note('refused by INVARIANT',seed,step,tag,str(x)[:90]); s.rollback()
            except Exception as x: note(f'commit refused after {failed} '+type(x).__name__,str(x)[:200]); s.rollback()
        if getattr(pr,'_bumped',None): note('bumped left',seed,step,tag); 
        c=canon(s,sid)
        if failed and c!=pre: note('ROWS LEAK',seed,step,tag)
        elif c!=(f:=build(rs,txt,ow,now)):
            note('ROWS != fresh',seed,step,tag,[ (set(map(str,x))-set(map(str,y)),set(map(str,y))-set(map(str,x))) for x,y in zip(c,f)]); return
        b=bad(wx.check,a,txt,ow,now,r); s.commit(); note('steps')
        if b[0] or b[1]: note('WRONG',seed,step,tag,b); return
    s.close(); e.dispose(); DSN or os.unlink(e._f)
for i in range(A1,A1+A2): run(i)
print(dict(C)); 
for k,v in EX.items():
    if v: print('  ',k,str(v)[:700])
