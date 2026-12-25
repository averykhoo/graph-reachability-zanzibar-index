"""What numbering one object's nodes together costs: re-number sampled people's out rows object by object and size them again."""
import sys, sqlite3, pickle, bisect, random, json, zlib, time
from pyroaring import BitMap
src = sys.argv[1]; n = int(sys.argv[2]); L = pickle.load(open(src + '.layout', 'rb')); db = sqlite3.connect(src)
base, cnt, types = L['base'], L['cnt'], L['types']
fams = sorted((b, f) for f, b in base.items()); starts = [b for b, f in fams]
per_type = {}
for b, f in fams: per_type.setdefault(f[0], []).append(b)
tbase = {}; nid = 1 << 20
for t, bs in per_type.items(): tbase[t] = nid; nid += cnt[types[t]] * len(bs)
slot = {b: (tbase[f[0]], len(per_type[f[0]]), per_type[f[0]].index(b), cnt[types[f[0]]]) for b, f in fams}
def new_id(o):
    i = bisect.bisect_right(starts, o) - 1
    if i < 0: return o
    b = starts[i]; T, K, k, c = slot[b]
    if o - b >= c: return o
    return T + (o - b) * K + k
def zsize(r, sub, level=1):
    """Each row: the smaller of the roaring bytes and zlib of the plain bit string of its 2**sub ids."""
    rows = nb = 0; cur = None; part = []; nbytes = (1 << sub) // 8; mask = (1 << sub) - 1
    def flush():
        m = BitMap(part); m.run_optimize(); a = len(m.serialize())
        buf = bytearray(nbytes)
        for x in part: x &= mask; buf[x >> 3] |= 1 << (x & 7)
        return min(a, len(zlib.compress(bytes(buf), level)) + 1)
    for x in r:
        c = x >> sub
        if c != cur:
            if part: nb += flush(); rows += 1
            cur = c; part = []
        part.append(x)
    if part: nb += flush(); rows += 1
    return rows, nb
def size(r, sub):
    rows = nb = 0; cur = None; part = []
    for x in r:
        c = x >> sub
        if c != cur:
            if part: m = BitMap(part); m.run_optimize(); nb += len(m.serialize()); rows += 1
            cur = c; part = []
        part.append(x)
    if part: m = BitMap(part); m.run_optimize(); nb += len(m.serialize()); rows += 1
    return rows, nb
people = [r[0] for r in db.execute('select subject from c_out group by subject order by count(*) desc limit 1100')]
random.Random(7).shuffle(people); tot = {'pairs': 0, 'rows_by_relation': 0, 'bytes_by_relation': 0, 'rows_by_object': 0, 'bytes_by_object': 0, 'rows_by_object_1024': 0, 'bytes_by_object_1024': 0}
for s in people[:n]:
    r = BitMap()
    for (body,) in db.execute('select body from c_out where subject = ?', (s,)): r |= BitMap.deserialize(body)
    a = size(r, 12); m = BitMap(sorted(new_id(o) for o in r)); b = size(m, 12); c = size(m, 10); z = zsize(m, 12); z2 = zsize(r, 12); z3 = zsize(m, 14); tot['bytes_by_object_zlib'] = tot.get('bytes_by_object_zlib', 0) + z[1]; tot['bytes_by_relation_zlib'] = tot.get('bytes_by_relation_zlib', 0) + z2[1]; tot['rows_by_object_16384'] = tot.get('rows_by_object_16384', 0) + z3[0]; tot['bytes_by_object_16384_zlib'] = tot.get('bytes_by_object_16384_zlib', 0) + z3[1]
    tot['pairs'] += len(r); tot['rows_by_relation'] += a[0]; tot['bytes_by_relation'] += a[1]; tot['rows_by_object'] += b[0]; tot['bytes_by_object'] += b[1]; tot['rows_by_object_1024'] += c[0]; tot['bytes_by_object_1024'] += c[1]
print(json.dumps({'file': src.split('/')[-1], 'people': n, **tot}))
