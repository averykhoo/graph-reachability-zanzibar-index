"""fz.py ROUTE FIRST N OUT ; run with cwd = tree. env BOUND, CAP, PATHS, PAR, DSN"""
import os,sys,random,json,hashlib,warnings; warnings.simplefilter('ignore')
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from gen import *
from tests.oracle import Oracle,OracleTuple
from sqlmodel import Session,SQLModel,create_engine,select
from sqlalchemy.pool import StaticPool
from sqlalchemy import text
from zanzibar.graphindex import IndexStore,ReachabilityIndex,WildcardIndex,core
from zanzibar.graphindex.invariants import install_paranoia
from zanzibar.graphindex.models import Edge,Node,Residue,ResidueRef
from zanzibar.graphindex.outbox import outbox_rows,outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity,RelationalTriple,parse_openfga_schema,AdmissionRejected
from zanzibar.store import Store
from tests.wildcard_helpers import assert_wildcard_invariants
import logging; logging.disable(logging.CRITICAL)
E=os.environ; PAR=E.get('PAR','residue'); DSN=E.get('DSN')
if E.get('PATHS'): core.MAX_PATH_COUNT=int(E['PATHS'])
if E.get('CAP'): os.environ['ZANZIBAR_MAX_CLOSURE_FANOUT']=E['CAP']
if E.get('BOUND'):
    try:
        from zanzibar.graphindex import overlay; overlay.PAIRS_IN_MEMORY=int(E['BOUND'])
    except ImportError: pass
def eng():
    if DSN:
        e=create_engine(DSN); SQLModel.metadata.drop_all(e)
    else: e=create_engine('sqlite://',poolclass=StaticPool,connect_args={'check_same_thread':False})
    if not DSN:
        from sqlalchemy import event
        @event.listens_for(e,'connect')
        def _c(d,_): d.isolation_level=None
        @event.listens_for(e,'begin')
        def _b(c): c.exec_driver_sql('BEGIN')
    SQLModel.metadata.create_all(e); return e
def canon(s,sid):
    nm={n[0]:n[1:5] for n in s.connection().execute(select(Node.id,Node.predicate,Node.type,Node.name,Node.wildcard).where(Node.store_id==sid)).all()}
    nodes=sorted(tuple(map(str,x)) for x in s.connection().execute(select(Node.predicate,Node.type,Node.name,Node.wildcard,Node.implicit,Node.reference_count).where(Node.store_id==sid)))
    edges=sorted((str(nm.get(a)),str(nm.get(b)),d,i,bool(v)) for a,b,d,i,v in s.connection().execute(select(Edge.subject_id,Edge.object_id,Edge.direct_edge_count,Edge.indirect_edge_count,Edge.derived).where(Edge.store_id==sid)))
    f=lambda j: sorted(str(nm.get(i)) for i in json.loads(j))
    res=sorted((str(nm.get(o)),rel,st,f(n),f(u)) for o,rel,st,n,u in s.connection().execute(select(Residue.object_node_id,Residue.relation,Residue.stars,Residue.neg,Residue.upos).where(Residue.store_id==sid)))
    refs=sorted((str(nm.get(a)),str(nm.get(b))) for a,b in s.connection().execute(select(ResidueRef.subject_node_id,ResidueRef.object_node_id).where(ResidueRef.store_id==sid)))
    return nodes,edges,res,refs
def h(x): return hashlib.md5(repr(x).encode()).hexdigest()[:8]
def ob(s,sid,at):
    q=text('select action,subject_predicate,subject_type,subject_name,object_predicate,object_type,object_name,id from zanzibar_delta_outbox where store_id=:s and id>:a order by id')
    return [tuple(r) for r in s.connection().execute(q,{'s':sid,'a':at})]
def pick(r,ps,now,past,k):
    ops=[]; now=set(now)
    for _ in range(k):
        x=r.random()
        if E.get('AGAIN') and x<.5:       # the same tuple goes, comes, goes ... with others between
            t=r.choice(sorted(now) if now and r.random()<.75 else ps)
            for _ in range(r.choice([2,2,3,3,4,5])):
                if t in now: ops.append(('remove',t)); now.discard(t)
                else: ops.append(('add',t)); now.add(t)
                if now and r.random()<.25:
                    u=r.choice(sorted(now)); 
                    if u!=t: ops.append(('remove',u)); now.discard(u); past.append(u)
            continue
        if now and x<.42: t=r.choice(sorted(now)); ops.append(('remove',t)); now.discard(t); past.append(t)
        elif x<.05+.42 and past or not ps: t=r.choice(past or ps)  ; (t in now) or ops.append(('add',t)) or now.add(t)
        elif ops and x<.6:      # undo or redo the last op at once
            o,t=r.choice(ops)
            if t in now: ops.append(('remove',t)); now.discard(t)
            else: ops.append(('add',t)); now.add(t)
        else:
            t=r.choice(ps)
            if t not in now: ops.append(('add',t)); now.add(t)
    return ops
def bad(chk,ast,txt,ow,now,r):
    o=Oracle(txt,[OracleTuple(*t) for t in sorted(now)],) 
    subs=[('...','user',f'u{i}') for i in range(5)]+[('...','user','gh'),('...','user','*')]+[(rel,t,f'{t[0]}{i}') for t,rel in ast for i in (0,1)]
    grid=[(*s,rel,t,f'{t[0]}{i}') for s in subs for t,rel in ast for i in range(3)]
    if len(grid)>250: grid=r.sample(grid,250)
    al=de=0; ex=None
    mine={} if ow else {u:evaluate(ast,now,u) for u in ('u0','u1','u2','u3','u4','gh')}
    for q in grid:
        g=chk(*q); w=o.check(*q)
        if q[:2]==('...','user') and q[2] in mine: w2=(q[4],q[5],q[3]) in mine[q[2]]
        else: w2=w
        if g!=w or g!=w2: al+=g; de+=not g; ex=ex or (q,g,w,w2)
    return [al,de,ex]
import pickle
CD=os.path.dirname(os.path.abspath(__file__))+'/sch'
os.makedirs(CD,exist_ok=True)
def schema(seed):
    f=f'{CD}/{seed}'
    if os.path.exists(f):
        a,txt,ow,st=pickle.load(open(f,'rb')); r=random.Random(); r.setstate(st); return a,txt,ow,parse_openfga_schema(txt,object_wildcard_shapes=ow),r
    x=schema_(seed); pickle.dump((*x[:3],x[4].getstate()),open(f,'wb')); return x
def schema_(seed):
    r=random.Random(seed)
    for _ in range(3000):
        a,t=gen(r,seed%3==0); txt=render(a,t); ow=frozenset()
        if seed%4==1: ow=frozenset(k for k in a if a[k][0]=='d' and r.random()<.4)
        try: rs=parse_openfga_schema(txt,object_wildcard_shapes=ow)
        except Exception: continue
        if rs.compiled is None or not rs.compiled.plans: continue
        return a,txt,ow,rs,r
def case(seed,route,out,e):
    a,txt,ow,rs,r=schema(seed); ps=pool(a,ow)
    if len(ps)>45: ps=r.sample(ps,45)
    sid=f's{seed}'; w=lambda *x: (out.write(json.dumps([seed,*x])+'\n'))
    now=set(); past=[]; at=0
    s=Session(e)
    if route=='widx':
        s.add(IndexStore(id=sid)); s.commit(); install_paranoia(s,sid,rs.schema_info,level=PAR)
        wx=WildcardIndex(ReachabilityIndex(s,store_id=sid),rs.schema_info); pr=DeltaProcessor(wx,rs.compiled); chk=wx.check
        wms=[0]
        def raw(op,t):
            fn=wx.add_tuple if op=='add' else wx.remove_tuple
            for d in rs.apply(RelationalTriple(Entity(t[1],t[2]),t[3],Entity(t[4],t[5]),Ellipsis if t[0]=='...' else t[0])):
                fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate,d.subject.type,d.subject.name,d.relation,d.object.type,d.object.name)
    else:
        st=Store(s,sid,schema=txt,object_wildcard_shapes=ow,sync=route=='sync',paranoia=PAR); chk=None
    for step in range(int(E.get('STEPS',9))):
        how=[]; notes=[]
        if route=='widx':
            try:
                wm=outbox_watermark(s,sid); trial=set(now)
                if r.random()<.25: wm=r.choice(wms)        # an old watermark
                for seg in range(r.choice([1,1,2,3])):
                    mode=r.choice(['plain','plain','plain','sp_keep','sp_undo']); ops=pick(r,ps,trial,past,r.choice([1,2,3,6]))
                    before=set(trial); sp=s.begin_nested() if mode!='plain' else None
                    x=r.random()
                    for op,t in ops:
                        try:
                            try: raw(op,t)
                            except Exception as xx:
                                if step==7: print("INTRIAL",t in trial,"ROWS",s.connection().execute(text("select e.direct_edge_count,e.indirect_edge_count from zanzibar_edge e join zanzibar_node a on a.id=e.subject_id join zanzibar_node b on b.id=e.object_id where a.predicate=:p and a.type=:t and a.name=:n and b.predicate=:q and b.type=:u and b.name=:m"),dict(zip("ptnqum",t))).all()); print("ERR",op,t,type(xx).__name__,str(xx)[:300])
                                raise
                            (trial.add if op=='add' else trial.discard)(t)
                        except AdmissionRejected as ex:
                            how.append(type(ex).__name__)
                            if E.get('NOROLL') and sp is None: continue
                            if sp is None or not E.get('SWALLOW'): raise
                            break
                        if x<.1: s.expunge_all()
                        elif x<.2: s.expire_all()
                        elif x<.3: notes.append(canon(s,sid)[:2] if E.get("FULL") else h(canon(s,sid)[:2]))
                        elif x<.35: s.flush()
                    if how and sp is not None:
                        sp.rollback(); trial=before; how.append('spback'); pr._bumped.clear(); continue
                    if r.random()<.7: pr.run_cascade(wm); how.append('c')
                    if mode=='sp_keep': sp.commit()
                    if mode=='sp_undo': sp.rollback(); trial=before; pr._bumped.clear()
                pr.run_cascade(wm); 
                if r.random()<.2: pr.run_cascade(wm)
                s.commit(); now=trial; how.append('ok')
            except AdmissionRejected as ex: s.rollback(); pr._bumped.clear(); how.append('R'+type(ex).__name__)
            except Exception as ex:
                w(step,'CRASH',type(ex).__name__,str(ex)[:300],txt); s.rollback(); s.close(); return
            wms.append(outbox_watermark(s,sid))
            k=chk
        else:
            for op,t in pick(r,ps,now,past,r.choice([1,1,2,5]) if step else 8):
                try: (st.add_tuple if op=='add' else st.remove_tuple)(*t); (now.add if op=='add' else now.discard)(t); how.append('ok')
                except AdmissionRejected as ex: how.append(type(ex).__name__)
                except Exception as ex: w(step,'CRASH',type(ex).__name__,str(ex)[:300],txt); s.close(); return
            if route=='async':
                if r.random()<.3: how.append('lag')
                else:
                    b=r.choice([None,None,1,3])
                    try:
                        while st.lag():
                            st.catch_up(batch=b) if b else st.catch_up()
                    except Exception as ex: w(step,'CRASH',type(ex).__name__,str(ex)[:300],txt); s.close(); return
            if E.get('REB') and r.random()<.3:
                from zanzibar.store.build import rebuild_index
                bk=r.random()<.75; pre=canon(s,sid) if st.lag()==0 else None; s.commit()
                rebuild_index(s,sid,bulk=bk); s.commit(); st=Store(s,sid,object_wildcard_shapes=ow,sync=route=='sync',paranoia=PAR); how.append('ok')
                if pre and canon(s,sid)!=pre: w(step+.5,'CRASH','REBUILD',str([sorted(map(str,set(map(str,x))^set(map(str,y)))) for x,y in zip(pre,canon(s,sid))])[:500],txt); s.close(); return
            k=st.check
        lk=None
        if E.get('LOOK'):
            W=wx if route=='widx' else st.widx; nm={n.id:(n.type,n.name,n.predicate,n.wildcard) for n in s.exec(select(Node).where(Node.store_id==sid))}
            f=lambda q:(sorted(str(nm.get(i)) for i in q.node_ids),sorted(q.markers),sorted(str(nm.get(i)) for i in q.excluded_node_ids),sorted(q.implicit_keys),sorted(q.implicit_excluded_keys))
            subs=[('...','user',f'u{i}') for i in range(3)]+[('...','user','*')]+[(rel,t,f'{t[0]}{i}') for t,rel in a for i in (0,1)]
            lk=[[z,f(W.lookup(*z))] for z in (r.sample(subs,8) if len(subs)>8 else subs)]+[[z,f(W.lookup_reverse(*z))] for z in r.sample([(rel,t,f'{t[0]}{i}') for t,rel in a for i in (0,1)],min(8,2*len(a)))]
            if not E.get('FULL'): lk=h(lk)
        c=canon(s,sid); o=ob(s,sid,at); at=max([x[-1] for x in o],default=at)
        o=[x[:-1] for x in o]
        w(step,how,*map(h,c),h(sorted(o)),h(o),(bad(k,a,txt,ow,now,r) if route!='async' or st.lag()==0 else [0,0,'lag']),[notes,lk],*( [c,o,txt,sorted(now)] if E.get('FULL') else []))
        s.commit()
    if route=='widx':
        try: assert_wildcard_invariants(wx); pr.audit_fixpoint()
        except Exception as ex: w('AUDIT',type(ex).__name__,str(ex)[:300])
        s.rollback()
    s.close()
route,first,n=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); e=None
with open(sys.argv[4],'w') as out:
    for i in range(first,first+n):
        if e is None or i%25==0 and not DSN: e=eng()
        try: case(i,route,out,e)
        except Exception as ex:
            import traceback; out.write(json.dumps([i,'OUTER',traceback.format_exc()[-600:]])+'\n')
        out.flush()
