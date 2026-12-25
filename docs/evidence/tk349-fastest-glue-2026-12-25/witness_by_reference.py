"""witness_by_reference.py, on the copy patched with by_reference.py: one person moves in an ordinary relation read by reference, on the same object and
through ``from``.  With the dependents as compiled, and with one kind of dependent dropped (the two sabotages of plan step 5); and an upgraded store against a fresh one."""
import os, sys, warnings; os.environ['ZFS'] = 'ref'
from pathlib import Path
warnings.simplefilter('ignore'); HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), os.getcwd()]
import seam, glue; glue.install()
from tests.cascade_world import World, bare, _memory_engine
S = '''model
  schema 1.1
type user
type org
  relations
    define member: [user]
    define banned: [user]
type doc
  relations
    define org: [org]
    define reader: [user]
    define hidden: [user]
    define can_view: (reader and member from org) but not (banned from org or hidden)
'''
STEPS = [('add', bare('a', 'member', 'org:o')), ('add', bare('a', 'hidden', 'doc:d')), ('remove', bare('a', 'hidden', 'doc:d')), ('add', bare('a', 'banned', 'org:o')), ('remove', bare('a', 'banned', 'org:o')), ('remove', bare('a', 'member', 'org:o'))]
for drop in (None, 'ttu', 'computed'):
    w = World(_memory_engine(None), S, paranoia='off'); n = [0, 0]; assert not w.rs.compiled.leaf_families
    if drop:
        for k, es in w.rs.compiled.target_feeders.items(): es[:] = [e for e in es if e.via != drop]
    try:
        for ops in [[('add', bare('o', 'org', 'doc:d', 'org')), ('add', bare('a', 'reader', 'doc:d'))], *([o] for o in STEPS)]:
            glue.write(w.widx, w.proc, w.rs, ops); w.session.commit()
            for o, t in ops: (w.stored.add if o == 'add' else w.stored.discard)(t)
            a, d = w.diffs([('...', 'user', u, 'can_view', 'doc', 'd') for u in 'ab']); n[0] += len(a); n[1] += len(d)
    except seam.UndeclaredRead as e: print('dropped' if drop else 'as compiled', drop or '', 'RED  refused:', e); continue        # SEAM_SAB=notables: without the check of the tables
    print('dropped' if drop else 'as compiled', drop or '', 'GREEN' if n == [0, 0] else 'RED', f'{n[0]} stale ALLOW, {n[1]} wrong deny over {len(STEPS) + 1} writes')
