import sys,os,time,warnings; warnings.simplefilter('ignore')
EV='/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[EV,os.getcwd()]
import seam, glue; glue.install()
from tests import cascade_world as W; from sqlalchemy import event
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define r: [group#member]
'''
for n in map(int,sys.argv[1:]):
    eng=W._memory_engine(None); w=W.World(eng,S,paranoia='off'); st=[0]
    event.listen(eng,'before_cursor_execute',lambda *a: st.__setitem__(0,st[0]+1))
    glue.write(w.widx,w.proc,w.rs,[('add',W.bare(f'u{i}','member','group:g')) for i in range(n)]+[('add',('member','group','h','r','doc',f'd{i}')) for i in range(n)]); w.session.commit()
    w.widx.idx.max_closure_fanout=1000; op=[('add',('member','group','g','member','group','h'))]
    for kind in ('shipped','prototype'):
        w.widx.idx._plain = kind=='shipped'; w.session.expunge_all(); st[0]=0; t=time.process_time()
        try: (w.run(*op) if kind=='shipped' else glue.write(w.widx,w.proc,w.rs,op)); r='ACCEPTED'
        except Exception as e: r=type(e).__name__; w.session.rollback()
        print(kind,f'{n} x {n}',r,'statements',st[0],'CPU ms',round((time.process_time()-t)*1e3,1),flush=True)
    w.close()
