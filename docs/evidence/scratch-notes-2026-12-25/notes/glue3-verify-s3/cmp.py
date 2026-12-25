import sys, json, collections
A, B = ([json.loads(l) for l in open(f)] for f in sys.argv[1:3]); c = collections.Counter(); assert len(A) == len(B), (len(A), len(B))
for a, b in zip(A, B):
    assert a[:2] == b[:2]; names = 'seed batch verdict nops nedges nodes edges residues noutbox outbox order'.split(); d = [n for n, x, y in zip(names, a, b) if x != y]
    c['same' if not d else ','.join(d)] += 1; c['edge rows'] += a[4]; c['outbox rows'] += a[8]
    if d and d != ['order'] and c['shown'] < 8: c['shown'] += 1; print(a[:3], b[2], d)
print(dict(c))
