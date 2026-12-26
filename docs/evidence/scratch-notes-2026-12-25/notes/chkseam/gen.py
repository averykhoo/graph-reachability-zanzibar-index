"""My own schema generator, own evaluator. Schema = {(type,rel): expr}; expr tuples:
('d', [(stype, spred|None, wild)]), ('c', rel), ('t', rel, ts), ('or'|'and', [..]), ('not', a, b)"""
import random, functools
def render(ast, types):
    def e(x, top=False):
        k=x[0]
        if k=='d': return '['+', '.join(t+(':*' if w else '')+(f'#{p}' if p else '') for t,p,w in x[1])+']'
        if k=='c': return x[1]
        if k=='t': return f'{x[1]} from {x[2]}'
        s = {'or':' or ','and':' and '}.get(k)
        s = s.join(e(y) for y in x[1]) if s else f'{e(x[1])} but not {e(x[2])}'
        return s if top else f'({s})'
    out=['model','  schema 1.1']
    for t in types:
        out.append(f'type {t}')
        rs=[r for (a,r) in ast if a==t]
        if rs: out.append('  relations')
        for r in rs: out.append(f'    define {r}: {e(ast[t,r],True)}')
    return '\n'.join(out)+'\n'
def leaves(x):
    if x[0] in 'dct': yield x
    elif x[0]=='not': yield from leaves(x[1]); yield from leaves(x[2])
    else:
        for y in x[1]: yield from leaves(y)
def gen(r, wildu):
    types=['user','group','folder','doc'][:r.choice([3,4,4])]
    ast={}; objs=types[1:]
    rels={t:['parent']+[f'r{i}' for i in range(r.choice([2,3,4]))] for t in objs}
    rels['group']=['member']+[f'r{i}' for i in range(r.choice([0,1,2]))]
    for i,t in enumerate(objs):
        for j,rel in enumerate(rels[t]):
            if rel=='parent':
                ps=[(p,None,r.random()<.15) for p in objs[1:i+1+0] if p!='doc' or r.random()<.5] or [('group',None,False)]
                ast[t,rel]=('d',ps); continue
            def usr():
                o=[('user',None,False)]
                if r.random()<.45: o.append(('user',None,True))
                if r.random()<.6:
                    gt=r.choice(objs[:i+1]); gr=r.choice(rels[gt] if gt!=t else rels[t][:j+1])
                    if gr!='parent': o.append((gt,gr,wildu and r.random()<.3))
                return ('d',list(dict.fromkeys(o)))
            def leaf():
                x=r.random(); prev=[q for q in rels[t][:j] if q!='parent']
                if x<.3 and prev: return ('c',r.choice(prev))
                if x<.6 and 'parent' in rels[t]:
                    pts=[p for p,_,_ in ast[t,'parent'][1]]
                    cand=[q for q in rels[pts[0]] if q!='parent']
                    if t in pts and r.random()<.7: return ('t',rel if rel in cand else r.choice(cand),'parent')
                    return ('t',r.choice(cand),'parent')
                return usr()
            def ex(d):
                x=r.random()
                if d==0 or x<.3: return leaf()
                if x<.55: return ('or',[ex(d-1),ex(d-1)])
                if x<.75: return ('and',[ex(d-1),ex(d-1)])
                return ('not',ex(d-1),ex(d-1))
            ast[t,rel]=ex(2)
            if not any(l[0]=='d' for l in leaves(ast[t,rel])) and r.random()<.7:
                ast[t,rel]=('or',[usr(),ast[t,rel]])
    return ast,types
def pool(ast,ow=()):
    s=set()
    for (t,rel),x in ast.items():
        for l in leaves(x):
            if l[0]!='d': continue
            for st,sp,w in l[1]:
                names=[f'{st[0]}{i}' for i in range(5 if st=='user' else 3)]
                for sn in (['*'] if w else names):
                    for o in [f'{t[0]}{i}' for i in range(3)]+(['*'] if (t,rel) in ow else []):
                        s.add((sp or '...',st,sn,rel,t,o))
    return sorted(s)
def evaluate(ast,tuples,user):
    """Everything user:<user> (a concrete bare subject) is a member of, as {(t,o,rel)}; no object
    wildcards. Strata by negation depth, least fixpoint in each."""
    names={}
    by={}
    for sp,st,sn,rel,t,o in tuples:
        by.setdefault((t,o,rel),[]).append((sp,st,sn))
        names.setdefault(t,set()).add(o)
        if sn!='*': names.setdefault(st,set()).add(sn)
    deps={}
    for k,x in ast.items():
        t=k[0]; d=deps[k]=set()
        def go(x,neg):
            if x[0]=='d': d.update(((s,p),neg) for s,p,_ in x[1] if p)
            elif x[0]=='c': d.add(((t,x[1]),neg))
            elif x[0]=='t': d.update(((p,x[1]),neg) for p,_,_ in ast[t,x[2]][1] if (p,x[1]) in ast)
            elif x[0]=='not': go(x[1],neg); go(x[2],True)
            else:
                for y in x[1]: go(y,neg)
        go(x,False)
    lv=dict.fromkeys(ast,0)
    for _ in range(len(ast)**2+2):
        ch=False
        for k in ast:
            n=max([lv[q]+neg for q,neg in deps[k]],default=0)
            if n>lv[k]: lv[k]=n; ch=True
        if not ch: break
    else: raise ValueError('unstratified')
    yes=set()
    def sat(x,t,o,rel):
        k=x[0]
        if k=='d':
            ok={(s,p or '...',w) for s,p,w in x[1]}
            for sp,st,sn in by.get((t,o,rel),()):
                if (st,sp,sn=='*') not in ok: continue
                if sp=='...':
                    if st=='user' and sn in('*',user): return True
                elif sn=='*':
                    if any((st,n,sp) in yes for n in names.get(st,())): return True
                elif (st,sn,sp) in yes: return True
            return False
        if k=='c': return (t,o,x[1]) in yes
        if k=='t':
            for sp,st,sn in by.get((t,o,x[2]),()):
                if sp!='...': continue
                if any((st,n,x[1]) in yes for n in (names.get(st,()) if sn=='*' else (sn,))): return True
            return False
        if k=='or': return any([sat(y,t,o,rel) for y in x[1]])
        if k=='and': return all([sat(y,t,o,rel) for y in x[1]])
        return sat(x[1],t,o,rel) and not sat(x[2],t,o,rel)
    for L in range(max(lv.values())+1):
        ks=[k for k in ast if lv[k]==L]
        while True:
            new={(t,o,rel) for t,rel in ks for o in names.get(t,()) if (t,o,rel) not in yes and sat(ast[t,rel],t,o,rel)}
            if not new: break
            yes|=new
    return yes
