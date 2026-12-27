"""Every statement a rows store sends over one fixed history of writes, to a file (TK-370).

    PYTHONHASHSEED=0 PYTHONPATH=<tree>/src python rows_statements.py OUT.sql

Run it on two trees and diff the files: a change to the set form must leave this one empty.
"""
import hashlib, random, sys, warnings
warnings.simplefilter('ignore')
from sqlalchemy import event, create_engine
from sqlmodel import Session, SQLModel
from zanzibar.store import Store
DSL = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define viewer: [user, group#member]
type doc
  relations
    define parent: [folder]
    define banned: [user, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define can_view: viewer but not banned
'''
U = [('...', 'user', f'u{i}') for i in range(4)] + [('...', 'user', '*')]
G = [('member', 'group', g) for g in 'abc']
P = [(*s, 'member', 'group', g) for s in U[:4] + G for g in 'abc' if s != ('member', 'group', g)]
P += [(*s, 'viewer', 'folder', f) for s in U[:4] + G for f in 'fg']
P += [('...', 'folder', f, 'parent', 'doc', d) for f in 'fg' for d in '12']
P += [(*s, r, 'doc', d) for s in U + G for r in ('viewer', 'banned') for d in '12' if not (s[2] == '*' and r == 'banned')]
out = []
for sync, paranoia in ((True, 'residue'), (False, 'off'), (True, 'full')):
    e = create_engine('sqlite://')
    SQLModel.metadata.create_all(e)
    with Session(e) as s:
        store = Store(s, 's', schema=DSL, paranoia=paranoia, sync=sync)
        event.listen(e, 'before_cursor_execute', lambda c, cur, st, p, ctx, m: out.append(' '.join(st.split())))
        r, held = random.Random(3), set()
        for n in range(250):
            t = r.choice(P)
            a = (f'{t[1]}:{t[2]}' + ('' if t[0] == '...' else '#' + t[0]), t[3], f'{t[4]}:{t[5]}')
            try:
                getattr(store, 'remove_tuple' if t in held else 'add_tuple')(*a)
                held ^= {t}
            except Exception as x:
                out.append('refused ' + type(x).__name__)
            if not sync and n % 5 == 0:
                store.catch_up()
print(len(out), hashlib.sha1('\n'.join(out).encode()).hexdigest(), sum(x.startswith('refused') for x in out))
open(sys.argv[1], 'w').write('\n'.join(out))
