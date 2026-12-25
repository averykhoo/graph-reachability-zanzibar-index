import sys
from zanzibar.graphindex import processor as P
from tests.cascade_world import World, _memory_engine, bare
S='''model
  schema 1.1
type user
type folder
  relations
    define blocked: [user]
    define viewer: [user:*] but not blocked
type doc
  relations
    define parent: [folder]
    define base: [user]
    define viewer: viewer from parent but not base
    define only: base but not viewer from parent
'''
if len(sys.argv)>1:
    def m(self, ops, s):
        i, sh = self._ids.get(s), (s[1], s[0])
        if i is not None and (i in ops.plain or i in (ops.edges if s[0]=='...' else ops.upos)): return True
        return sh in ops.plain_stars or (any(sh in st for st,_ in ops.starred) and not any(i in n for _,n in ops.starred))
    P._SetContext._member = m
w=World(_memory_engine(None),S)
A=lambda *t:[('add',x) for x in t]
w.run(*A(*[('...','folder',f,'parent','doc','d') for f in 'fg'], *[bare('*','viewer','folder:'+f) for f in 'fg'], bare('a','base','doc:d'), bare('a','blocked','folder:f'), bare('b','blocked','folder:f')))
print(w.diffs([('...','user',u,r,'doc','d') for u in 'abc*' for r in('viewer','only')]))
