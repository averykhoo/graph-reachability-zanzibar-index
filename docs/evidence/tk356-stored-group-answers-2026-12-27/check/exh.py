"""Exhaustive: every schema of a small family x every tuple set up to a bound. python exh.py FAMILY BOUND [SECONDS]"""
import time
from vlib import *
from orc import PREDS
fam,B=sys.argv[1],int(sys.argv[2]); LIM=float(sys.argv[3]) if len(sys.argv)>3 else 1e9
HEAD='model\n  schema 1.1\ntype user\n'
def g(m,a,par): return f'type g\n  relations\n    define par: [{par}]\n    define m: {m}\n    define a: {a}\n'
def texts():
    if fam=='one':      # one type, all (m,a) over one- and two-atom expressions, one direct each
        at=['[g#m]','[g#a]','[g#m, g#a]','[g:*#m]','[g:*#a]']
        def es(o): 
            leaf=at+[o,'m from par','a from par']; out=list(leaf)
            for i,x in enumerate(leaf):
                for j,y in enumerate(leaf):
                    if i==j or (x[0]=='[' and y[0]=='['): continue
                    out.append(f'{x} but not {y}')
                    if i<j: out+= [f'{x} or {y}',f'{x} and {y}']
            return out
        for m in es('a'):
            for a in es('m'): yield HEAD+g(m,a,'g')
    else:               # two types, a derived reader on the second
        ms=['[g#m]','[g#a]','[g#m, g#a]','[g:*#m]','[g:*#a]','a','[g#m] or a','[g#a] or a','m from par','a from par','a or a from par','a or m from par','[g#a] but not [g:*#m]','[user]']
        as_=[x.replace('#m','#Z').replace('#a','#m').replace('#Z','#a') for x in ['[g#m]','[g#a]','[g:*#a]']]+['m','m or [g#m]','m or [g:*#a]','m from par','m or m from par','m but not [g#m]','m and [g#m]','m and m from par','[user]']
        vs=['[g#m] but not b','[g#a] but not b','b but not [g#m]','b but not [g#a]','b and [g#m]','b and [g#a]','m from par but not b','a from par but not b','b but not a from par','b and a from par','[g:*#a] but not b','(b or a from par) but not [g#m]']
        for m in ms:
            for a in as_:
                for b in ('[g#m]','[g#a]','m from par','[g:*#m]'):
                    for v in vs: yield HEAD+g(m,a,'g')+f'type d\n  relations\n    define par: [g]\n    define b: {b}\n    define v: {v}\n'
T=collections.Counter(); ex={}; pred=collections.Counter(); start=time.time(); full=True
ts=[t for t in texts()]; random.Random(1).shuffle(ts)
for text in ts:
    if time.time()-start>LIM: full=False; break
    ast=ok(text)
    if ast is None: T['refused']+=1; continue
    T['schemas']+=1; pair=asts(text); an={k:f(ast) for k,f in PREDS.items()}; M=an['mine']
    subs=[(p,'g','1') for p in ('m','a')]
    info={p:(M.up('g',p),{n:a.far('g',p) for n,a in an.items()}) for p in ('m','a')}
    N=['1','2']; tu=[]
    for (st,p,star,rel,ot,_) in slots(ast):
        for sn in (['*'] if star else N):
            if st=='user': continue
            for on in (N if ot=='g' else ['1']): tu.append((p,st,sn,rel,ot,on))
    seen=set(); missed_schema=set()
    for k in range(B+1):
        for c in itertools.combinations(tu,k):
            w=World(pair,c); T['worlds']+=1
            for p,st,sn in subs:
                a,b=w.with_rule(p,st,sn),w.no_rule(p,st,sn)
                for (ot,rel) in ast:
                    if rel=='par': continue
                    for on in (N if ot=='g' else ['1']):
                        T['queries']+=1; x,y=a(ot,on,rel),b(ot,on,rel)
                        if x==y: continue
                        if (ot,on)==(st,sn) and (rel==p or rel in info[p][0]): T['differ own']+=1; continue
                        tn=(ot,rel) in M.tainted; T['differ far '+('derived' if tn else 'plain')]+=1
                        if tn: seen.add((p,ot,rel))
                        for n in PREDS:
                            if (ot,rel) not in info[p][1][n]:
                                kd=f'MISSED {n} '+('derived' if tn else 'plain')+(' wrong ALLOW' if y else ' wrong DENY'); T[kd]+=1; missed_schema.add(kd)
                                if kd not in ex or len(ex[kd][0])+40*len(ex[kd][1])>len(text)+40*len(c): ex[kd]=(text,c,(p,st,sn),(ot,on,rel),x,y)
    for kd in missed_schema: T['schemas with '+kd]+=1
    for n in PREDS:
        P={(p,*k) for p in ('m','a') for k in info[p][1][n] if k in M.tainted}; pred[n+' predicted']+=len(P); pred[n+' predicted and seen']+=len(P&seen)
print('family',fam,'bound',B,'complete' if full else 'CUT OFF',f'{time.time()-start:.0f}s of {len(ts)} texts'); [print('  ',k,v) for k,v in sorted(T.items())]; print(dict(pred))
for k,e in ex.items(): print('==',k); print(e[0],*e[1:],sep='\n')
