"""dump.py a.sqlite b.sqlite: every stored row of the two graph indexes is equal, outbox rows as a multiset."""
import sqlite3, sys, collections
from zanzibar.graphindex import pairsets
def q(c, sql): return c.execute(sql)
def pairs(c):
    for o, ch, body in q(c, 'select object_id, chunk, body from zanzibar_reach_in_v2 order by 1,2'):
        row = pairsets.decode_in(body, pairsets.LAYOUT)
        yield (o, ch, tuple(row.members), tuple(row.direct), tuple(tuple(p) for p in row.paths), tuple(tuple(p) for p in row.directs))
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
    n = 0
    for x, y in itertools.zip_longest(pairs(ca), pairs(cb)):
        n += 1
        if x != y: bad.append(('reach_in', x and x[:2], y and y[:2])); break
    for name, sql in TABLES.items():
        x, y = list(q(ca, sql)), list(q(cb, sql))
        if name == 'residue':
            x, y = [r[1:] if False else r for r in x], y
        if x != y: bad.append((name, len(x), len(y), [r for r in x if r not in set(y)][:2], [r for r in y if r not in set(x)][:2]))
    cols = 'action,subject_node_id,object_node_id,subject_predicate,subject_type,subject_name,object_predicate,object_type,object_name'
    sql = f'select {cols} from zanzibar_delta_outbox_v2 order by 1,3,2'
    m = 0
    for x, y in itertools.zip_longest(q(ca, sql), q(cb, sql)):
        m += 1
        if x != y: bad.append(('outbox', m, x, y)); break
    return n, m, bad
if __name__ == '__main__':
    n, m, bad = compare(sys.argv[1], sys.argv[2])
    print('reach_in rows', n, 'outbox rows', m, 'DIFF' if bad else 'EQUAL', bad[:4])
