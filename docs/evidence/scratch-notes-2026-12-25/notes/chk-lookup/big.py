"""more than 900 objects asked about in one _usersets_reaching: 1,100 stored folder parents of one page. big.py [dsn]"""
import sys, os; sys.path.insert(0, os.path.dirname(__file__))
from gen import *
from sqlalchemy import insert
from zanzibar.store import Store
TEXT='''type user
type group
  relations
    define member: [user]
type folder
  relations
    define ban: [user, group#member]
type area
  relations
    define ok: [user]
    define no: [user]
    define ban: [user, group#member] and ok
type doc
  relations
    define parent: [folder, area]
    define rd: [user, group#member]
    define view: rd but not ban from parent
    define seen: ban from parent
'''
n = int(os.environ.get('NPAR', 1100))
e = engine_of(sys.argv[1] if len(sys.argv) > 1 else None)
w = W(e, TEXT, frozenset(), 'big')
ops = [('add', ('...', 'folder', f'f{i:04}', 'parent', 'doc', 'p')) for i in range(n)]
for i in range(0, n, 200): assert w.run(ops[i:i+200]) is None
late = [('add', ('member', 'group', f'g{k}', 'rd', 'doc', 'p')) for k in range(4)]
late += [('add', ('member', 'group', f'g{k}', 'ban', 'folder', f'f{i:04}')) for k, i in enumerate((0, n // 2, n - 1))]
assert w.run(late) is None
cnt = []; event.listen(e, 'before_cursor_execute', lambda c, cur, sql, *a: cnt.append(sql))
o = Oracle(TEXT, [OracleTuple(*t) for t in sorted(w.stored)])
for rel in ('view', 'seen'):
    cnt.clear(); mem, mark, exc = ask(w, ('r', rel, 'doc', 'p')); k = len(cnt)
    got = {f'g{i}' for i in range(4) if ('group', f'g{i}', 'member') in mem}; want = {f'g{i}' for i in range(4) if o.check('member', 'group', f'g{i}', rel, 'doc', 'p')}
    print(rel, 'got', sorted(got), 'oracle', sorted(want), 'OK' if got == want else 'WRONG ' + ('ALLOW ' * bool(got - want) + 'DENY' * bool(want - got)), 'statements', k, flush=True)
