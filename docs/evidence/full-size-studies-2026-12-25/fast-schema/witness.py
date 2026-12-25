"""One person moves in an ordinary relation read by reference, on the same object and through `from`; answers against the oracle."""
import os, sys, warnings; warnings.simplefilter('ignore'); sys.path.insert(0, '/tmp/claude-0/s/625499367457/scratchpad/notes/fast-schema/plug'); import fuseplugin
from tests.cascade_world import World, bare, _memory_engine
S = """model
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
"""
w = World(_memory_engine(None), S); grid = [('...', 'user', u, 'can_view', 'doc', 'd') for u in 'ab']; out = []
print('copies', len(w.rs.compiled.leaf_families))
for name, op in (('setup', [('add', bare('o', 'org', 'doc:d', 'org')), ('add', bare('a', 'reader', 'doc:d'))]), ('member joins', [('add', bare('a', 'member', 'org:o'))]), ('hidden', [('add', bare('a', 'hidden', 'doc:d'))]), ('unhidden', [('remove', bare('a', 'hidden', 'doc:d'))]),
                 ('banned', [('add', bare('a', 'banned', 'org:o'))]), ('unbanned', [('remove', bare('a', 'banned', 'org:o'))]), ('member leaves', [('remove', bare('a', 'member', 'org:o'))])):
    w.run(*op); al, de = w.diffs(grid); out.append(f'{name}: {len(al)} stale ALLOW {len(de)} wrong deny')
print('SAB', os.environ.get('SAB'), out)
