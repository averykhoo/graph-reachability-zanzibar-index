"""The world generator of the independent check (2026-12-25), as run: a second one, written without the tests' own."""
import random,warnings,json,sys,time,collections,logging
warnings.simplefilter('ignore'); logging.disable(50)
from sqlmodel import Session,SQLModel,create_engine
from sqlalchemy import text
import zanzibar.store.models,zanzibar.graphindex.models,zanzibar.setengine.models,zanzibar.bitmapengine.models
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import *
from zanzibar.store import save_schema,build_index,rebuild_index,TupleSource,Store
T=['group','folder','page']
def gen_schema(r):
    rels={t:[] for t in T}
    names={t:r.sample(['a','b','c','d','e','f'],r.choice((3,4,5))) for t in T}
    ups={t:(['up'] if r.random()<.8 else [])+(['up2'] if r.random()<.25 else []) for t in T}
    direct={}
    lines=['type user']
    boolp=r.choice((.1,.4,.7,.9)); starp=r.choice((0,.15,.35,.8,.8))
    for t in T:
        lines+=[f'type {t}','  relations']
        for u in ups[t]:
            ts=r.sample(T,r.choice((1,1,2,3))); 
            dd=ts+[x+':*' for x in ts if r.random()<starp]
            direct[t,u]=dd; lines.append(f'    define {u}: [{", ".join(dd)}]')
        for i,n in enumerate(names[t]):
            ds=[]
            def D():
                d=['user'] if r.random()<.85 else []
                if r.random()<starp: d.append('user:*')
                for _ in range(r.choice((0,0,1,1,2))):
                    t2=r.choice(T); n2=n if r.random()<.4 and t2==t else r.choice(names[t2])
                    d.append(t2+(':*' if r.random()<starp*.7 else '')+'#'+n2)
                if r.random()<.1: d.append(r.choice(T))
                d=list(dict.fromkeys(d)) or ['user']; ds.append(d); return '['+', '.join(d)+']'
            used=[False]
            def atom(dep):
                x=r.random()
                if x<.35 and not used[0]: used[0]=True; return D()
                if x<.6 and i>0: return r.choice(names[t][:i])
                if ups[t]:
                    u=r.choice(ups[t]); tgt=[d.split(':')[0] for d in direct[t,u]]
                    c=[m for z in tgt for m in names[z]]
                    return f'{n if r.random()<.4 else r.choice(c)} from {u}'
                if not used[0]: used[0]=True; return D()
                return r.choice(names[t][:i]) if i else 'ZZ'
            def ex(dep):
                if dep==0 or r.random()<.3: return atom(dep)
                if r.random()<boolp:
                    return '('+ex(dep-1)+(' and ' if r.random()<.45 else ' but not ')+ex(dep-1)+')'
                return '('+ex(dep-1)+' or '+ex(dep-1)+')'
            e=D() if i==0 and r.random()<.7 else ex(r.choice((0,1,1,2,2,3)))
            if e[0]=='(' : e=e[1:-1]
            if ds: direct[t,n]=ds[0]
            lines.append(f'    define {n}: {e}')
    return '\n'.join(lines)+'\n',direct
def world(seed):
    r=random.Random(f'chk{seed}')
    for _ in range(400):
        txt,direct=gen_schema(r)
        owc=frozenset(k for k in direct if r.random()<.12) if r.random()<.4 else frozenset()
        try: rs=parse_openfga_schema(txt,object_wildcard_shapes=owc)
        except ValueError: continue
        nn=r.choice((2,3,4,6)); N=lambda t,k=None:[f'{t[0]}{i}' for i in range(4 if t=='user' else nn)]
        pool=[]
        for (t,n),ds in direct.items():
            for d in ds:
                base,_,p=d.partition('#'); star=base.endswith(':*'); base=base.replace(':*','')
                for o in N(t)+(['*'] if (t,n) in owc else []):
                    for s in (['*'] if star else N(base)): pool.append((p or '...',base,s,n,t,o))
        k=r.choice((8,20,40,80)); ups=[x for x in pool if x[3] in('up','up2')]; oth=[x for x in pool if x[3] not in('up','up2')]
        facts=r.sample(ups,min(len(ups),r.choice((3,8,20))))+r.sample(oth,min(len(oth),k)); r.shuffle(facts)
        return txt,owc,facts,pool,rs
    return None
def rows(s,i):
    q=lambda x:s.execute(text(x),dict(i=i)).all()
    nm={a:(b,c,d,e) for a,b,c,d,e in q("select id,predicate,type,name,wildcard from zanzibar_node where store_id=:i")}
    out={}
    out['nodes']={nm[a]:(bool(b),c) for a,b,c in q("select id,implicit,reference_count from zanzibar_node where store_id=:i")}
    e=q("select subject_id,object_id,direct_edge_count,indirect_edge_count,derived from zanzibar_edge where store_id=:i")
    out['edges']={(nm[a],nm[b]):(c,d,bool(x)) for a,b,c,d,x in e}; assert len(out['edges'])==len(e)
    z=q("select object_node_id,relation,stars,neg,upos,version from zanzibar_residue where store_id=:i")
    out['res']={nm[a]:(b,tuple(sorted(map(tuple,json.loads(c)))),tuple(sorted(nm[k] for k in json.loads(d))),tuple(sorted(nm[k] for k in json.loads(u))),v) for a,b,c,d,u,v in z}
    out['refs']=dict(collections.Counter((nm[a],nm[b]) for a,b in q("select subject_node_id,object_node_id from zanzibar_residue_ref where store_id=:i")))
    out['ent']={x:1 for x in q("select type,name from zanzibar_index_entity where store_id=:i")}
    return out
def diff(a,b): return [(k,x,a[k].get(x),b[k].get(x)) for k in a for x in {*a[k],*b[k]} if a[k].get(x)!=b[k].get(x)]
def seed(s,st,txt,owc,facts):
    save_schema(s,st,txt,owc); src=TupleSource(s,st); got=[]
    for f in facts:
        try: src.add(*f); got.append(f)
        except ValueError: pass
    s.commit(); return got
