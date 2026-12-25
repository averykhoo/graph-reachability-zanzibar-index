import sys,os,warnings; warnings.simplefilter('ignore'); os.environ['SEAM_BOUND']='100'
EV='/tmp/claude-0/s/625499367457/scratchpad/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25'; sys.path[:0]=[EV,os.getcwd()]
import seam, glue; glue.install()
from tests import cascade_world as W
S='''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define e: [group#member]
    define no: [user]
    define view: e but not no
    define see: view and e
'''
w=W.World(W._memory_engine(None),S,paranoia='off')
for i in range(0,3000,100): glue.write(w.widx,w.proc,w.rs,[('add',('member','group','g','e','doc',f'd{j}')) for j in range(i,i+100)]); w.session.commit()
peak=[]; real=seam.Overlay.send
def send(self,last=False): peak.append(len(self.dirty)); return real(self,last)
seam.Overlay.send=send
glue.write(w.widx,w.proc,w.rs,[('add',W.bare('a','member','group:g'))]); w.session.commit()
print('bound',seam.BOUND,'pending pairs at each send',peak)
