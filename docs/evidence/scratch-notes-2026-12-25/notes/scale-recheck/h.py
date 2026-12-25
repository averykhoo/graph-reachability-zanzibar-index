"""own campaign: random boolean schemas, small chunks, random batches of writes, rollbacks, own diff, own evaluator"""
import sys, os, random, collections, json, warnings, time; warnings.simplefilter('ignore')
R=os.getcwd(); sys.path[:0]=[R,R+'/tests',R+'/benchmarks']
import inspect
from sqlalchemy import text
from sqlmodel import SQLModel, Session, create_engine, select
from benchmarks import closure_sets as C, closure_stream as BS
OUTB,INB=int(os.environ.get('OUTB','3')),int(os.environ.get('INB','3'))
WH=int(os.environ.get('WH','3')); C.row_sizes(OUTB,INB,WH)
from benchmarks import closure_sets_check as K
from zanzibar.store import Store, build_index
from zanzibar.schema import AdmissionRejected
from zanzibar.schema import parse_openfga_schema
from oracle import Oracle, OracleTuple
import test_bulk_build as T

# ---- schema generator: AST is ours
def gen_schema(r):
    """types user, group, folder, doc. rel -> expr. expr: ('d',[..]) ('c',rel) ('t',rel,tupleset) ('or',..) ('and',..) ('not',a,b)"""
    S={'group':{},'folder':{},'doc':{}}
    g=[('user','...')]+([('group','member')] if r.random()<.6 else [])+([('*user','...')] if r.random()<.15 else [])
    S['group']['member']=('d',g)
    if r.random()<.4: S['group']['banned']=('d',[('user','...')]); S['group']['good']=('not',('c','member'),('c','banned'))
    S['folder']['parent']=('d',[('folder','...')]); S['doc']['parent']=('d',[('folder','...')]+([('doc','...')] if r.random()<.3 else []))
    names=['a','b','c','d','e'][:r.randint(2,5)]
    def direct():
        o=[('user','...')]; gr=list(S['group'])
        if r.random()<.5: o.append(('group',r.choice(gr)))
        if r.random()<.25: o.append(('*user','...'))
        return ('d',o)
    for t in ('folder','doc'):
        done=[]
        for n in names:
            def atom():
                x=r.random()
                if x<.35 or not done and x<.7: return direct()
                if x<.65 and done: return ('c',r.choice(done))
                if t=='folder': 
                    c=done+[n] if r.random()<.5 else done
                    return ('t',r.choice(c),'parent') if c else direct()
                return ('t',r.choice(list(k for k in S['folder'] if k!='parent')),'parent')
            def ex(d):
                x=r.random()
                if d==0 or x<.3: return atom()
                if x<.6: return ('or',ex(d-1),ex(d-1))
                if x<.8: return ('and',ex(d-1),ex(d-1))
                return ('not',ex(d-1),ex(d-1))
            e=ex(2); S[t][n]=e; done.append(n)
    # at most one direct per relation (grammar): later directs merge into first
    for t in S:
        for n,e in S[t].items():
            seen=[]
            def w(e):
                if e[0]=='d':
                    if seen: return ('c',None)
                    seen.append(1); return e
                if e[0] in('or','and','not'): return (e[0],w(e[1]),w(e[2]))
                return e
            e=w(e)
            def fix(e):
                if e==('c',None): return None
                if e[0] in('or','and','not'):
                    a,b=fix(e[1]),fix(e[2]); return (e[0],a,b) if a and b else a or b
                return e
            S[t][n]=fix(e) or ('d',[('user','...')])
    return S
def ren(e,top=True):
    if e[0]=='d': return '['+', '.join('user:*' if t[0]=='*' else t+('' if p=='...' else '#'+p) for t,p in e[1])+']'
    if e[0]=='c': return e[1]
    if e[0]=='t': return f'{e[1]} from {e[2]}'
    s=f"{ren(e[1],0)} {dict(zip(('or','and','not'),('or','and','but not')))[e[0]]} {ren(e[2],0)}"
    return s if top else f'({s})'
def render(S): return 'model\n  schema 1.1\ntype user\n'+''.join(f'type {t}\n  relations\n'+''.join(f'    define {n}: {ren(e)}\n' for n,e in R_.items()) for t,R_ in S.items())
N=dict(user=['u%d'%i for i in range(6)],group=['g%d'%i for i in range(3)],folder=['f%d'%i for i in range(4)],doc=['d%d'%i for i in range(4)])
def pool(S):
    out=[]
    def dirs(e): return e[1] if e[0]=='d' else dirs(e[1])+dirs(e[2]) if e[0] in('or','and','not') else []
    for t,R_ in S.items():
        for n,e in R_.items():
            for st,sp in dirs(e):
                for sn in (['*'] if st[0]=='*' else N[st]):
                    for on in N[t]:
                        if (st.strip('*'),sn)!=(t,on): out.append((sp,st.strip('*'),sn,n,t,on))
    return out
def myeval(S,F,users):
    """least fixpoint per relation by strata = plain recursion with in-progress false, whole user sets; negation never sees an unfinished cycle (compiler refuses)"""
    byo=collections.defaultdict(list)
    for f in F: byo[(f[4],f[5],f[3])].append(f[:3])
    val=collections.defaultdict(frozenset)
    keys=[(t,o,n) for t in S for o in N[t] for n in S[t]]
    U_=frozenset(users)
    def ev(e,t,o,n):
        if e[0]=='d':
            out=set()
            for sp,st,sn in byo[(t,o,n)]:
                if sp=='...' : out|=U_ if sn=='*' else {sn} if st=='user' else set()
                else: out|=val[(st,sn,sp)]
            return out
        if e[0]=='c': return val[(t,o,e[1])]
        if e[0]=='t':
            out=set()
            for sp,st,sn in byo[(t,o,e[2])]:
                if e[1] in S[st]: out|=val[(st,sn,e[1])]
            return out
        a,b=ev(e[1],t,o,n),ev(e[2],t,o,n)
        return a|b if e[0]=='or' else a&b if e[0]=='and' else a-b
    # strata by dependency of (type,rel)
    dep=collections.defaultdict(set)
    def d(e,t):
        if e[0]=='d': return {(st,sp) for st,sp in e[1] if sp!='...'}
        if e[0]=='c': return {(t,e[1])}
        if e[0]=='t': return {(st,e[1]) for st in ('folder','doc') if e[1] in S[st]}
        return d(e[1],t)|d(e[2],t)
    from benchmarks.closure_stream import tarjan
    g={(t,n):[x for x in d(S[t][n],t) if x[1] in S[x[0]]] for t in S for n in S[t]}
    for comp in tarjan(g):
        while True:
            ch=False
            for t,n in comp:
                for o in N[t]:
                    v=frozenset(ev(S[t][n],t,o,n))
                    if v!=val[(t,o,n)]: val[(t,o,n)]=v; ch=True
            if not ch: break
    return val

def rows_state(s,sid):
    idm={i:(p,t,n,w) for i,p,t,n,w in s.execute(text('select id,predicate,type,name,wildcard from zanzibar_node where store_id=:s'),{'s':sid})}
    E={(idm[a],idm[b]):(c,d) for a,b,c,d in s.execute(text('select subject_id,object_id,direct_edge_count,indirect_edge_count from zanzibar_edge where store_id=:s'),{'s':sid})}
    Nn={(idm[i]):(bool(im),rc) for i,im,rc in s.execute(text('select id,implicit,reference_count from zanzibar_node where store_id=:s'),{'s':sid})}
    Rr={(idm[o],rel):(tuple(map(tuple,sorted(json.loads(st)))),frozenset(idm[i] for i in json.loads(ne)),frozenset(idm[i] for i in json.loads(up))) for o,rel,st,ne,up in s.execute(text('select object_node_id,relation,stars,neg,upos from zanzibar_residue where store_id=:s'),{'s':sid})}
    Rf=collections.Counter((idm[a],idm[b]) for a,b in s.execute(text('select subject_node_id,object_node_id from zanzibar_residue_ref where store_id=:s'),{'s':sid}))
    return E,Nn,Rr,Rf,idm
def sets_state(s,sid):
    x=C.Reach(s.connection(),sid,LEAF[0]); a,b,f,wh=x.everything(); _,Nn,Rr,Rf,idm=rows_state(s,sid)
    assert set(a)==b,('tables',set(a)^b)
    fam=collections.defaultdict(set)
    for i,(p,t,n,w) in idm.items():
        if not w: fam[(t,p)].add(i)
    assert fam==f,('family',)
    ex={(p,idm[q][1],idm[q][0],q>>OUTB) for p,q in b if not idm[q][3] and (idm[q][1],idm[q][0]) not in LEAF[0]}
    assert ex==wh,('where',list(ex^wh)[:4]); st['where']+=len(wh); st['blocks']=max(st['blocks'],max((c//WH for *_,c in wh),default=0)); assert x.strays()==0
    return {(idm[p],idm[q]):v for (p,q),v in a.items()},Nn,Rr,Rf,idm

LEAF=[frozenset()]
st=collections.Counter()
def world(seed,url=None,hist=8):
    r=random.Random(seed); S=gen_schema(r); tx=render(S)
    try: rs=parse_openfga_schema(tx)
    except Exception as e: st['refused '+type(e).__name__]+=1; return
    LEAF[0]=rs.schema_info.leaf_families; P=pool(S); r.shuffle(P); k=r.choice((8,20,45)); base=P[:k]
    BS.CHUNK_BITS=r.choice((OUTB,OUTB,16))
    A=K.engine(url,'a'); B=K.engine(url,'b')
    try:
        with Session(A) as s: rows=[tuple(x) if not hasattr(x,'subject_predicate') else (x.subject_predicate,x.subject_type,x.subject_name,x.relation,x.object_type,x.object_name) for x in T._seed_source(s,'src',tx,frozenset(),base)]; build_index(s,'src'); s.commit()
        K.bump(B,r); K.build_sets(B,tx,frozenset(),rows,store='src')
        have=set(rows)
        with Session(A) as s, Session(B) as z:
            store=Store(s,'src'); a=rows_state(s,'src'); b=sets_state(z,'src'); st['pairs']+=len(a[0]); st['over1']+=sum(v[1]>1 for v in a[0].values()); st['built']+=1; st['residues']+=len(a[2])
            for i,w in enumerate(('pairs','nodes','residues','refs')):
                if a[i]!=b[i]: raise AssertionError((seed,'build',w,list(set(a[i].items())^set(b[i].items()))[:4]))
            ids={v:k for k,v in b[4].items()}
            s.commit(); z.commit()
            for h in range(hist):
                back=r.random()<.25; tent=set(have)
                for _ in range(r.randint(1,5)):
                    t=r.choice(sorted(tent)) if tent and r.random()<.5 else r.choice(P)
                    try: (store.remove_tuple if t in tent else store.add_tuple)(*t); tent^={t}; st['writes']+=1
                    except AdmissionRejected: s.rollback(); st['rej']+=1
                c=rows_state(s,'src'); s.commit()
                # my diff, names
                nid=dict(ids); top=z.execute(text('select coalesce(max(id),0) from zanzibar_node')).scalar(); top=max(top,world.top.get(id(B),0))
                born=[];died=[]
                x=C.Reach(z.connection(),'src',LEAF[0]); x.lock()
                for n in c[1].keys()-a[1].keys():
                    top+=r.choice((1,1,1,2,5,9)); nid[n]=top
                    z.execute(text('insert into zanzibar_node(id,store_id,predicate,type,name,wildcard,implicit,reference_count) values(:i,\'src\',:p,:t,:n,:w,:im,:r)'),dict(i=top,p=n[0],t=n[1],n=n[2],w=n[3],im=c[1][n][0],r=c[1][n][1]))
                    if not n[3]: born.append((top,n[1],n[0]))
                world.top[id(B)]=top
                for n in a[1].keys()&c[1].keys():
                    if a[1][n]!=c[1][n]: z.execute(text('update zanzibar_node set implicit=:im,reference_count=:r where id=:i'),dict(i=nid[n],im=c[1][n][0],r=c[1][n][1]))
                ch={}
                for q in a[0].keys()|c[0].keys():
                    u,v=a[0].get(q,(0,0)),c[0].get(q,(0,0))
                    if u!=v: ch[(nid[q[0]],nid[q[1]])]=(v[0]-u[0],v[1]-u[1])
                for n in a[1].keys()-c[1].keys():
                    if not n[3]: died.append((nid[n],n[1],n[0]))
                items=list(ch.items()); r.shuffle(items)
                # sometimes in several applies
                cut=r.choice((1,1,2,3))
                for j in range(cut):
                    x.apply(dict(items[j::cut]),born if j==0 else (),died if j==cut-1 else ())
                st['changed']+=len(ch)
                for t_ in ('residue_ref','residue'): z.execute(text(f'delete from zanzibar_{t_}'))
                for (o,rel),(sta,ne,up) in c[2].items(): z.execute(text("insert into zanzibar_residue(store_id,object_node_id,relation,stars,neg,upos,version) values('src',:o,:r,:s,:n,:u,1)"),dict(o=nid[o],r=rel,s=json.dumps(sta),n=json.dumps([nid[i] for i in ne]),u=json.dumps([nid[i] for i in up])))
                for (p,q),k_ in c[3].items(): z.execute(text("insert into zanzibar_residue_ref(store_id,subject_node_id,object_node_id) values('src',:p,:q)"),dict(p=nid[p],q=nid[q]))
                for n in a[1].keys()-c[1].keys(): z.execute(text('delete from zanzibar_node where id=:i'),dict(i=nid.pop(n)))
                if back:
                    z.rollback(); st['rollback']+=1
                    q=sets_state(z,'src')
                    if q[0]!=a[0]: raise AssertionError((seed,'rollback'))
                    # shipped side goes back by undoing
                    for t in tent-have: store.remove_tuple(*t)
                    for t in have-tent: store.add_tuple(*t)
                    s.commit(); c=rows_state(s,'src')
                    if c[0]!=a[0]: raise AssertionError((seed,'undo differs in shipped'))
                    st['undo_ok']+=1; z.commit(); a=c
                    # node set may differ after undo: only accept same names
                    if c[1].keys()!=q[1].keys(): st['stop_nodes']+=1; break
                    continue
                q=sets_state(z,'src'); z.commit()
                for i,w in enumerate(('pairs','nodes','residues','refs')):
                    if c[i]!=q[i]: raise AssertionError((seed,h,w,list(set(c[i].items())^set(q[i].items()))[:4]))
                st['compared']+=1; have=tent; a=c; ids=nid
            # answers
            O=Oracle(tx,[OracleTuple(*t) for t in sorted(have)]); W=C.open_sets(z,'src',rs); V=myeval(S,have,N['user']+['ghost'])
            st['facts_end']+=len(have)
            for t in S:
                for n in S[t]:
                    for o in N[t]:
                        g,ev,exc=W._reverse_names(n,t,o,'user','...')
                        for u in N['user']+['ghost']:
                            m=u in V[(t,o,n)]; w=W.check('...','user',u,n,t,o); q=O.check('...','user',u,n,t,o); st['checks']+=1; st['yes']+=m
                            if not (m==w==q): raise AssertionError((seed,'check',u,n,t,o,'mine',m,'sets',w,'oracle',q))
                            if m!=(u in g or ev and u not in exc): raise AssertionError((seed,'reverse',u,n,t,o,m,g,ev,exc))
                    for u in N['user']+['ghost']:
                        g,_=W._forward_names('...','user',u,t,n); st['lookups']+=1
                        if g!={o for o in N[t] if u in V[(t,o,n)]}: raise AssertionError((seed,'forward',u,n,t,g))
                    # userset subjects against the shipped index
                    for _ in range(6):
                        st_=r.choice(('group','folder','doc')); q=(r.choice(list(S[st_])),st_,r.choice(N[st_]),n,t,r.choice(N[t]))
                        x1,x2=store.widx.check(*q),W.check(*q); st['uset']+=1
                        if x1!=x2: raise AssertionError((seed,'userset check',q,x1,x2))
        st['chunks_out']=max(st['chunks_out'],z.execute(text('select max(chunk) from zanzibar_reach_out')).scalar() or 0); st['chunks_in']=max(st['chunks_in'],z.execute(text('select max(chunk) from zanzibar_reach_in')).scalar() or 0)
        z.close()
    finally: A.dispose(); B.dispose()
world.top={}
if __name__=='__main__':
    a,b=int(sys.argv[1]),int(sys.argv[2]); url=sys.argv[3] if len(sys.argv)>3 else None; bad=0; t=time.process_time()
    for sd in range(a,b):
        world.top={}
        try: world(sd,url)
        except AssertionError as e: bad+=1; print('DIFF',str(e)[:700],flush=True)
        except Exception as e:
            import traceback; st['ERR '+type(e).__name__]+=1
            if st['ERR '+type(e).__name__]<4: traceback.print_exc()
    print('OUT/IN/WH',OUTB,INB,WH,'bad',bad,dict(st),'cpu',round(time.process_time()-t))
