"""eq.py FIRST N OUT: random schemas and histories on the tree in cwd; one line per write with
the rows, the ordered outbox, the answers. Run in the old and the new tree, then compare."""
import os, random, sys, warnings, json, hashlib
warnings.simplefilter('ignore'); sys.path[:0] = [os.getcwd(), os.getcwd()+'/src']
from pathlib import Path
from tests import cascade_world as W, oracle as O
from tests.test_matrix import AdmissionRejected
from sqlmodel import SQLModel, create_engine
from zanzibar.graphindex import core
from zanzibar.graphindex.outbox import outbox_rows
src = Path('/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk332-check-2026-12-23/fuzz.py').read_text(); ns = {'O': O}
exec(src[src.index('def gen_schema'):src.index('def mkdb')], ns); gen_schema, leaves = ns['gen_schema'], ns['leaves']
PAR=os.environ.get('PARANOIA','residue'); STEPS=int(os.environ.get('STEPS',12)); CAP=int(os.environ.get('CAP',0)); DSN=os.environ.get('DSN')
if os.environ.get('PATHS'): core.MAX_PATH_COUNT=int(os.environ['PATHS'])
if os.environ.get('BOUND'):
    try:
        from zanzibar.graphindex import overlay; overlay.PAIRS_IN_MEMORY=int(os.environ['BOUND'])
    except ImportError: pass
def pool(ast):
    out=[]
    for t, rel, *x in leaves(ast):
        st=x[0]; wild=any(v is True for v in x); pred=next((v for v in x[1:] if isinstance(v,str)),None)
        for o in (f'{t}{i}' for i in range(3)):
            for s in (['*'] if wild else [f'{st}{i}' for i in range(4 if st=='user' else 3)]): out.append((pred or '...',st,s,rel,t,o))
    return sorted(set(out))
def h(x): return hashlib.md5(repr(x).encode()).hexdigest()[:10]
def canon(rows):
    n,e,r=rows
    return sorted(map(repr,n.items() if hasattr(n,'items') else n)), sorted(map(repr,e.items())), sorted((repr(k),repr(v[0]),sorted(map(repr,v[1])),sorted(map(repr,v[2]))) for k,v in r.items())
def case(seed,out,eng):
    r=random.Random(seed); schema=gen_schema(r)
    try: a=W.World(eng,schema,store_id=f'n{seed}',paranoia=PAR)
    except (ValueError,NotImplementedError): return
    if CAP: a.widx.idx.max_closure_fanout=CAP
    ast=O.Oracle(schema,[]).ast; ps=pool(ast)
    if not ps: a.close(); return
    if len(ps)>60: ps=r.sample(ps,60)
    types=sorted({t for t,_ in ast}); subs=[('...','user',f'user{i}') for i in range(5)]+[('...','user','*')]+[(rel,t,f'{t}{i}') for t,rel in ast for i in (0,1)]
    grid=[(*s,rel,t,f'{t}{i}') for s in subs for t,rel in ast for i in range(3)]
    if len(grid)>300: grid=r.sample(grid,300)
    past=[]; at=0
    for step in range(STEPS):
        ops,now=[],set(a.stored)
        for _ in range(r.choice([1,1,2,4] if step else [8])):
            x=r.random()
            if now and x<.42: t=r.choice(sorted(now)); ops.append(('remove',t)); now.discard(t); past.append(t)
            else:
                t=r.choice(past) if past and x<.6 else r.choice(ps)
                if t not in now: ops.append(('add',t)); now.add(t)
        if not ops: continue
        how='ok'
        try: a.run(*ops)
        except AdmissionRejected as e: how=type(e).__name__
        except Exception as e:
            out.write(json.dumps([seed,step,'CRASH',type(e).__name__,str(e)[:300]])+'\n'); a.close(); return
        ob=outbox_rows(a.session,a.store_id,at); at=max([x.id for x in ob],default=at)
        ob=[(x.action,x.subject_predicate,x.subject_type,x.subject_name,x.object_predicate,x.object_type,x.object_name) for x in ob]
        bad=a.diffs(grid) if step%3==0 else ([],[])
        c=canon(a.rows())
        out.write(json.dumps([seed,step,how,h(c[0]),h(c[1]),h(c[2]),h(sorted(ob)),h(ob),len(bad[0]),len(bad[1])]+([c,ob] if os.environ.get('FULL') else []))+'\n')
        a.session.commit()
    a.close()
first,n=int(sys.argv[1]),int(sys.argv[2])
eng=None
with open(sys.argv[3],'w') as out:
    for i in range(first,first+n):
        if eng is None or not DSN and i%25==0:
            if DSN: eng=create_engine(DSN); SQLModel.metadata.drop_all(eng); SQLModel.metadata.create_all(eng)
            else: eng=W._memory_engine(None)
        case(i,out,eng); out.flush()
