"""dump.py a.sqlite b.sqlite: every stored row of the two graph indexes is equal (reach_in decoded)."""
import sqlite3, sys, collections
from zanzibar.graphindex import pairsets
def q(c, sql): return c.execute(sql)
def pairs(c):
    for o, ch, body in q(c, 'select object_id, chunk, body from zanzibar_reach_in_v2 order by 1,2'):
        row = pairsets.decode_in(body, pairsets.LAYOUT)
        yield (o, ch, row.members, row.direct, row.paths, row.directs)
TABLES = {
 'out': 'select subject_id, chunk, body from zanzibar_reach_out_v2 order by 1,2',
 'where': 'select * from zanzibar_reach_where_v2 order by 1,2,3,4',
 'family': 'select * from zanzibar_reach_family_v2 order by 1,2,3,4',
 'node': 'select * from zanzibar_node_v2 order by 1',
 'residue': 'select * from zanzibar_residue_v2 order by object_node_id',
 'ref_s': 'select * from zanzibar_residue_by_subject_v2 order by 1,2,3,4',
}
def compare(a, b):
    ca, cb = sqlite3.connect(a), sqlite3.connect(b)
    bad = []
    import itertools
    n = m = 0
    for x, y in itertools.zip_longest(pairs(ca), pairs(cb)):
        n += 1
        m += len(y[2]) if y else 0               # closure pairs stored
        if x != y: bad.append(('reach_in', x and x[:2], y and y[:2])); break
    for name, sql in TABLES.items():
        x, y = list(q(ca, sql)), list(q(cb, sql))
        if name == 'residue':
            x, y = [r[1:] if False else r for r in x], y
        if x != y:
            sx, sy = set(x), set(y)
            bad.append((name, len(x), len(y), sorted(sx - sy, key=repr)[:1], sorted(sy - sx, key=repr)[:1]))
    return n, m, bad
if __name__ == '__main__':
    n, m, bad = compare(sys.argv[1], sys.argv[2])
    print('reach_in rows', n, 'closure pairs', m, 'DIFF' if bad else 'EQUAL', bad[:4])
