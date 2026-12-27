"""Verifier's own library. Uses the author's shapes.py only as the thing under test."""
import random, sys, types, itertools, collections, warnings
from pathlib import Path
warnings.simplefilter('ignore')
ROOT=Path('.')
EV=ROOT/'docs/evidence/tk356-stored-group-answers-2026-12-27'
sys.path.insert(0,str(EV))
from tests import oracle as O
from shapes import Analysis
from zanzibar.schema import syntax as sx
from zanzibar.schema.parser import parse_schema_ast
SRC=(ROOT/'tests/oracle.py').read_text()
RULE="(subject[2] != '...' and subject[1] != '*' and subject == key)"
RET="        return sat(object_type, object_name, relation)\n"
assert SRC.count(RULE)==1 and SRC.count(RET)==1
def _mod(name,src):
    m=types.ModuleType(name); sys.modules[name]=m; exec(compile(src,name,'exec'),m.__dict__); return m
_X=SRC.replace(RET,"        return sat if object_name is None else sat(object_type, object_name, relation)\n")
ON=_mod('v_on',_X); OFF=_mod('v_off',_X.replace(RULE,'(False)'))
class World:
    """All answers of one subject share a memo (the memo depends on the subject only)."""
    def __init__(s,text_or_ast,tuples):
        s.on,s.off=ON.Oracle.__new__(ON.Oracle),OFF.Oracle.__new__(OFF.Oracle)
        if isinstance(text_or_ast,str): s.on.ast,s.off.ast=ON.parse_schema_ast(text_or_ast),OFF.parse_schema_ast(text_or_ast)
        else: s.on.ast,s.off.ast=text_or_ast
        s.on.tuples=[ON.OracleTuple(*t) for t in tuples]; s.off.tuples=[OFF.OracleTuple(*t) for t in tuples]
        n=s.on._universe; 
        cache={}
        def uni(t,q,_n=n):
            if q: return _n(t,q)
            if t not in cache: cache[t]=_n(t,q)
            return cache[t]
        s.on._universe=uni; s.off._universe=uni
    def with_rule(s,p,t,n): return s.on.check(p,t,n,None,None,None)
    def no_rule(s,p,t,n): return s.off.check(p,t,n,None,None,None)
def asts(text): return ON.parse_schema_ast(text),OFF.parse_schema_ast(text)
def walk(e):
    yield e
    for c in getattr(e,'children',()) or (): yield from walk(c)
    if isinstance(e,sx.Exclusion):
        yield from walk(e.base); yield from walk(e.subtract)
class Mine:
    """Own derivation. moved[(t,p)] = {key: {'own','far'}}: where a difference can sit.
    From sat()'s call sites: the rule fires at own (t,p). A Computed keeps the object; a granted [T#r] or a
    `from` parent moves to another object (or back to the own one by a self link: 'far' covers any object).
    A reader naming the subject's own shape (t,p) is blind to the OWN difference (identity test first) but NOT to a
    'far' one. refine: skip an and/but-not node that can never hold for the shape."""
    def __init__(s,ast,refine=False,blunt=None):
        s.ast,s.refine,s.blunt=ast,refine,blunt
        s.ts={(t,r):{x.type for n in walk(e) if isinstance(n,sx.Direct) for x in n.restrictions} for (t,r),e in ast.items()}
        ref=collections.defaultdict(set)
        for (t,r),e in ast.items():
            for n in walk(e):
                for k in s.refs(n,t): ref[k].add((t,r))
        s.tainted=set(); st=[k for k,e in ast.items() if any(isinstance(n,(sx.Intersection,sx.Exclusion)) for n in walk(e))]
        while st:
            k=st.pop()
            if k not in s.tainted: s.tainted.add(k); st+=ref[k]
    def refs(s,n,t):
        if isinstance(n,sx.Computed): return [(t,n.relation)]
        if isinstance(n,sx.TTU): return [(pt,n.target_rel) for pt in s.ts[t,n.tupleset_rel]]
        if isinstance(n,sx.Direct): return [(x.type,x.predicate) for x in n.restrictions if x.predicate!='...']
        return []
    def up(s,t,p):
        got={p}
        while True:
            new={r for (tt,r),e in s.ast.items() if tt==t and r not in got and any(isinstance(n,sx.Computed) and n.relation in got for n in walk(e))}
            if not new: return got-{p}
            got|=new
    def can(s,e,t,shape,poss):
        if isinstance(e,sx.Union): return any(s.can(c,t,shape,poss) for c in e.children)
        if isinstance(e,sx.Intersection): return all(s.can(c,t,shape,poss) for c in e.children)
        if isinstance(e,sx.Exclusion): return s.can(e.base,t,shape,poss)
        return any(k in poss for k in s.refs(e,t))
    def moved(s,t,p):
        shape=(t,p); poss={shape}
        while True:
            new={k for k,e in s.ast.items() if k not in poss and s.can(e,k[0],shape,poss)}
            if not new: break
            poss|=new
        out=collections.defaultdict(set); out[shape].add('own')
        def mv(e,at):
            if isinstance(e,sx.Computed): return set(out.get((at,e.relation),()))
            if isinstance(e,(sx.TTU,sx.Direct)):
                for k in s.refs(e,at):
                    o=out.get(k,())
                    if o and (k!=shape or ('far' in o and s.blunt!='shape')): return {'far'}
                return set()
            cs=e.children if not isinstance(e,sx.Exclusion) else (e.base,e.subtract)
            if s.refine and not s.can(e,at,shape,poss): return set()
            return set().union(*[mv(c,at) for c in cs])
        ch=True
        while ch:
            ch=False
            for k,e in s.ast.items():
                m=mv(e,k[0])
                if not m<=out.get(k,set()): out[k]|=m; ch=True
        return dict(out)
    def far(s,t,p): return {k for k,v in s.moved(t,p).items() if 'far' in v}
    def cross(s): return {k:f for k in s.ast if (f:=s.far(*k)&s.tainted)}
def slots(ast,ow=()):
    out=set()
    for (t,r),e in ast.items():
        for n in walk(e):
            if isinstance(n,sx.Direct):
                for x in n.restrictions:
                    out.add((x.type,x.predicate,bool(x.wildcard),r,t,False))
                    if (t,r) in ow: out.add((x.type,x.predicate,bool(x.wildcard),r,t,True))
    return sorted(out)
def ok(text):
    try: a=parse_schema_ast(text); O.parse_schema_ast(text); return a
    except ValueError: return None
def gen_schema(r,deep=2,star=0.3):
    """2-3 entity types, links to any type (own too), 2-5 relations each, nested operators."""
    ts=['a','b','c'][:r.randint(1,3)]; rel={t:[f'r{i}' for i in range(r.randint(2,4))] for t in ts}
    link={t:['p']+(['q'] if r.random()<.3 else []) for t in ts}
    lk={(t,l):r.sample(ts,r.randint(1,min(2,len(ts)))) for t in ts for l in link[t]}
    L=['model','  schema 1.1','type user']
    def direct(t):
        rs=['user'] if r.random()<.35 else []
        for _ in range(r.randint(0 if rs else 1,3)):
            T=r.choice(ts); rs.append(T+(':*' if r.random()<star else '')+'#'+r.choice(rel[T]))
        if r.random()<.08: rs.append('user:*')
        return '['+', '.join(dict.fromkeys(rs))+']'
    def ex(t,d,me):
        x=r.random()
        if d==0 or x<.3:
            y=r.random()
            if y<.4: return direct(t)
            if y<.7: return r.choice(rel[t])
            l=r.choice(link[t]); return r.choice(rel[r.choice(lk[t,l])])+' from '+l
        op=r.choice(['or','or','and','but not'])
        return '('+ex(t,d-1,me)+' '+op+' '+ex(t,d-1,me)+')'
    for t in ts:
        L+=[f'type {t}','  relations']
        for l in link[t]: L.append(f'    define {l}: ['+', '.join(T+(':*' if r.random()<star/3 else '') for T in lk[t,l])+']')
        for x in rel[t]:
            e=ex(t,r.randint(0,deep),x)
            L.append(f'    define {x}: '+(e[1:-1] if e[0]=='(' else e))
    return '\n'.join(L)+'\n'
def rand_tuple(r,sl,names):
    st,p,star,rel,ot,ostar=r.choice(sl)
    return (p,st,'*' if star else r.choice(names),rel,ot,'*' if ostar else r.choice(names))
