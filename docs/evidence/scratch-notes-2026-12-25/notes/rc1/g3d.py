"""rc1 own generator + evaluator + table reader. g2.py FIRST N; env DSN SHIP STEPS SECS FB ROUTE WILD PLAINA"""
import os,sys,random,json,time,warnings,traceback
from collections import Counter
warnings.simplefilter('ignore')
T=os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[T,os.getcwd(),os.getcwd()+'/src']
import seam,glue; glue.install()
from sqlalchemy import text
from sqlmodel import SQLModel,create_engine
from tests import cascade_world as W
from zanzibar.graphindex import core
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.schema import AdmissionRejected
C=Counter(); LIM=core.MAX_PATH_COUNT; KEEP=os.environ.get
def sh(e):
    k=e[0]
    if k=='d': return '['+', '.join(e[1])+']'
    if k=='r': return e[1]
    if k=='f': return e[1]+' from up'
    return '('+sh(e[1])+{'|':' or ','&':' and ','-':' but not '}[k]+sh(e[2])+')'
def schema(r):
    """groups boolean or not; folder & doc relations in strata; a stratum may be a mutually recursive pair"""
    wild=r.random()<float(KEEP('WILD',.25)); gx=r.random()<.4; dirs=['user','bot','user:*','bot:*','group#member']+(['group:*#member'] if wild else [])
    def D(must=()):
        k=list(must)+[x for x in dirs if r.random()<(.45 if x!='group:*#member' else .5)]; return ('d',tuple(dict.fromkeys(k)) or ('user',))
    out={}
    for t in ('folder','doc'):
        strata=[]; done=[]
        def leaf(neg):
            x=r.random()
            if done and x<.4: return ('r',r.choice(done))
            if x<.65:
                c=done if t=='folder' else [n for s in out['folder'] for n in s]
                if c: return ('f',r.choice(c))
            return D()
        def tree(d):
            if d==0: return leaf(0)
            return (r.choice('|&--'),tree(r.randrange(d)),tree(r.randrange(d)))
        i=0
        for _ in range(r.choice([3,4,5])):
            z=r.random()
            if t=='folder' and z<.25 and done:      # mutual pair
                a,b=f'w{i}',f'w{i+1}'; i+=2
                mk=lambda o: (r.choice('-&-'),('|',tree(1),('f',o)),tree(r.randrange(2)))
                strata.append({a:mk(b),b:mk(a)})
            else:
                n=f'w{i}'; i+=1; e=D(('user',)) if not done else tree(r.choice([1,2,2,3]))
                if t=='folder' and done and r.random()<.5: e=('|',e,('f',n)); 
                if done and r.random()<.5: e=('-',e,D(('user',)))
                strata.append({n:e})
            done+=strata[-1]
        out[t]=strata
    s='model\n  schema 1.1\ntype user\ntype bot\ntype group\n  relations\n'
    s+=('    define raw: [user, bot, group#member]\n    define out: [user, bot]\n    define member: raw but not out\n' if gx else '    define member: [user, bot, group#member]\n')
    for t in out: s+=f'type {t}\n  relations\n    define up: [folder]\n'+''.join(f'    define {n}: {sh(e)}\n' for st in out[t] for n,e in st.items())
    return gx,out,s
def tkind(x): return x[1]+(':*' if x[2]=='*' else '')+('' if x[0]=='...' else '#'+x[0])
def truth(gx,sch,held,names,P):
    at={}
    for x in held: at.setdefault((x[4],x[5],x[3]),[]).append(x)
    A={}; ofT={t:{p for p in P if p[0]==t} for t in ('user','bot')}
    def D(t,o,rel,ks):
        s=set()
        for x in at.get((t,o,rel),()):
            if ks and tkind(x) not in ks: continue
            if x[0]=='...': s|=ofT[x[1]] if x[2]=='*' else {(x[1],x[2])}
            elif x[2]=='*': 
                for g in names[x[1]]: s|=A[x[1],x[0],g]
            else: s|=A[x[1],x[0],x[2]]
        return s
    def lfp(keys,f):
        for k in keys: A[k]=set()
        go=True
        while go:
            go=False
            for k in keys:
                v=f(k)
                if v!=A[k]: assert v>A[k]; A[k]=v; go=True
    if gx:
        lfp([('group','member',g) for g in names['group']],lambda k:D('group',k[2],'raw',0)-D('group',k[2],'out',0))
    else: lfp([('group','member',g) for g in names['group']],lambda k:D('group',k[2],'member',0))
    for t in ('folder','doc'):
        for st in sch[t]:
            def ev(n,o,e):
                if e[0]=='d': return D(t,o,n,e[1])
                if e[0]=='r': return A[t,e[1],o]
                if e[0]=='f': 
                    s=set()
                    for x in at.get((t,o,'up'),()): s|=A['folder',e[1],x[2]]
                    return s
                a,b=ev(n,o,e[1]),ev(n,o,e[2]); return a|b if e[0]=='|' else a&b if e[0]=='&' else a-b
            lfp([(t,n,o) for n in st for o in names[t]],lambda k:ev(k[1],k[2],st[k[1]]))
    return A
def table(w,keys,P):
    q=lambda s:w.session.execute(text(s),dict(s=w.store_id)).fetchall()
    N={(p,t,n,c):i for i,p,t,n,c in q('select id,predicate,type,name,wildcard from zanzibar_node where store_id=:s')}; into={}
    for a,b in q('select subject_id,object_id from zanzibar_edge where store_id=:s and indirect_edge_count>0'): into.setdefault(b,set()).add(a)
    res={o:({tuple(z) for z in json.loads(a)},set(json.loads(b))) for o,a,b in q('select object_node_id,stars,neg from zanzibar_residue where store_id=:s')}
    pid={p:N.get(('...',*p,'')) for p in P}; out={}
    for t,rel,n in keys:
        i=N.get((rel,t,n,'')); I=into.get(i,set()) if i else set(); st,neg=res.get(i,(set(),set())); s=set()
        for p in P:
            j=pid[p]
            if N.get(('...',p[0],'*','any'),-1) in I or j is not None and j in I or (p[0],'...') in st and j not in neg: s.add(p)
        out[t,rel,n]=s
    return out
def kinds(e): return list(e[1]) if e[0]=='d' else [] if e[0] in 'rf' else kinds(e[1])+kinds(e[2])
def send(w,ops,how,r):
    idx=w.widx.idx
    def ed(o):
        for op,x in glue.triples(w.rs,o): (w.widx.add_tuple if op=='add' else w.widx.remove_tuple)(*x)
    wm=outbox_watermark(w.session,w.store_id); G=lambda o:glue.write(w.widx,w.proc,w.rs,o); k=r.randrange(len(ops)+1); a,b=ops[:k],ops[k:]
    if how=='one': G(ops)
    elif how=='pub': ed(ops); w.proc.run_cascade(wm)
    elif how=='pub2': ed(a); w.proc.run_cascade(wm); ed(b); w.proc.run_cascade(wm)
    elif how=='pub3':                       # each half its own watermark, one transaction
        ed(a); w.proc.run_cascade(wm); wm=outbox_watermark(w.session,w.store_id); ed(b); w.proc.run_cascade(wm)
    elif how=='g+g': G(a) if a else 0; G(b) if b else 0
    elif how=='g+p': G(a) if a else 0; ed(b); w.proc.run_cascade(wm); w.proc.run_cascade(wm)      # cascade said twice
    elif how=='in':                         # a batching caller: one call round several glue.writes
        with seam.call(idx):
            G(a) if a else 0; G(b) if b else 0
    elif how=='in2':
        with seam.call(idx): ed(a); w.proc.run_cascade(wm); ed(b); w.proc.run_cascade(wm)
    elif how=='late':                       # edges in calls; an open call for the cascades: old mark first, then a mark in the middle
        ed(a)
        with seam.call(idx): w.proc.run_cascade(wm); m=outbox_watermark(w.session,w.store_id); ed(b); w.proc.run_cascade(m)
HOW=('one','pub','pub','pub2','pub3','g+g','g+p','in','in2','late')
def net(w):
    c=Counter()
    for (a,*k),n in w.outbox().items(): c[tuple(k)]+=n if a=='ADDED' else -n
    return c
def case(seed,eng):
    r=random.Random(f'rc1 {seed}'); gx,sch,s=schema(r); big=r.random()<.5
    P=[('user',f'u{i}') for i in range(24 if big else 5)]+[('bot',f'b{i}') for i in range(8 if big else 2)]; PG=P+[('user','ghost'),('bot','ghost')]
    names=dict(group=[f'g{i}' for i in range(5)],folder=[f'f{i}' for i in range(12 if big else 4)],doc=[f'd{i}' for i in range(28 if big else 5)])
    seam.BOUND=int(KEEP('FB') or r.choice([50000,300,60,20,7,3,2,1])); glue.SIDE=r.choice([None,None,None,'across','down']); par=r.choice(['off','off','residue','full']); cap=r.choice([0,0,0,0,30]); pc=r.choice([LIM,LIM,LIM,3]); ship=r.random()<float(KEEP('SHIP','.4'))
    mk=lambda n,p:W.World(eng,s,store_id=f'{n}{seed}',paranoia=p)
    try: a=mk('a',par)
    except (ValueError,NotImplementedError) as e: C['schema refused']+=1; return
    b=mk('b','off') if ship else None
    if b: b.widx.idx._plain=True
    if KEEP('PLAINA'): a.widx.idx._plain=True
    C['schemas']+=1; C['big']+=big; C['mutual']+=any(len(x) > 1 for x in sch['folder']); C['wild']+='group:*#member' in s
    keys=[('group','member',g) for g in names['group']]+[(t,n,o) for t in sch for st in sch[t] for n in st for o in names[t]]; rel_of={t:{n:kinds(e) for st in sch[t] for n,e in st.items()} for t in sch}; gr='raw' if gx else 'member'
    def tup():
        z=r.random()
        if z<.28:
            g=r.choice(names['group'])
            if gx and z<.07: return ('...',*r.choice(P),'out','group',g)
            if z<.11: return ('member','group',r.choice(names['group']),gr,'group',g)
            return ('...',*r.choice(P),gr,'group',g)
        t=r.choice(['folder','doc']); o=r.choice(names[t])
        if z<.5: return ('...','folder',r.choice(names['folder']),'up',t,o)
        n=r.choice([n for n,k in rel_of[t].items() if k]); k=r.choice(rel_of[t][n])
        return val(k)+(n,t,o)
    def val(k):
        if k in('user','bot'): return ('...',*r.choice([p for p in P if p[0]==k]))
        if k in('user:*','bot:*'): return ('...',k[:-2],'*')
        return ('member','group','*' if '*' in k else r.choice(names['group']))
    held=set(); last=[]
    for step in range(int(KEEP('STEPS',8))):
        now=set(held); ops=[]
        def ad(x):
            if x not in now: now.add(x); ops.append(('add',x))
        def rm(x):
            if x in now: now.discard(x); ops.append(('remove',x))
        m=r.choice(['mix','mix','diag','undiag','undo','crowd','move','churn']) if step else 'seed'
        if m=='seed':
            for _ in range(120 if big else 24):
                x=tup()
                if x[4]=='group' and x[1]=='group' and x[2]>=x[5]: continue
                ad(x)
        elif m=='mix':
            for _ in range(r.choice([1,3,10])):
                rm(r.choice(sorted(now))) if now and r.random()<.5 else ad(tup())
        elif m=='diag':          # N people on N objects, all different, with some losses
            t=r.choice(['folder','doc']); c=[n for n,k in rel_of[t].items() if 'user' in k]; n=r.choice(c); ps=r.sample(P,min(len(P),len(names[t]))); ob=r.sample(names[t],len(names[t]))
            for p,o in zip([p for p in ps if p[0]=='user'],ob): x=('...',*p,n,t,o); (rm if x in now else ad)(x)
        elif m=='undiag':        # one lone grant off every object
            seen=set()
            for x in sorted(now,key=lambda _:r.random()):
                if x[2]!='*' and x[1] in('user','bot') and x[5] not in seen and x[4]!='group': seen.add(x[5]); rm(x)
        elif m=='undo': 
            for op,x in reversed(last): (rm if op=='add' else ad)(x)
        elif m=='crowd':
            g=r.choice(names['group'])
            for p in r.sample(P,r.choice([1,4,len(P)])): x=('...',*p,gr,'group',g); (rm if x in now else ad)(x)
            st=[x for x in sorted(now) if x[2]=='*']
            if st: rm(r.choice(st))
        elif m=='move':
            for x in sorted(now):
                if x[3]=='up' and r.random()<.4: rm(x); ad(x[:2]+(r.choice(names['folder']),)+x[3:])
        elif m=='churn':         # there and back inside one write
            for x in r.sample(sorted(now),min(len(now),6)):
                rm(x)
                if r.random()<.6: ad(x)
            for _ in range(3): x=tup(); ad(x); r.random()<.5 and rm(x)
        if r.random()<.07: ops.insert(r.randrange(len(ops)+1),('remove',('...','user','nobody','up' if 0 else 'member' if not gx else 'raw','group','g0')))
        if not ops: continue
        core.MAX_PATH_COUNT=LIM if not step else pc
        for w in (a,b):
            if w: w.widx.idx.max_closure_fanout=cap if step else 0
        how=KEEP('ROUTE') or r.choice(HOW); z=r.random()
        def go(w):
            try: 
                if w is b: send(w,ops,'pub',random.Random(z))
                else: send(w,ops,how,random.Random(z))
                w.session.commit(); return 'ok'
            except AdmissionRejected as e: w.session.rollback(); return type(e).__name__
        x=go(a); y=go(b) if b else x; C['write '+x]+=1; C['how '+how]+=1; C['mode '+m]+=1; C['ops']+=len(ops)
        def bad(k,z): C['** '+k]+=1; print('**',k,'seed',seed,'step',step,m,how,'bound',seam.BOUND,'side',glue.SIDE,'par',par,'cap',cap,'pc',pc if pc!=LIM else '-',str(z)[:600],flush=True); KEEP('V') and print(s,ops)
        if (x=='ok')!=(y=='ok'): bad('REFUSAL',(x,y)); break
        if x!=y: C['other reason']+=1
        if x=='ok': held=now; last=ops
        elif not step: break
        want=truth(gx,sch,held,names,PG); got=table(a,keys,PG); C['facts']+=len(keys)*len(PG); C['true']+=sum(map(len,want.values()))
        al=[(k,sorted(got[k]-want[k])) for k in keys if got[k]-want[k]]; dn=[(k,sorted(want[k]-got[k])) for k in keys if want[k]-got[k]]
        if al or dn: bad('STALE ALLOW' if al else 'WRONG DENY',(len(al),len(dn),al[:2],dn[:2])); break
        a.stored=set(held); g=[]
        for _ in range(20):
            t,n,o=r.choice(keys); p=r.choice(PG); g.append(('...',*p,n,t,o) if r.random()<.6 else ('member','group',r.choice(names['group']),n,t,o) if r.random()<.7 else ('...',p[0],'*',n,t,o))
        l,d=a.diffs(g); C['oracle']+=len(g)
        if l or d: bad('ORACLE',(l[:2],d[:2])); break
        if b:
            C['row states']+=1
            if a.rows()!=b.rows(): bad('ROWS',''); break
            if net(a)!=net(b): bad('OUTBOX NET',''); break
            if seam.BOUND>=int(KEEP('SKIPB',50000)):
                core.MAX_PATH_COUNT=r.choice([LIM,2,3]); c2=r.choice([0,0,15]); ops=[(r.choice(['add','add','remove']),tup()) for _ in range(8)]; saw=[]
                ops=[(o if (x_ in now)==(o=='remove') or r.random()<.3 and o=='remove' else ('remove' if x_ in now else 'add'),x_) for o,x_ in ops]
                for w in (a,b):
                    w.widx.idx.max_closure_fanout=c2; wm=outbox_watermark(w.session,w.store_id); z=[]
                    for op,x_ in ops:
                        try: 
                            for o2,y_ in glue.triples(w.rs,[(op,x_)]): (w.widx.add_tuple if o2=='add' else w.widx.remove_tuple)(*y_)
                            z.append('ok')
                        except AdmissionRejected as e: z.append(type(e).__name__); C['skip '+type(e).__name__]+=1
                    try: w.proc.run_cascade(wm); z.append('cascade ok')
                    except AdmissionRejected as e: z.append('cascade '+type(e).__name__)
                    w.session.flush(); saw.append((z,w.rows() if z[-1]=='cascade ok' else 0,net(w) if z[-1]=='cascade ok' else 0))
                C['skip probes']+=1
                if saw[0]!=saw[1]: [print('only',i,(saw[i][1][k] - saw[1-i][1][k]) if hasattr(saw[0][1][k],'__sub__') else [(q,saw[i][1][k][q]) for q in saw[i][1][k] if saw[i][1][k][q]!=saw[1-i][1][k].get(q)]) for k in range(3) for i in (0,1)]; print('net',saw[0][2]-saw[1][2],saw[1][2]-saw[0][2]); bad('SKIP DIFFERS',(ops,saw[0][0],saw[1][0],saw[0][1]==saw[1][1])); 
                for w in (a,b): w.session.rollback(); w.proc._bumped.clear()
    a.session.rollback(); a.close(); b and b.close()
if __name__=='__main__':
    f,n=map(int,sys.argv[1:3]); DSN=KEEP('DSN'); eng=None; end=time.process_time()+float(KEEP('SECS',1e9))
    for i in range(f,f+n):
        if time.process_time()>end: break
        if eng is None or not DSN and (i-f)%10==0:
            if DSN: eng=create_engine(DSN); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
            else: eng=W._memory_engine(None)
        try: case(i,eng)
        except Exception as e: C['** EXC '+type(e).__name__]+=1; print('** EXC',i,'bound',seam.BOUND,'side',glue.SIDE,type(e).__name__,str(e)[:300],traceback.format_exc().splitlines()[-6:-1],flush=True); eng=None
    print('DONE',f,'..',i,'pg' if DSN else 'sqlite',dict(sorted(C.items())),{k:seam.STAT[k] for k in ('early','wide','spills','cycles','across','down','everyone')})
