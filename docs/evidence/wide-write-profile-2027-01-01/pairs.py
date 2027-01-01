"""pairs.py <before.sqlite> <after.sqlite>: pairs gained per relation, rows changed, and the time to unpack and pack
each changed row ONCE (the least any design with these tables has to do)."""
import collections, sqlite3, sys, time
from zanzibar.graphindex import pairsets as p
def rows(f, q): return sqlite3.connect(f'file:{f}?mode=ro', uri=True).execute(q)
a, b = sys.argv[1:3]
name = {i: (t, r) for i, t, r in rows(b, 'select id, type, predicate from zanzibar_node_v2')}
q = 'select object_id, chunk, body from zanzibar_reach_in_v2'
old = {(o, c): x for o, c, x in rows(a, q)}
ch = [(k, old.get((k0, c)), x) for k0, c, x in rows(b, q) for k in [(k0, c)] if old.get((k0, c)) != x]
gain, objs = collections.Counter(), collections.Counter()
for (o, c), x, y in ch:
    d = len(p.members_in(y)) - (len(p.members_in(x)) if x else 0)
    if d: gain[name[o]] += d; objs[name[o]] += 1
print('pairs gained', sum(gain.values()), 'inbound rows changed', len(ch))
for k, v in gain.most_common(24): print(f'  {v:>9,} {objs[k]:>7,} objects  {k[0]}#{k[1]}')
t = time.perf_counter()
for _, x, y in ch:
    if x: p.decode_in(x)
    p.encode_in(p.decode_in(y))
print(f'subject side: unpack old + unpack new + pack new, once per row: {time.perf_counter()-t:.2f} s')
q = 'select subject_id, chunk, body from zanzibar_reach_out_v2'
old = {(o, c): x for o, c, x in rows(a, q)}
ch = [(old.get((o, c)), x) for o, c, x in rows(b, q) if old.get((o, c)) != x]
t = time.perf_counter()
for x, y in ch:
    if x: p.decode_bits(x)
    p.encode_bits(p.decode_bits(y))
print(f'object side: {len(ch)} rows, the same: {time.perf_counter()-t:.2f} s')
