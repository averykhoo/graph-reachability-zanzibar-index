import sys; sys.argv=['x','none']
import os; D=os.environ['PYTHONPATH'].split(':')[-1]
src=open(D+'/limits.py').read().split("for c in sys.argv[1:]")[0]; __file__=D+'/limits.py'; exec(src)
S = HEAD + 'type doc\n  relations\n    define e: [group#member]\n    define no: [user]\n    define view: e but not no\n    define see: view and e\n'
w=world(S); fill(w,[G('g','e','doc',f'd{i}') for i in range(12000)]); w.session.expunge_all(); seam.BOUND=2000
best=[0,None]; real=seam.Overlay.send
def send(self,last=False):
    c=tracemalloc.get_traced_memory()[0]
    if c>best[0]+2e6: best[:]=[c,tracemalloc.take_snapshot(),len(self.flips),last]
    return real(self,last)
seam.Overlay.send=send; tracemalloc.start(3); do(w,[('add',b('a','member','group:g'))]); print(best[0]/1e6,best[2:])
for s in best[1].statistics('traceback')[:9]: print(round(s.size/1e6,2),s.count,[f'{os.path.basename(f.filename)}:{f.lineno}' for f in s.traceback][::-1])
