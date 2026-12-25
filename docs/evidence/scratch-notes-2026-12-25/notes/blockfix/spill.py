"""public path: add_tuple/remove_tuple, then run_cascade(watermark) -- as World.run / advance_index do. BOUND N"""
import os,sys,warnings; warnings.simplefilter('ignore')
T=os.environ.get('PROTO', os.getcwd()+'/docs/evidence/tk349-fastest-glue-2026-12-25'); sys.path[:0]=[T,os.getcwd()]
import seam, glue; glue.install()
from sqlmodel import create_engine, SQLModel
from sqlalchemy import text
from tests import cascade_world as W
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\n    define x: [user]\n    define see: view but not x\n'
bound,n,npl=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3]); store=len(sys.argv)>4
def world():
    d=os.environ.get('DSN'); e=create_engine(d) if d else W._memory_engine(None)
    if d: SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
    return W.World(e,S,paranoia='off')
def count(w,r): return w.session.execute(text("select count(*) from zanzibar_edge e join zanzibar_node a on a.id=e.subject_id join zanzibar_node b on b.id=e.object_id where a.type='user' and b.predicate=:r and b.type='doc'"),dict(r=r)).scalar()
for how in ('public','write'):
    w=world(); seam.BOUND=50000
    for i in range(0,n,500): w.run(*[('add',('member','group','g','e','doc',f'd{j}')) for j in range(i,min(n,i+500))])
    seam.BOUND=bound; seam.STAT.clear(); ppl=[W.bare(f'u{i}','member','group:g') for i in range(npl)]
    go=(lambda ops: w.run(*ops)) if how=='public' else (lambda ops:(glue.write(w.widx,w.proc,w.rs,ops),w.session.commit()))
    go([('add',x) for x in ppl]); print(how,'bound',bound,'after joining: view',count(w,'view'),'see',count(w,'see'),'want',n*npl,'spills',seam.STAT['spills'],flush=True)
    # now a right state by shipped-like small bound-free write, then the leave
    if count(w,'see')!=n*npl:
        w=world(); seam.BOUND=50000 if bound<50000 else 10**9
        for i in range(0,n,500): w.run(*[('add',('member','group','g','e','doc',f'd{j}')) for j in range(i,min(n,i+500))])
        w.run(*[('add',x) for x in ppl]); assert count(w,'see')==n*npl,count(w,'see'); seam.BOUND=bound
    go([('remove',x) for x in ppl]); print(how,'after leaving: view',count(w,'view'),'see',count(w,'see'),'want 0; check(u0 see d0..):',sum(w.widx.check('...','user','u0','see','doc',f'd{i}') for i in range(min(n,200))),flush=True)
