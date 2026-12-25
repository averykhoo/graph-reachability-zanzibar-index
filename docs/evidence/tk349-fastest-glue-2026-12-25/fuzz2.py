"""fuzz2.py FIRST N: a second random generator beside fuzz.py: two person types, layered types (team, space, page, item), object wildcards (OWC: how often), several calls a commit,
people who leave and return in one write, random fan-out and path limits and buffer bounds (FBOUND forces one).  Each history is compared with the oracle, with a per-person evaluator of its own,
row for row with the shipped code, and with a rebuild.  DSN: a PostgreSQL database (wiped); SECS: stop after so much CPU; ZFS=ref: the by-reference copy."""
import os,random,sys,time,warnings; from collections import Counter
warnings.simplefilter('ignore')
sys.path[:0]=[os.path.dirname(os.path.abspath(__file__)),os.getcwd()]; import seam, glue; glue.install()
if os.environ.get('SEAM_BACK'): import packed; seam.BACKEND=getattr(packed,os.environ['SEAM_BACK'])
from zanzibar.graphindex import core
from zanzibar.schema import AdmissionRejected
from sqlmodel import SQLModel,create_engine,select
from tests import cascade_world as W
from zanzibar.graphindex.models import Node
REF=os.environ.get('ZFS')=='ref'; DSN=os.environ.get('DSN'); C=Counter(); LIM=core.MAX_PATH_COUNT
def txt(e):
    if e[0]=='this': return '['+', '.join(a+(':*' if s else '')+('#'+p if p else '') for a,p,s in e[1])+']'
    if e[0]=='rel': return e[1]
    if e[0]=='via': return f'{e[1]} from {e[2]}'
    return '('+txt(e[1])+') '+{'|':'or','&':'and','-':'but not'}[e[0]]+' ('+txt(e[2])+')'
def schema(r):
    g={}; P=['user','bot']
    def ppl(us=True):
        o=[('user',None,False)]
        if r.random()<.35: o.append(('user',None,True))
        if r.random()<.25: o.append(('bot',None,r.random()<.6))
        if us and r.random()<.5: o.append(('team',r.choice(['raw','member']),r.random()<.12))
        return ('this',o)
    g['team','raw']=('this',[('user',None,False),*([('bot',None,False)] if r.random()<.4 else [])]+([('team','raw',False)] if r.random()<.5 else []))
    g['team','out']=ppl(False); g['team','member']=('-',('rel','raw'),('rel','out')) if r.random()<.7 else ('|',('rel','raw'),('rel','out'))
    ups={'space':['space'] if r.random()<.3 else [],'page':['space','page'] if r.random()<.7 else ['space'],'item':['page'] if r.random()<.7 else ['page','item']}
    R=['a','b','c','d','e']
    for t in ('space','page','item'):
        if ups[t]: g[t,'in']=('this',[(u,None,False) for u in ups[t]])
        for i,n in enumerate(R[:r.randint(4,5)]):
            def leaf():
                x=r.random()
                if i and x<.35: return ('rel',R[r.randrange(i)])
                if ups[t] and x<.7:
                    # one target present in all parent types; self recursion only through a type that has the relation declared
                    return ('via',R[r.randrange(4)],'in')
                return ppl()
            def tree(d): return leaf() if d==0 else (r.choice('|&--'),tree(r.randrange(d)),tree(r.randrange(d)))
            g[t,n]=ppl() if i==0 else tree(r.choice([1,2,2]))
    s='model\n  schema 1.1\ntype user\ntype bot\n'
    for t in ('team','space','page','item'): s+=f'type {t}\n  relations\n'+''.join(f'    define {n}: {txt(e)}\n' for (a,n),e in g.items() if a==t)
    return g,s
def leaves(e): return e[1] if e[0]=='this' else [] if e[0] in('rel','via') else leaves(e[1])+leaves(e[2])
def order(g):
    """components of the relation graph, inputs first"""
    def refs(t,e):
        if e[0]=='this': return {(a,p) for a,p,s in e[1] if p}
        if e[0]=='rel': return {(t,e[1])}
        if e[0]=='via': return {(a,e[1]) for a,_,_ in g[t,e[2]][1] if (a,e[1]) in g}
        return refs(t,e[1])|refs(t,e[2])
    d={k:refs(k[0],e) for k,e in g.items()}; idx,low,st,out={}, {}, [], []
    def go(v):
        idx[v]=low[v]=len(idx); st.append(v)
        for u in d[v]:
            if u not in idx: go(u); low[v]=min(low[v],low[u])
            elif u in st: low[v]=min(low[v],idx[u])
        if low[v]==idx[v]:
            c=[]
            while True:
                u=st.pop(); c.append(u)
                if u==v: break
            out.append(c)
    for v in g:
        if v not in idx: go(v)
    return out
def answers(g,comps,held,names,who):
    """{(type,rel,name)} true for ONE bare person ``who`` = (type,name)"""
    T=set(); at={}
    for sp,st,sn,rel,ot,on in held: at.setdefault((ot,rel,on),[]).append((sp,st,sn))
    def ev(t,o,n,e):
        if e[0]=='this':
            ok={(a,p or '...',s) for a,p,s in e[1]}
            for sp,st,sn in at.get((t,n,o),()):
                if (st,sp,sn=='*') not in ok: continue
                if sp=='...':
                    if st==who[0] and sn in('*',who[1]): return True
                elif any((st,sp,x) in T for x in (names[st] if sn=='*' else [sn])): return True
            return False
        if e[0]=='rel': return (t,e[1],o) in T
        if e[0]=='via': return any((st,e[1],sn) in T for sp,st,sn in at.get((t,e[2],o),()))
        x=ev(t,o,n,e[1]); return (x or ev(t,o,n,e[2])) if e[0]=='|' else x and ev(t,o,n,e[2]) if e[0]=='&' else x and not ev(t,o,n,e[2])
    for c in comps:
        go=True
        while go:
            go=False
            for t,n in c:
                for o in names[t]:
                    if (t,n,o) not in T and ev(t,o,n,g[t,n]): T.add((t,n,o)); go=True
    return T
def oops(k,seed,step,m,s): C[k]+=1; print('**',k,seed,step,str(m)[:300],flush=True); os.environ.get('V') and print(s)
def case(seed,eng):
    r=random.Random(seed*7919+5); g,s=schema(r)
    owc=frozenset([(r.choice(['page','space']),'a')]) if r.random()<float(os.environ.get('OWC','.15')) else frozenset()
    cap=r.choice([0,0,0,3,6]); core.MAX_PATH_COUNT=r.choice([LIM,LIM,LIM,1,3]); seam.BOUND=int(os.environ['FBOUND']) if 'FBOUND' in os.environ else r.choice([50000,50000,1,2,3,7,20])
    par=r.choice(['off','off','residue','full'])
    def mk(i):
        real=W.parse_openfga_schema; W.parse_openfga_schema=lambda x: real(x,object_wildcard_shapes=owc) if owc else real(x)
        try: w=W.World(eng,s,store_id=f'{i}{seed}',paranoia=par)
        finally: W.parse_openfga_schema=real
        if cap: w.widx.idx.max_closure_fanout=cap
        return w
    try: a=mk('n'); b=None if REF else mk('s')
    except (ValueError,NotImplementedError): C['schema refused']+=1; return
    if b: b.widx.idx._plain=True
    C['schemas']+=1; C['recursive']+=any(p.scc is not None for p in a.rs.compiled.plans.values()); C['object star']+=bool(owc); C['small bound']+=seam.BOUND<100
    names={'user':[f'u{i}' for i in range(4)],'bot':['r0','r1'],'team':['t0','t1','t2'],'space':['s0','s1'],'page':['p0','p1','p2','p3'],'item':['i0','i1']}; comps=order(g)
    pool=sorted({(p or '...',a_,x,n,t,o) for (t,n),e in g.items() for a_,p,st in leaves(e) for x in (['*'] if st else names[a_]) for o in names[t]+(['*'] if (t,n) in owc else [])})
    core_=[x for x in pool if x[3] in('in','raw','a')]; who=[(t,n) for t in('user','bot') for n in names[t]]+[('user','ghost')]
    grid=[('...',t,n,rel,ot,o) for t,n in who+[('user','*')] for ot,rel in g for o in names[ot]]+[(p,'team','t0',rel,ot,o) for p in('raw','member') for ot,rel in g for o in names[ot]]
    gone=[]
    for step in range(int(os.environ.get('STEPS',10))):
        now=set(a.stored); calls=[]
        for _ in range(r.choice([1,2,2,3]) if step else 1):
            ops=[]
            if step and r.random()<.2:
                t,n=r.choice(who); mine=[x for x in sorted(now) if x[1:3]==(t,n)]; back=[x for x in mine if r.random()<.6]; ops=[('remove',x) for x in mine]+[('add',x) for x in back]; now-=set(mine)-set(back)
            for _ in range(r.choice([1,2,4]) if step else 14):
                if now and r.random()<.42: x=r.choice(sorted(now)); now.discard(x); gone.append(x); ops.append(('remove',x))
                else:
                    x=r.choice(gone) if gone and r.random()<.35 else r.choice(core_ if r.random()<.5 else pool)
                    if x not in now: now.add(x); ops.append(('add',x))
            if ops: calls.append(ops)
        if not calls: continue
        def run(w,f):
            try:
                for o in calls: f(w,o)
                w.session.commit(); return 'ok'
            except AdmissionRejected as e: w.session.rollback(); w.proc._bumped.clear(); return type(e).__name__
        def ship(w,o):
            wm=W.outbox_watermark(w.session,w.store_id)
            for op,x in glue.triples(w.rs,o): (w.widx.add_tuple if op=='add' else w.widx.remove_tuple)(*x)
            w.proc.run_cascade(wm)
        x=run(a,lambda w,o: glue.write(w.widx,w.proc,w.rs,o)); y=run(b,ship) if b else x; C['write '+x]+=1; C['calls']+=len(calls)
        if (x=='ok')!=(y=='ok') or (x!=y): oops('REFUSAL DIFFERS',seed,step,(x,y,'cap',cap,'paths',core.MAX_PATH_COUNT,'bound',seam.BOUND),s); break
        if x!='ok': continue
        a.stored=now
        if b: b.stored=now
        al,dn=a.diffs(grid); C['oracle facts']+=len(grid)
        if al or dn: C['stale ALLOW']+=len(al); oops('WRONG',seed,step,(len(al),len(dn),(al+dn)[0]),s); break
        if not owc:
            for p in who:
                T=answers(g,comps,now,names,p)
                for ot,rel in g:
                    for o in names[ot]:
                        C['own facts']+=1
                        if a.widx.check('...',*p,rel,ot,o)!=((ot,rel,o) in T): oops('OWN DIFFERS',seed,step,(p,rel,ot,o),s); return
        if b and a.rows()!=b.rows(): oops('ROWS',seed,step,('bound',seam.BOUND,'owc',bool(owc),'n-s',[list(set(map(str,p.items()))-set(map(str,q.items())))[:3] if hasattr(p,'items') else 0 for p,q in zip(a.rows(),b.rows())]),s); break
        C['row states']+=bool(b)
    else:
        keep=core.MAX_PATH_COUNT; core.MAX_PATH_COUNT=LIM; c=mk('r'); c.widx.idx.max_closure_fanout=0; c.widx.idx._plain=True
        wm=W.outbox_watermark(c.session,c.store_id)
        for op,x in glue.triples(c.rs,[('add',t) for t in sorted(a.stored)]): c.widx.add_tuple(*x)
        c.proc.run_cascade(wm); c.session.commit(); C['rebuilds']+=1; core.MAX_PATH_COUNT=keep
        if a.rows()[1:]!=c.rows()[1:]: oops('REBUILD',seed,99,'shipped too' if b and b.rows()[1:]!=c.rows()[1:] else 'prototype only',s)
        c.close()
    a.close(); b and b.close()
f,n=map(int,sys.argv[1:3]); eng=None; end=time.process_time()+float(os.environ.get('SECS',1e9))
for i in range(f,f+n):
    if time.process_time()>end: print('stopped before',i); break
    if eng is None or not DSN and i%15==0:
        if DSN: eng=create_engine(DSN); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
        else: eng=W._memory_engine(None)
    try: case(i,eng)
    except Exception as e:
        oops('EXC '+type(e).__name__,i,0,e,''); eng=None
        if os.environ.get('TB'): raise
print(dict(first=f,db='pg' if DSN else 'sqlite',ref=REF,cpu=round(time.process_time()),**C),{k:seam.STAT[k] for k in('early','wide','spills','cycles','across','down','everyone','keys','twin_batches','twin_reads')})
