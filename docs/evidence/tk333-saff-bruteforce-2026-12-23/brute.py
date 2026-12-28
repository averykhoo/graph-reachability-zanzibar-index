import random,sys,warnings
warnings.simplefilter('ignore')
from benchmarks import bitmap_lookup_probe as P, atlassian_scale_gen as gen
from tests.oracle import Oracle,OracleTuple,ODirect,OExclusion
from zanzibar.schema.parser import _parse_schema_ast_checked
N=int(sys.argv[1])
NM={'user':['u%d'%i for i in range(5)],'anonymous':['a0'],'group':['g0','g1','g2'],'organization':['o0'],'permission_scheme':['s0','s1'],
 'project':['p0','p1'],'security_level':['l0','l1'],'ticket':['t0','t1'],'space':['sp0','sp1'],'page':['pg0','pg1','pg2'],'blogpost':['b0']}
def dirs(e):
    if isinstance(e,ODirect): yield from e.restrictions
    for c in getattr(e,'children',()): yield from dirs(c)
    if isinstance(e,OExclusion): yield from dirs(e.base); yield from dirs(e.subtract)
def cands(ast,rel_ok):
    out=[]
    for (T,r),e in ast.items():
        if (T,r) not in rel_ok or T not in NM: continue
        for q in dirs(e):
            st,sp,w=q[0],q[1],q[2]
            for on in NM[T]:
                if w: out.append((sp,st,'*',r,T,on)); continue
                for sn in NM[st]:
                    if st==T and not sn<on: continue      # keep stored data acyclic
                    out.append((sp,st,sn,r,T,on))
    return out
def run(world,brk,seed):
    P.BREAK.clear(); P.BREAK.update(brk)
    txt=gen.schema_text(world); past,_=_parse_schema_ast_checked(txt); oast=Oracle(txt,[]).ast
    TR=P.TARGETS[world][0]; plan=P.Plan(past,[TR]); ts=P.tuplesets_of(past,plan)
    C=cands(oast,set(plan.deps)|set(ts)); rnd=random.Random(seed)
    st=dict(writes=0,changing=0,changed=0,viol=0,evaldiff=0,table_diff=0,over=0); kinds={}; first=None
    def kd(c): return 'star' if c[2]=='*' else 'userset' if c[0]!='...' else 'tupleset' if (c[4],c[3]) in ts else 'entity'
    subs=NM['user']+['GH']
    for _ in range(N):
        dens=rnd.choice([.25,.5,.7]); tup={c for c in C if rnd.random()<dens}
        kind=rnd.choice(['star','userset','tupleset','entity'])
        w=rnd.choice([c for c in C if kd(c)==kind])
        l0=P.L0(); l0.obj={}
        for c in sorted(tup): assert P.l0_apply(l0,'add',c)
        op='remove' if w in tup else 'add'
        aft=(tup-{w}) if op=='remove' else tup|{w}
        def truth(s):
            o=Oracle(txt,[OracleTuple(*c) for c in s])
            return {u:frozenset(x for x in NM[TR[0]] if o.check('...','user',u,TR[1],TR[0],x)) for u in subs},o
        def pe(u): return frozenset(P.names_of(l0,TR[0],P.evaluate(l0,past,{}, [TR],'user',u).F[TR]))
        b,ob=truth(tup)
        st['evaldiff']+=sum(pe(u)!=b[u] for u in subs)
        s1=P.s_aff_of(P.Expander(l0,past),plan,ts,[(op,w)])
        assert P.l0_apply(l0,op,w)
        a,oa=truth(aft)
        st['evaldiff']+=sum(pe(u)!=a[u] for u in subs)
        s2=P.s_aff_of(P.Expander(l0,past),plan,ts,[(op,w)])
        nm=l0.ords.names.get('user',[])
        aff={nm[x] for x in s1[0]|s2[0]}|({'GH'} if s1[1] or s2[1] else set())
        ment=set(nm)
        ch={u for u in subs if a[u]!=b[u]}; v={u for u in ch if (u if u in ment else 'GH') not in aff}
        # the design table, recomputed through the oracle
        if w[2]=='*': exp=(ment if w[1]=='user' else set())|{'GH'}
        else:
            if w[0]!='...': tg=[(w[1],w[2],w[0])]
            elif (w[4],w[3]) in ts: tg=[(w[1],w[2],r) for pt,r in ts[(w[4],w[3])] if pt==w[1]]
            else: tg=None
            exp={w[2]} if tg is None else {u if u in ment else 'GH' for u in subs for (T,n,r) in tg for o in (ob,oa) if o.check('...','user',u,r,T,n)}
        st['writes']+=1; st['changing']+=bool(ch); st['changed']+=len(ch); st['viol']+=len(v); st['table_diff']+=aff!=exp; st['over']+=len(aff-ch)
        k=kinds.setdefault(kind,[0,0,0]); k[0]+=1; k[1]+=bool(ch); k[2]+=len(v)
        if (v or aff!=exp) and first is None: first=(op,w,sorted(v),sorted(aff),sorted(exp))
    print(world,brk or 'clean',st,'kind:[writes,changing,viol]',kinds,'first',first,flush=True)
for w in ('confluence','jira'):
    run(w,[],1)
    for b in ('m5-saff-drop-star','m5-saff-drop-userset','m5-saff-drop-tupleset'): run(w,[b],1)
