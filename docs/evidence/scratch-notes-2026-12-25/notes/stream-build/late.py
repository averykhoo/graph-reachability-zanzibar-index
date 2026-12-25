import tests.test_tk28_streaming_build as T, collections
from zanzibar.graphindex import closure_stream as C
c=collections.Counter(); r0=C.ClosureBuilder._build_all
def b(self):
    try: r0(self); c['ok']+=1; c['rounds']+=self.rounds>0
    except C._Late: c['late']+=1; raise
C.ClosureBuilder._build_all=b
import sys; sys.argv=['x','mixed parents','0','200']; exec(open('/tmp/claude-0/s/625499367457/scratchpad/notes/stream-build/camp.py').read()); print(c)
