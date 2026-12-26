import tempfile,sys,os
from sqlmodel import SQLModel, create_engine
from tests import cascade_world as cw
from tests.cascade_world import World,bare
from tests.test_tk349_overlay import *
from tests.test_tk349_overlay import _edges
from zanzibar.graphindex.overlay import Overlay
seen=[]; real=Overlay.__init__
def init(self,*a): real(self,*a); seen.append(self)
Overlay.__init__=init
d=tempfile.mkdtemp(dir=os.environ['TMPD']); e=create_engine(os.environ.get('DSN') or f'sqlite:///{d}/x.db'); SQLModel.metadata.drop_all(e); SQLModel.metadata.create_all(e)
B=int(sys.argv[1]); N=int(sys.argv[2])
def rep(name,w,fn):
    overlay.PAIRS_IN_MEMORY=B; n=[]; read=[0]
    ra=Overlay._add
    def cnt(self,rows): rows=list(rows); read[0]+=len(rows); ra(self,rows)
    Overlay._add=cnt; hook=lambda *a:n.append(1); event.listen(w.engine,'before_cursor_execute',hook); seen.clear()
    r='ok'
    try: fn()
    except Exception as x: r=type(x).__name__; w.session.rollback()
    event.remove(w.engine,'before_cursor_execute',hook); Overlay._add=ra; overlay.PAIRS_IN_MEMORY=50000
    print(f"{name:45s} {r:22s} stmts {len(n):5d} read {read[0]:6d} waiting {max(m.most_waiting for m in seen):6d} held {max(m.most_held for m in seen):6d}",flush=True)
R=HEAD+'type doc\n  relations\n    define r: [group#member]\n'
w=World(e,R,store_id='a',paranoia='off'); w.run(*add(*(bare(f'u{i}','member','group:g') for i in range(N))))
w.widx.idx.max_closure_fanout=N//2
rep('refused alone',w,lambda:w.run(('add',grant('g','r','doc:d'))))
rep('refused after a small one',w,lambda:w.run(*add(bare('z','member','group:h'),grant('g','r','doc:d'))))
w.widx.idx.max_closure_fanout=10**6
rep('large after a small one',w,lambda:w.run(*add(bare('z','member','group:h'),grant('g','r','doc:d'))))
w=World(e,R,store_id='b',paranoia='off'); w.run(*add(bare('u','member','group:g'),*(grant('g','r',f'doc:d{i}') for i in range(N))))
rep('last person leaves group that leads to many',w,lambda:w.run(*remove(bare('u','member','group:g'))))
w=World(e,UPWARDS,store_id='c',paranoia='off'); w.run(*add(*(('...','page',f'p{(i-1)//3}' if i else 'top','up','page',f'p{i}') for i in range(N))))
rep('pages below one',w,lambda:w.run(*add(A_TOP)))
rep('undo',w,lambda:w.run(*remove(A_TOP)))
