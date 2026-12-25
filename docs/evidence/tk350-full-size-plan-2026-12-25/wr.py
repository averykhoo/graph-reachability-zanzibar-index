"""Routine writes, a check and both lookups on rows updated in place (c_out, c_in). SQLite file or PostgreSQL DSN.
Counts rows read and written, body bytes written, WAL bytes (PostgreSQL), CPU seconds of client and server backend."""
import sys, os, time, random, json, sqlite3
from collections import defaultdict
from pyroaring import BitMap
SUB = int(os.environ.get('SUB', '12')); target = sys.argv[1]; PG = target.startswith('postgres'); rnd = random.Random(20261225)
if PG:
    import psycopg2
    db = psycopg2.connect(target); cur = db.cursor(); P = '%s'
    cur.execute('select pg_backend_pid()'); bpid = cur.fetchone()[0]
else:
    db = sqlite3.connect(target, isolation_level=None); cur = db.cursor(); P = '?'; bpid = None
    cur.execute('pragma journal_mode=wal'); cur.execute('pragma synchronous=normal'); cur.execute('pragma cache_size=-65536')
def srv():
    if not bpid: return 0.0
    f = open(f'/proc/{bpid}/stat').read().rsplit(')', 1)[1].split(); return (int(f[11]) + int(f[12])) / 100
def wal():
    if PG: cur.execute("select pg_wal_lsn_diff(pg_current_wal_lsn(),'0/0')"); return int(cur.fetchone()[0])
    p = target + '-wal'; return os.path.getsize(p) if os.path.exists(p) else 0
def begin():
    if not PG: cur.execute('begin immediate')
def commit():
    if PG: db.commit()
    else: cur.execute('commit')
st = defaultdict(int)
def q(sql, args=()):
    st['statements'] += 1; cur.execute(sql.replace('?', P), args); return cur
def get_out(keys):
    """keys: (subject, chunk) pairs -> {key: BitMap}; one statement per chunk, subjects in pieces of 400."""
    by = defaultdict(list); out = {}
    for s, c in keys: by[c].append(s)
    for c, ss in by.items():
        for i in range(0, len(ss), 400):
            part = ss[i:i + 400]
            for s, body in q(f'select subject, body from c_out where chunk = ? and subject in ({",".join([P] * len(part))})'.replace(P, '?'), [c] + part):
                out[(s, c)] = BitMap.deserialize(bytes(body)); st['rows_read'] += 1
    return out
def put_out(rows):
    live = [(s, c, r) for (s, c), r in rows.items() if r]; dead = [(s, c) for (s, c), r in rows.items() if not r]
    data = []
    for s, c, r in live:
        r.run_optimize(); z = r.serialize(); st['bytes_written'] += len(z); data.append((s, c, z if not PG else psycopg2.Binary(z)))
    st['rows_written'] += len(data); st['statements'] += 1
    sql = 'insert into c_out(subject, chunk, body) values(?,?,?) on conflict(subject, chunk) do update set body = excluded.body'.replace('?', P)
    if PG:
        from psycopg2.extras import execute_values
        execute_values(cur, sql.replace('values(%s,%s,%s)', 'values %s'), data, page_size=1000)
    else: cur.executemany(sql, data)
    for s, c in dead: q('delete from c_out where subject = ? and chunk = ?', (s, c)); st['rows_written'] += 1
def get_in(objs):
    out = {}
    for i in range(0, len(objs), 400):
        part = objs[i:i + 400]
        for o, body in q(f'select object, body from c_in where object in ({",".join("?" * len(part))})', part):
            out[o] = BitMap.deserialize(bytes(body)); st['rows_read'] += 1
    return out
def put_in(rows):
    data = []
    for o, S in rows.items():
        if S:
            S.run_optimize(); z = S.serialize(); st['bytes_written'] += len(z); data.append((o, z if not PG else psycopg2.Binary(z)))
        else: q('delete from c_in where object = ?', (o,))
    st['rows_written'] += len(rows); st['statements'] += 1
    sql = 'insert into c_in(object, body) values(?,?) on conflict(object) do update set body = excluded.body'.replace('?', P)
    if PG:
        from psycopg2.extras import execute_values
        execute_values(cur, sql.replace('values(%s,%s)', 'values %s'), data, page_size=1000)
    else: cur.executemany(sql, data)
def change(pairs_by_obj, add):
    """pairs_by_obj: {object: BitMap of subjects}. Set or clear those pairs on both sides."""
    ins = get_in(list(pairs_by_obj)); touch = defaultdict(list)
    for o, S in pairs_by_obj.items():
        cur_S = ins.get(o, BitMap()); ins[o] = (cur_S | S) if add else (cur_S - S)
        for s in S: touch[(s, o >> SUB)].append(o)
    outs = get_out(list(touch)); new = {}
    for k, objs in touch.items():
        r = outs.get(k, BitMap()); new[k] = (r | BitMap(objs)) if add else (r - BitMap(objs))
    put_in(ins); put_out(new)
    return sum(len(S) for S in pairs_by_obj.values())
res = []
def run(name, fn):
    global st
    st = defaultdict(int)
    if PG: q('checkpoint'); db.commit(); st = defaultdict(int)
    w0, c0, s0 = wal(), time.process_time(), srv(); begin(); n = fn(); commit()
    r = {'write': name, 'pairs': n, **st, 'log_bytes': wal() - w0, 'client_cpu_s': round(time.process_time() - c0, 3), 'server_cpu_s': round(srv() - s0, 3)}
    res.append(r); print(json.dumps(r), flush=True)

lo, hi = q('select min(object), max(object) from c_in').fetchone()
people = [r[0] for r in q('select subject from c_out group by subject order by count(*) desc limit 1200')]
def sample_objs(n, lo_sz, hi_sz, avoid=None):
    got = {}
    while len(got) < n:
        ids = [rnd.randrange(lo, hi + 1) for _ in range(400)]
        for o, S in get_in(ids).items():
            if lo_sz <= len(S) <= hi_sz and (avoid is None or avoid not in S): got[o] = S
            if len(got) >= n: break
    return got
# an "issue": 21 nodes with wide audiences, numbered by relation (scattered over 21 chunks)
issue = sample_objs(21, 30, 1000)
run('old issue removed (21 nodes, scattered ids)', lambda: change(issue, False))
run('old issue added back', lambda: change(issue, True))
for i in range(3):
    fresh = {hi + 1 + i * 21 + k: S for k, S in enumerate(issue.values())}
    run(f'new issue {i} (21 new nodes, adjacent ids)', lambda: change(fresh, True))
p = people[len(people) // 2]
for n in (432, 3000):
    objs = sample_objs(n, 1, 999, avoid=p); mine = {o: BitMap([p]) for o in objs}
    run(f'one person gains {n} objects', lambda: change(mine, True))
    run(f'one person loses {n} objects', lambda: change(mine, False))
# reads
keys = [(rnd.choice(people), rnd.randrange(lo, hi + 1)) for _ in range(2000)]
sql = 'select body from c_out where subject = ? and chunk = ?'.replace('?', P)
c0, s0 = time.process_time(), srv(); yes = 0; nbytes = 0
for s, o in keys:
    cur.execute(sql, (s, o >> SUB)); row = cur.fetchone()
    if row: b = bytes(row[0]); nbytes += len(b); yes += o in BitMap.deserialize(b)
r = {'read': 'check, 1 statement, 1 row', 'n': len(keys), 'allowed': yes, 'mean_row_bytes': nbytes // len(keys), 'client_us': round((time.process_time() - c0) / len(keys) * 1e6, 1), 'server_us': round((srv() - s0) / len(keys) * 1e6, 1)}
res.append(r); print(json.dumps(r), flush=True)
for name, sql, ids in (('what can X reach, all relations', 'select body from c_out where subject = ?', people[:3] + people[600:603]), ('who reaches Y', 'select body from c_in where object = ?', list(issue)[:6])):
    for x in ids:
        c0, s0 = time.process_time(), srv(); n = rows = nb = 0
        for (body,) in q(sql, (x,)): b = bytes(body); rows += 1; nb += len(b); n += len(BitMap.deserialize(b))
        r = {'read': name, 'answers': n, 'rows': rows, 'bytes': nb, 'client_ms': round((time.process_time() - c0) * 1e3, 2), 'server_ms': round((srv() - s0) * 1e3, 2)}
        res.append(r); print(json.dumps(r), flush=True)
if PG: db.commit()
