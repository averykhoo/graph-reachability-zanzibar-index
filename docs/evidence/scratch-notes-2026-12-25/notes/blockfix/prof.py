import sys; sys.argv=['x']; exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/blockfix/grow.py').read())
from collections import Counter; import traceback
n=100; w=world(S); docs=[('...','user','*','a','doc',f'd{i}') for i in range(n)]
fill(w,docs+[('...','folder','f','up','doc',f'd{i}') for i in range(n)]); ops=[('add',b(f'u{i}','no',f'doc:d{i}')) for i in range(n)]
do(w,ops); do(w,back(ops)); K=Counter()
def h(*a):
    fr=[f'{x.name}:{x.lineno}' for x in traceback.extract_stack() if x.filename.endswith(('seam.py','glue.py','sets.py'))]; K[' < '.join(fr[::-1][:7])]+=1
event.listen(w.engine,'before_cursor_execute',h); print(do(w,ops)); 
for k,c in K.most_common(9): print(c,k)
K.clear(); print(do(w,back(ops)))
for k,c in K.most_common(9): print(c,k)
