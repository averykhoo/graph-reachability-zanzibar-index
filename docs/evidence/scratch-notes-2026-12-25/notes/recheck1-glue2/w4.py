import sys,warnings; warnings.filterwarnings('ignore')
from zanzibar.graphindex import processor as P
from tests.cascade_world import World, _memory_engine, bare
S='''model
  schema 1.1
type user
type bot
type folder
  relations
    define blocked: [user, bot]
    define viewer: [user:*, bot:*] but not blocked
type doc
  relations
    define parent: [folder]
    define hidden: [user]
    define viewer: viewer from parent but not hidden
'''
if len(sys.argv)>1:
    def m(self, ops, s):
        i, sh = self._ids.get(s), (s[1], s[0])
        if i is not None and (i in ops.plain or i in (ops.edges if s[0]=='...' else ops.upos)): return True
        return sh in ops.plain_stars or (any(sh in st for st,_ in ops.starred) and any(i not in n for _,n in ops.starred))
    P._SetContext._member = m
w=World(_memory_engine(None),S)
w.run(*[('add',x) for x in [('...','folder','f','parent','doc','d'),('...','folder','g','parent','doc','d'),bare('*','viewer','folder:f'),('...','bot','*','viewer','folder','g'),bare('a','blocked','folder:f')]])
print(w.diffs([('...',t,u,'viewer','doc','d') for t in('user','bot') for u in 'ab*']))
