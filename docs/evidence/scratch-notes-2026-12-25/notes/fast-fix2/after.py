"""a write whose first edge fills the buffer and whose second is refused / wide: is anything of the second one's sides read before it is counted?"""
import sys,os,time,warnings; warnings.simplefilter('ignore')
import seam, glue; glue.install()
from tests import cascade_world as W; b=W.bare
S='model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]\ntype doc\n  relations\n    define r: [group#member]\n'
n=int(sys.argv[1]); w=W.World(W._memory_engine(None),S,paranoia='off')
G=lambda g,r,t,n:('member','group',g,r,t,n)
f=[b(f'u{i}','member','group:g') for i in range(n)]+[G('h','r','doc',f'd{i}') for i in range(n)]+[b(f'k{i}','member','group:k') for i in range(60)]
for i in range(0,len(f),500): glue.write(w.widx,w.proc,w.rs,[('add',x) for x in f[i:i+500]]); w.session.commit()
rows=[0]; rp=seam.Overlay.put
def put(self,r): r=list(r); rows[0]+=len(r); return rp(self,r)
seam.Overlay.put=put; w.widx.idx.max_closure_fanout=1000; seam.BOUND=int(sys.argv[2])
for name,ops in (('refused edge alone',[('add',G('g','member','group','h'))]),('refused edge after one of 61 pairs',[('add',G('k','r','doc','z')),('add',G('g','member','group','h'))])):
    w.session.expunge_all(); rows[0]=0; seam.STAT.clear(); t=time.process_time()
    try: glue.write(w.widx,w.proc,w.rs,ops); r='accepted'
    except Exception as e: r=type(e).__name__; w.session.rollback()
    print(n,'bound',seam.BOUND,name,r,'closure rows read',rows[0],'statements',seam.STAT['ex'],'CPU ms',round((time.process_time()-t)*1e3,1),flush=True)
