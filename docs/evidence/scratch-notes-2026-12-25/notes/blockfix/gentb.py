"""Independent generator/evaluator. gen.py FIRST N ; env DSN, SHIP (fraction compared with shipped), STEPS, BIG"""
import os, sys, random, json, time, warnings, traceback
from collections import Counter
warnings.simplefilter('ignore')
T=os.environ.get('PROTO', os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25')
sys.path[:0]=[T, os.getcwd(), os.getcwd()+'/src']
import seam, glue; glue.install()
from sqlalchemy import text
from sqlmodel import SQLModel, create_engine
from tests import cascade_world as W
from zanzibar.graphindex import core
from zanzibar.schema import AdmissionRejected
from zanzibar.graphindex.outbox import outbox_watermark
C=Counter(); LIM=core.MAX_PATH_COUNT
# expr: ('d',[(kind)]) kinds 'u','*','g' ; ('r',rel) ; ('f',rel) from up ; (op,a,b)
def show(e):
    if e[0]=='d': return '['+', '.join({'u':'user','*':'user:*','g':'group#member','v':'folder#v0'}[k] for k in e[1])+']'
    if e[0]=='r': return e[1]
    if e[0]=='f': return e[1]+' from up'
    return '('+show(e[1])+{'or':' or ','and':' and ','not':' but not '}[e[0]]+show(e[2])+')'
def mkschema(r):
    out={}
    gexcl=r.random()<.35
    for t in ('folder','doc'):
        R={}; n=r.randint(3,5)
        def direct():
            k=[x for x in 'u*g' if r.random()<{'u':.7,'*':.4,'g':.6}[x]] or ['u']
            if t=='doc' and r.random()<.2: k.append('v')
            return ('d',k)
        for i in range(n):
            nm=f'v{i}'
            def leaf():
                x=r.random()
                if i and x<.38: return ('r',f'v{r.randrange(i)}')
                if x<.62: 
                    # from up: for docs parents are folders; folder parents are folders (recursion allowed on self or lower)
                    if t=='doc': return ('f',f'v{r.randrange(3)}')
                    return ('f',f'v{r.randrange(i+1)}')
                return direct()
            def tree(d,neg=False):
                if d==0: return leaf()
                op=r.choice(['or','and','not','not'])
                a=tree(r.randrange(d)); b=tree(r.randrange(d))
                if op=='not': b=clean(b)
                return (op,a,b)
            def clean(e):  # no self recursion under negation
                if e[0]=='f' and t=='folder' and e[1]==nm: return ('d',['u'])
                if e[0] in('or','and','not'): return (e[0],clean(e[1]),clean(e[2]))
                return e
            if i==0: e=direct()
            else:
                e=tree(r.choice([1,2,2,3]))
                if t=='folder' and r.random()<.4: e=('or',e,('f',nm))
                if r.random()<.35: e=('not',e,('d',['u']+(['g'] if r.random()<.4 else [])))
            R[nm]=e
        out[t]=R
    s='model\n  schema 1.1\ntype user\ntype group\n  relations\n'
    if gexcl: s+='    define raw: [user, group#member]\n    define out: [user]\n    define member: raw but not out\n'
    else: s+='    define member: [user, group#member]\n'
    for t in out: s+=f'type {t}\n  relations\n    define up: [folder]\n'+''.join(f'    define {n}: {show(e)}\n' for n,e in out[t].items())
    return gexcl,out,s
def evaluate(gexcl,sch,held,names,people):
    """sets of people per (type,rel,name); 'ghost' stands for anybody never named."""
    U=frozenset(people)|{'ghost'}; at={}
    for sp,st,sn,rel,ot,on in held: at.setdefault((ot,on,rel),[]).append((st,sn,sp))
    A={}
    def D(t,o,rel,kinds):
        s=set()
        for st,sn,sp in at.get((t,o,rel),()):
            kd='*' if sn=='*' else {'user':'u','group':'g','folder':'v'}[st]
            if kinds and kd not in kinds: continue
            if st=='user': s|= U if sn=='*' else {sn}
            else: s|=A.get((st,sp,sn),set())
        return s
    def fix(keys,f):
        for k in keys: A[k]=set()
        ch=True
        while ch:
            ch=False
            for k in keys:
                n=f(k)
                if n!=A[k]: assert n>=A[k]; A[k]=n; ch=True
    raw='raw' if gexcl else 'member'
    fix([('group','member',g) for g in names['group']], lambda k: D('group',k[2],raw,0)-(D('group',k[2],'out',0) if gexcl else set()))
    for t in ('folder','doc'):
        for n,e in sch[t].items():
            def ev(o,e):
                if e[0]=='d': return D(t,o,n,e[1])
                if e[0]=='r': return A[t,e[1],o]
                if e[0]=='f': return set().union(*(A.get((st,e[1],sn),set()) for st,sn,sp in at.get((t,o,'up'),())))
                a,b=ev(o,e[1]),ev(o,e[2]); return a|b if e[0]=='or' else a&b if e[0]=='and' else a-b
            fix([(t,n,o) for o in names[t]], lambda k: ev(k[2],e))
    return A
def kinds(e): return set(e[1]) if e[0]=='d' else set() if e[0] in 'rf' else kinds(e[1])|kinds(e[2])
def stored_answers(w,keys,people):
    """my own reading of the tables"""
    q=lambda s: w.session.execute(text(s),dict(s=w.store_id)).fetchall()
    N={(p,t,n,wc):i for i,p,t,n,wc in q('select id,predicate,type,name,wildcard from zanzibar_node where store_id=:s')}
    into={}
    for a,b in q('select subject_id,object_id from zanzibar_edge where store_id=:s and indirect_edge_count>0'): into.setdefault(b,set()).add(a)
    res={o:(json.loads(a),set(json.loads(b))) for o,a,b in q('select object_node_id,stars,neg from zanzibar_residue where store_id=:s')}
    star=N.get(('...','user','*','any')); out={}
    for t,rel,n in keys:
        x=N.get((rel,t,n,'')); s=set()
        if x is not None:
            I=into.get(x,set()); st,neg=res.get(x,([],set())); al=star in I; rs=['user','...'] in [list(z) for z in st]
            for p in [*people,'ghost']:
                i=N.get(('...','user',p,''))
                if al or i in I or rs and i not in neg: s.add(p)
        out[t,rel,n]=s
    return out
def replay(w):
    """outbox net must equal the set of present pairs (by name), derived+plain"""
    net=Counter()
    for (a,*k),c in w.outbox().items(): net[tuple(k)]+= c if a=='ADDED' else -c
    return net
def case(seed,eng):
    r=random.Random(seed*104729+77); gexcl,sch,s=mkschema(r); big=r.random()<float(os.environ.get('BIG','.5'))
    people=[f'p{i}' for i in range(r.choice([14,22]) if big else 6)]
    names=dict(group=['g0','g1','g2','g3'],folder=[f'f{i}' for i in range(8 if big else 4)],doc=[f'd{i}' for i in range(26 if big else 6)])
    seam.BOUND=int(os.environ.get('FB') or r.choice([50000,50000,300,60,12,3,1])); glue.SIDE=os.environ.get('SIDE') or r.choice([None,None,None,'across','down']); core.MAX_PATH_COUNT=r.choice([LIM,LIM,LIM,2]); cap=r.choice([0,0,0,40,12])
    par=r.choice(['off','off','residue','full'])
    ship=r.random()<float(os.environ.get('SHIP','.5'))
    def mk(n):
        w=W.World(eng,s,store_id=f'{n}{seed}',paranoia=par if n=='a' else 'off')
        if cap: w.widx.idx.max_closure_fanout=cap
        return w
    try: a=mk('a')
    except (ValueError,NotImplementedError) as e: C['schema refused']+=1; return
    b=mk('b') if ship else None
    if b: b.widx.idx._plain=True
    C['schemas']+=1; C['big']+=big; C['recursive']+=any(p.scc is not None for p in a.rs.compiled.plans.values())
    keys=[('group','member',g) for g in names['group']]+[(t,n,o) for t in sch for n in sch[t] for o in names[t]]
    def anytuple():
        x=r.random()
        if x<.3:
            rel='raw' if gexcl else 'member'
            if gexcl and r.random()<.25: return ('...','user',r.choice(people),'out','group',r.choice(names['group']))
            if r.random()<.25: return ('member','group',r.choice(names['group']),rel,'group',r.choice(names['group']))
            return ('...','user',r.choice(people),rel,'group',r.choice(names['group']))
        t=r.choice(['folder','doc','doc']); o=r.choice(names[t])
        if x<.55:
            q=r.choice(names['folder'])
            return ('...','folder',q,'up',t,o)
        rel=r.choice(list(sch[t])); ks=sorted(kinds(sch[t][rel]))
        if not ks: return anytuple()
        k=r.choice(ks)
        return {'u':('...','user',r.choice(people),rel,t,o),'*':('...','user','*',rel,t,o),'g':('member','group',r.choice(names['group']),rel,t,o),'v':('v0','folder',r.choice(names['folder']),rel,t,o)}[k]
    held=set(); 
    for step in range(int(os.environ.get('STEPS',9))):
        now=set(held); ops=[]
        def ad(x):
            if x not in now: now.add(x); ops.append(('add',x))
        def rm(x): now.discard(x); ops.append(('remove',x))
        mode=r.choice(['mix','mix','leave','swap','wide','one']) if step else 'seed'
        if mode=='seed':
            for _ in range(90 if big else 22): 
                x=anytuple()
                if x[0]=='member' and x[4]=='group' and x[2]>=x[5]: continue
                ad(x)
        elif mode=='mix':
            for _ in range(r.choice([2,4,9])):
                if now and r.random()<.5: rm(r.choice(sorted(now)))
                else: ad(anytuple())
        elif mode=='leave':       # everything of some people, some of it back in the same write
            for p in r.sample(people,r.choice([1,2,4])):
                m=[x for x in sorted(now) if x[2]==p]
                for x in m: rm(x)
                for x in m:
                    if r.random()<.4: ad(x)
        elif mode=='swap':        # parents and stars change together with joins
            for x in [x for x in sorted(now) if x[3]=='up' or x[2]=='*']:
                if r.random()<.35:
                    rm(x)
                    if x[3]=='up': ad(x[:2]+(r.choice(names['folder']),)+x[3:])
            ad(anytuple())
        elif mode=='wide':        # one person / many on a widely used group, together with a loss
            g=r.choice(names['group']); rel='raw' if gexcl else 'member'
            for p in r.sample(people,r.choice([1,3,6])):
                x=('...','user',p,rel,'group',g); (rm if x in now else ad)(x)
            ups=[x for x in sorted(now) if x[2]=='*' or x[3]=='out']
            if ups: rm(r.choice(ups))
        else: 
            if now and r.random()<.5: rm(r.choice(sorted(now)))
            else: ad(anytuple())
        if r.random()<.06: ops.append(('remove',('...','user','nobody','v0','doc','d0')))   # must be refused, late
        if not ops: continue
        if step==0: keep=(core.MAX_PATH_COUNT,cap); core.MAX_PATH_COUNT=LIM; a.widx.idx.max_closure_fanout=0; b and setattr(b.widx.idx,'max_closure_fanout',0)
        how=r.choice(['write','write','calls'])
        def go(w,fast):
            try:
                if fast and how=='write': glue.write(w.widx,w.proc,w.rs,ops)
                else:
                    wm=outbox_watermark(w.session,w.store_id)
                    for op,x in glue.triples(w.rs,ops): (w.widx.add_tuple if op=='add' else w.widx.remove_tuple)(*x)
                    w.proc.run_cascade(wm)
                w.session.commit(); return 'ok'
            except AdmissionRejected as e: w.session.rollback(); return type(e).__name__     # _bumped NOT cleared
            
        x=go(a,True); y=go(b,False) if b else x
        if step==0: core.MAX_PATH_COUNT=keep[0]; a.widx.idx.max_closure_fanout=keep[1]; b and setattr(b.widx.idx,'max_closure_fanout',keep[1])
        C['write '+x]+=1; C['mode '+mode]+=1
        def bad(k,m): C['** '+k]+=1; print('**',k,'seed',seed,'step',step,mode,how,'bound',seam.BOUND,'side',glue.SIDE,'par',par,'cap',cap,'paths',core.MAX_PATH_COUNT if core.MAX_PATH_COUNT!=LIM else '-',str(m)[:500],flush=True); os.environ.get('V') and print(s,ops)
        if x!=y: bad('REFUSAL',(x,y)); break
        if x=='ok': held=now
        elif step==0: break
        want=evaluate(gexcl,sch,held,names,people); got=stored_answers(a,keys,people)
        C['facts']+=len(keys)*(len(people)+1); C['true']+=sum(map(len,want.values()))
        al=[(k,got[k]-want[k]) for k in keys if got[k]-want[k]]; dn=[(k,want[k]-got[k]) for k in keys if want[k]-got[k]]
        if al or dn: bad('STALE ALLOW' if al else 'WRONG DENY',(al[:2],dn[:2])); break
        a.stored=set(held); grid=[]
        for _ in range(40):
            t,rel,o=r.choice(keys); z=r.random(); grid.append((('...','user',r.choice(people+['ghost']),rel,t,o) if z<.5 else ('...','user','*',rel,t,o) if z<.6 else ('member','group',r.choice(names['group']),rel,t,o)))
        al,dn=a.diffs(grid); C['oracle checks']+=len(grid)
        if al or dn: bad('ORACLE',(al[:2],dn[:2])); break
        if b:
            C['row states']+=1
            if a.rows()!=b.rows(): bad('ROWS',''); break
            if os.environ.get('OB','1')=='1' and replay(a)!=replay(b): bad('OUTBOX NET','');break
    a.session.rollback(); a.close(); b and b.close()
f,n=map(int,sys.argv[1:3]); eng=None; DSN=os.environ.get('DSN'); end=time.process_time()+float(os.environ.get('SECS',1e9)); i=f
for i in range(f,f+n):
    if time.process_time()>end: break
    if eng is None or not DSN and (i-f)%10==0 :
        if DSN:
            eng=create_engine(DSN); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
        else: eng=W._memory_engine(None)
    try: case(i,eng)
    except Exception as e:
        C['** EXC '+type(e).__name__]+=1; print('** EXC',i,'bound',seam.BOUND,'side',glue.SIDE,type(e).__name__,str(e)[:300],chr(10).join(x for x in traceback.format_exc().splitlines() if "site-packages" not in x),flush=True); eng=None
print('DONE',f,'..',i,'pg' if DSN else 'sqlite',dict(sorted(C.items())),{k:seam.STAT[k] for k in ('early','wide','spills','cycles','across','down','everyone','keys','sabotaged')})
