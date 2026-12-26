import os,sys,traceback,collections
S='/tmp/claude-0/s/625499367457/scratchpad'
sys.argv=['x','now',sys.argv[1],'sqlite','1',sys.argv[2]]
src=open(S+'/notes/seam/bench_store.py').read().replace('bench.main()','')
exec(src)
from sqlalchemy import event
C=collections.Counter()
W=bench.World; oi=W.__init__
def init(self,*a):
    oi(self,*a)
    @event.listens_for(self.eng,'before_cursor_execute')
    def f(conn,cur,sql,p,ctx,many):
        st=[f'{x.name}:{x.lineno}' for x in traceback.extract_stack() if '/zanzibar/' in x.filename]
        C[' < '.join(reversed(st[-7:]))]+=1
W.__init__=init
bench.main()
for k,v in C.most_common(14): print(v,k)
