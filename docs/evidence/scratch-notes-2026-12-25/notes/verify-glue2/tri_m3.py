import sys, collections, tri
from zanzibar.graphindex import processor as P
from h1 import _memory_engine
def m(self, ops, s):
    i, sh = self._ids.get(s), (s[1], s[0])
    if i is not None and (i in ops.plain or i in (ops.edges if s[0]=='...' else ops.upos)): return True
    return sh in ops.plain_stars or (any(sh in st for st,_ in ops.starred) and not any(i in n for _,n in ops.starred))
P._SetContext._member = m
st=collections.Counter(); print('BAD', tri.go(int(sys.argv[1]), int(sys.argv[2]), _memory_engine(None), st), st['schemas'])
