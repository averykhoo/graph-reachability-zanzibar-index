import sys,os; sys.path[:0]=[os.getcwd()]
from tests.test_tk349_overlay import *
w=World(cw._memory_engine(None),DOC,store_id='x'); w.run(*add(*G_D))
import traceback
real=Overlay.send
def s(self):
    if self.waiting: traceback.print_stack(limit=7)
    real(self)
Overlay.send=s
with w.widx.idx._write_call() as m:
    edges(w,JOIN,cascade=False); print(m.changed,m.foreign,m.sends)
