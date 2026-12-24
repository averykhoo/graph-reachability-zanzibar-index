"""Sizes and counts of the graph index closure as rows, columnar files and roaring blobs. No times.

Evidence for docs/graph-columnar-2026-12-24.md. Run 2026-12-24 at 3bb9e3e's code; results in the .json beside this file.

  python measure.py build WORLD DIR    needs this repo on PYTHONPATH (root and src): build the world, apply writes, dump
  python measure.py pack WORLD DIR     needs duckdb 2.0.1, pyarrow 27, numpy: Parquet and DuckDB sizes, row groups per write
  python measure.py churn WORLD DIR    the same tools: sizes with 10% and with all node ids shuffled
  python measure.py codecs WORLD DIR   needs numpy and pyroaring: one closure, ids only, one codec at a time
  python measure.py reads WORLD DIR    what the statements of each write read (WORLD from READ_WORLDS, DIR new for each)

`build` and `pack` are the script as it ran; `churn` and `codecs` were separate files and are folded in. The keys `statements`
in the json come from a third script, which drove benchmarks/tk345_closure_blobs.py::open_meter over the worlds
('open', 2e-4, 1000, None), ('scoped', 2e-4, 1000, None) and ('open', 1e-3, 1000, None).
"""
import json, os, shutil, sqlite3, sys
from pathlib import Path

# name -> (profile, f, n_users, issue_mult)
WORLDS = {
    'scoped-1000u-100i': ('scoped', 1e-4, 1000, None),
    'scoped-1000u-300i': ('scoped', 3e-4, 1000, None),
    'scoped-1000u-1000i': ('scoped', 1e-3, 1000, None),
    'team-1000u-m0.01': ('team', 1.0, 1000, 0.01),
    'team-1000u-m0.003': ('team', 1.0, 1000, 0.003),
    'team-f0.003-m0.3': ('team', 0.003, 1000, 0.3),       # tk345's judged shape: a cross check
    'open-u40': ('open', 1e-5, 40, None),                 # tiny, for the check by hand
}
READ_WORLDS = {'open-200i': ('open', 2e-4, 1000, None), 'scoped-200i': ('scoped', 2e-4, 1000, None)}
KINDS = ('add_ordinary_issue', 'set_level', 'add_team_member', 'revoke_team_member')
SIZES = (100, 1_000, 10_240, 122_880, 1_048_576)          # rows per row group


def save(d, name, rec):
    p = Path(d) / name
    t = p.with_suffix('.tmp'); t.write_text(json.dumps(rec, indent=1)); t.replace(p)


# --------------------------------------------------------------------------- build side (repo code)
def dump(path, out):
    from array import array
    con = sqlite3.connect(path)
    cols = [array('q') for _ in range(5)]
    for row in con.execute("select subject_id, object_id, direct_edge_count, indirect_edge_count, derived from zanzibar_edge "
                           "where store_id='gidx'"):
        for c, v in zip(cols, row):
            c.append(v)
    con.close()
    with open(out, 'wb') as f:
        for c in cols:
            c.tofile(f)
    return len(cols[0])


def edge_btrees(path):
    con = sqlite3.connect(path)
    r = con.execute("select name, pageno from dbstat where name in (select name from sqlite_schema where tbl_name='zanzibar_edge')").fetchall()
    con.close()
    return r


def pages_changed(base, work):
    """4 KiB pages of the edge table and its indexes whose bytes differ after the write."""
    out = {}
    owner = {p: n for n, p in edge_btrees(work)}
    with open(base, 'rb') as a, open(work, 'rb') as b:
        n = 0
        while True:
            y = b.read(4096)
            if not y:
                break
            n += 1
            if a.read(4096) != y and n in owner:
                out[owner[n]] = out.get(owner[n], 0) + 1
    return out


def build(name, d):
    from benchmarks import tk345_closure_blobs as tk
    d = Path(d); d.mkdir(parents=True, exist_ok=True)
    tk.EXTRA_WORLDS[name] = WORLDS[name]
    w, tuples, base, ruleset = tk.build_world(name, d)
    rec = dict(world=name, counts=w.counts, tuples=len(tuples))
    rec['closure_rows'] = dump(base, d / 'base.bin')
    con = sqlite3.connect(base)
    rec['sqlite_btrees'] = dict(con.execute("select name, sum(pgsize) from dbstat where name in (select name from sqlite_schema "
                                            "where tbl_name in ('zanzibar_edge','zanzibar_node')) group by name").fetchall())
    rec['sqlite_edge_bytes'] = tk.table_bytes(con, 'zanzibar_edge')
    rec['sqlite_node_bytes'] = tk.table_bytes(con, 'zanzibar_node')
    from zanzibar.setengine.models import RelationTuple
    project_of = {n: p for p, n in con.execute(f"select subject_name, object_name from {RelationTuple.__tablename__} "
                                               "where relation='project' and object_type='ticket'")}
    nodes = con.execute("select id,type,name,predicate from zanzibar_node where store_id='gidx'").fetchall()
    con.close()
    rec['nodes'] = len(nodes)
    grouped = tk.grouped_ids(nodes, project_of)
    json.dump([[n, *x, grouped[n], project_of.get(x[1]) if x[0] == 'ticket' else (x[1] if x[0] == 'project' else None)]
               for n, *x in nodes], open(d / 'nodes.json', 'w'))
    save(d, 'build.json', rec); print(name, 'built', rec['closure_rows'], flush=True)

    # writes: ops of tk345's plan, each on a fresh copy
    rec['writes'] = []
    targets = 2 if rec['closure_rows'] > 1_500_000 else 3
    plan = [j for j in tk.write_plan(w, tuples) if j[0] in KINDS and j[1] < targets]
    del tuples
    for i, (kind, target, ops, _) in enumerate(plan):
        work = d / 'work.sqlite'
        shutil.copyfile(base, work)
        eng, sess, meter, writer = tk.open_meter(work, ruleset)
        meter.reset(); writer.apply(ops)
        gross = {op: meter.rows['edge', op] for op in ('insert', 'update', 'delete')}
        sess.close(); eng.dispose()
        dump(work, d / f'after{i}.bin')
        con = sqlite3.connect(work)
        top = max(n[0] for n in nodes)
        new = con.execute("select id,type,name,predicate from zanzibar_node where id>?", (top,)).fetchall()
        con.close()
        rec['writes'].append(dict(kind=kind, target=target, ops=ops, gross=gross, file=f'after{i}.bin', new_nodes=new,
                                  sqlite_pages=pages_changed(base, work)))
        save(d, 'build.json', rec); print(name, kind, target, gross, flush=True)
    (d / 'work.sqlite').unlink()

    # roaring, both directions, as built and by project
    closure = tk.read_closure(base)
    rec['roaring'] = {}
    for order in ('stored', 'project'):
        blobs = tk.build_blobs(closure if order == 'stored' else tk.remap(closure, grouped.__getitem__))
        by, uniq = {}, {}
        for (way, kind, _, _), p in blobs.items():
            k = f'{way}.{kind}'
            by[k] = by.get(k, 0) + len(p); uniq.setdefault(k, set()).add(p)
        rec['roaring'][order] = dict(blobs=len(blobs), payload=sum(map(len, blobs.values())), by_kind=by,
                                     distinct_payload={k: sum(map(len, v)) for k, v in uniq.items()},
                                     distinct_blobs={k: len(v) for k, v in uniq.items()},
                                     stored_in_sqlite=tk.stored_blob_bytes(blobs))
        save(d, 'build.json', rec)
        del blobs, uniq
    print(name, 'roaring done', flush=True)


# --------------------------------------------------------------------------- columnar side
def load(p):
    import numpy as np
    a = np.fromfile(p, dtype='<i8')
    return a.reshape(5, -1)


def pack(name, d):
    import duckdb, numpy as np, pyarrow as pa, pyarrow.parquet as pq
    d = Path(d); rec = json.loads((d / 'build.json').read_text())
    base = load(d / 'base.bin'); n = base.shape[1]
    nodes = json.load(open(d / 'nodes.json'))
    top = max(x[0] for x in nodes)
    lut = np.zeros(top + 1, dtype='i8')
    for x in nodes:
        lut[x[0]] = x[4]
    ids = {'stored': (base[0], base[1]), 'project': (lut[base[0]], lut[base[1]])}
    out = dict(world=name, closure_rows=n, versions=dict(duckdb=duckdb.__version__, pyarrow=pa.__version__), files={})
    rgbytes = {}

    def table(s, o, order, keys_only=False):
        first, second = (s, o) if order == 'so' else (o, s)
        ix = np.lexsort((second, first))
        cols = dict(subject_id=pa.array(s[ix].astype('i4')), object_id=pa.array(o[ix].astype('i4')))
        if not keys_only:
            cols.update(direct=pa.array(base[2][ix].astype('i4')), paths=pa.array(base[3][ix].astype('i8')), derived=pa.array(base[4][ix] == 1))
        return pa.table(cols)

    empty = d / 'empty.duckdb'; empty.unlink(missing_ok=True)
    c = duckdb.connect(str(empty)); c.execute('create table t(i int)'); c.execute('checkpoint'); c.close()
    out['duckdb_empty_file'] = empty.stat().st_size
    for ido, (s, o) in ids.items():
        for order in ('so', 'os'):
            t = table(s, o, order)
            for rg in (10_240, 122_880):
                for enc in ('dict', 'delta'):
                    p = d / 'x.parquet'
                    kw = {} if enc == 'dict' else dict(use_dictionary=['direct', 'paths'], column_encoding={
                        'subject_id': 'DELTA_BINARY_PACKED', 'object_id': 'DELTA_BINARY_PACKED'})
                    pq.write_table(t, p, compression='zstd', compression_level=3, row_group_size=rg, **kw)
                    md = pq.ParquetFile(p).metadata
                    col = {}
                    for g in range(md.num_row_groups):
                        for j in range(5):
                            cc = md.row_group(g).column(j); col[cc.path_in_schema] = col.get(cc.path_in_schema, 0) + cc.total_compressed_size
                    k = f'parquet.{enc}.rg{rg}.{ido}.{order}'
                    out['files'][k] = p.stat().st_size; out.setdefault('parquet_columns', {})[k] = col
                    rgbytes[k] = [sum(md.row_group(g).column(j).total_compressed_size for j in range(5)) for g in range(md.num_row_groups)]
                    p.unlink()
            p = d / 'x.duckdb'; p.unlink(missing_ok=True)
            c = duckdb.connect(str(p), config=dict(threads=1, memory_limit='2GB'))
            c.register('src', t); c.execute('create table edge as select * from src'); c.execute('checkpoint')
            assert c.execute('select count(*) from edge').fetchone()[0] == n
            enc = c.execute("select column_name, compression, count(*) from pragma_storage_info('edge') where segment_type<>'VALIDITY' "
                            "group by all order by all").fetchall()
            c.close()
            out['files'][f'duckdb.{ido}.{order}'] = p.stat().st_size
            out.setdefault('duckdb_encodings', {})[f'{ido}.{order}'] = enc
            p.unlink(); save(d, 'pack.json', out)
            del t

    # writes: which row groups do the changed rows fall in
    SH = 1024                                              # room between ids for the nodes a write creates
    proj_top = {}
    for x in nodes:
        if x[5] is not None:
            proj_top[x[5]] = max(proj_top.get(x[5], 0), x[4])
    key = lambda a, b: a * (1 << 32) + b
    sorted_base = {}
    for ido, (s, o) in ids.items():
        m = SH if ido == 'project' else 1
        sorted_base[ido, 'so'] = np.sort(key(s * m, o * m)); sorted_base[ido, 'os'] = np.sort(key(o * m, s * m))
    kb = key(base[0], base[1]); ib = np.argsort(kb); kbs = kb[ib]; vb = base[2:][:, ib]
    out['writes'] = []
    for wr in rec['writes']:
        a = load(d / wr['file']); ka = key(a[0], a[1]); ia = np.argsort(ka); kas = ka[ia]; va = a[2:][:, ia]
        _, xb, xa = np.intersect1d(kbs, kas, assume_unique=True, return_indices=True)
        upd = kbs[xb][(vb[:, xb] != va[:, xa]).any(axis=0)]
        ins = np.setdiff1d(kas, kbs, assume_unique=True); dele = np.setdiff1d(kbs, kas, assume_unique=True)
        ch = np.concatenate([upd, ins, dele]); cs, co = ch >> 32, ch & 0xFFFFFFFF
        g = wr['gross']
        assert g['insert'] - g['delete'] == a.shape[1] - n
        r = dict(kind=wr['kind'], target=wr['target'], gross=sum(g.values()), changed=len(ch), inserted=len(ins), deleted=len(dele),
                 updated=len(upd), distinct_subjects=int(len(np.unique(cs))), distinct_objects=int(len(np.unique(co))),
                 sqlite_pages=wr['sqlite_pages'], groups={}, parquet_bytes={})
        if not len(ch):
            out['writes'].append(r); continue
        hi = max([top] + [x[0] for x in wr['new_nodes']])
        big = np.zeros(hi + 1, dtype='i8'); big[:top + 1] = lut * SH
        issue_proj = {op[1][5]: op[1][2] for op in wr['ops'] if op[1][3] == 'project'}
        last = int(lut.max()) * SH
        for i, (nid, typ, nm, pred) in enumerate(sorted(wr['new_nodes'])):
            home = issue_proj.get(nm) if typ == 'ticket' else None
            big[nid] = (proj_top[home] * SH if home in proj_top else last) + 1 + i
        for ido in ids:
            s, o = (cs, co) if ido == 'stored' else (big[cs], big[co])
            for order in ('so', 'os'):
                pos = np.searchsorted(sorted_base[ido, order], np.sort(key(s, o) if order == 'so' else key(o, s)))
                pos = np.minimum(pos, n - 1)
                for z in SIZES:
                    r['groups'][f'{ido}.{order}.{z}'] = int(len(np.unique(pos // z)))
                for z in (10_240, 122_880):
                    by = rgbytes[f'parquet.dict.rg{z}.{ido}.{order}']
                    r['parquet_bytes'][f'{ido}.{order}.{z}'] = int(sum(by[g] for g in np.unique(pos // z)))
        out['writes'].append(r); save(d, 'pack.json', out)
    out['total_groups'] = {z: -(-n // z) for z in SIZES}
    save(d, 'pack.json', out); print(name, 'packed', flush=True)


def churn(name, d):
    import duckdb, numpy as np, pyarrow as pa, pyarrow.parquet as pq
    b = load(Path(d) / 'base.bin'); n = b.shape[1]; top = int(b[:2].max()); r = np.random.default_rng(20261206); out = {}
    x, y = Path(d) / 'c.parquet', Path(d) / 'c.duckdb'
    for label, frac in (('stored', 0), ('shuffled10', .1), ('shuffled', 1.)):
        lut = np.arange(top + 1); pick = np.sort(r.choice(top + 1, int(frac * (top + 1)), replace=False)); lut[pick] = r.permutation(pick)
        s, o = lut[b[0]], lut[b[1]]
        for order in ('so', 'os'):
            ix = np.lexsort((o, s) if order == 'so' else (s, o))
            t = pa.table(dict(subject_id=s[ix].astype('i4'), object_id=o[ix].astype('i4'), direct=b[2][ix].astype('i4'), paths=b[3][ix],
                              derived=b[4][ix] == 1))
            for enc, kw in (('dict', {}), ('delta', dict(use_dictionary=['direct', 'paths'], column_encoding={
                    'subject_id': 'DELTA_BINARY_PACKED', 'object_id': 'DELTA_BINARY_PACKED'}))):
                pq.write_table(t, x, compression='zstd', compression_level=3, row_group_size=122880, **kw)
                out[f'{label}.{enc}.{order}'] = x.stat().st_size / n
            y.unlink(missing_ok=True)
            c = duckdb.connect(str(y), config=dict(threads=1)); c.register('t', t); c.execute('create table e as select * from t')
            c.execute('checkpoint'); c.close(); out[f'{label}.duckdb.{order}'] = y.stat().st_size / n
    x.unlink(); y.unlink(); save(d, 'churn.json', out); print(name, json.dumps(out))


def codecs(name, d):
    """Same closure, same ids, one codec at a time, so the sizes are like for like. Bytes per row, both directions, ids only."""
    import zlib
    import numpy as np
    from pyroaring import BitMap
    a = load(Path(d) / 'base.bin'); n = a.shape[1]

    def varint(v):
        g = np.diff(v, prepend=0); g = (g << 1) ^ (g >> 63); out = bytearray()
        for q in g.tolist():
            while q > 127:
                out.append(q & 127 | 128); q >>= 7
            out.append(q)
        return bytes(out)

    r = dict(varint_zlib_65536=0, roaring_exist=0, roaring_exist_zlib_per_blob=0, roaring_exist_zlib_joined_1MiB=0,
             distinct_exist_blobs_only=0)
    for x, y in ((a[0], a[1]), (a[1], a[0])):
        ix = np.lexsort((y, x)); k, v = x[ix], y[ix]
        for i in range(0, n, 65536):
            r['varint_zlib_65536'] += len(zlib.compress(varint(k[i:i + 65536]), 6)) + len(zlib.compress(varint(v[i:i + 65536]), 6))
        blobs = []
        for p in np.split(v, np.flatnonzero(np.diff(k)) + 1):
            m = BitMap(p.astype('u4')); m.run_optimize(); blobs.append(m.serialize())
        s = b''.join(blobs); r['roaring_exist'] += len(s)
        r['roaring_exist_zlib_per_blob'] += sum(min(len(z), len(zlib.compress(z, 6))) for z in blobs)
        r['roaring_exist_zlib_joined_1MiB'] += sum(len(zlib.compress(s[i:i + 2**20], 6)) for i in range(0, len(s), 2**20))
        r['distinct_exist_blobs_only'] += sum(map(len, set(blobs)))
    out = {k: round(v / n, 4) for k, v in r.items()}
    save(d, 'codecs.json', out); print(name, json.dumps(out))


def reads(name, d):
    """What the statements of a write are, which part of the closure they read, and the write as one record per key.

    In SQLite, on a copy per write. `closure_reads` counts SELECTs on zanzibar_edge outside `_add_direct_edge_unsafe`."""
    import re
    from collections import Counter
    from pyroaring import BitMap
    from sqlalchemy import event
    from benchmarks import tk345_closure_blobs as tk
    d = Path(d); d.mkdir(parents=True, exist_ok=True)
    tk.EXTRA_WORLDS[name] = READ_WORLDS[name]
    w, tuples, base, ruleset = tk.build_world(name, d)
    edge_sql = "select subject_id, object_id, direct_edge_count, indirect_edge_count, derived from zanzibar_edge where store_id='gidx'"
    con = sqlite3.connect(base); before = set(con.execute(edge_sql)); con.close()
    out = []
    for kind, target, ops, _ in tk.write_plan(w, tuples):
        if kind not in KINDS:
            continue
        work = d / 'work.sqlite'; shutil.copyfile(base, work)
        eng, sess, meter, writer = tk.open_meter(work, ruleset)
        by, pairs, one_sided = Counter(), Counter(), Counter()

        @event.listens_for(eng, 'before_cursor_execute')
        def seen(_c, _cur, sql, params, _ctx, _many):
            verb = sql.lstrip().split(None, 1)[0].upper(); t = re.search(r'(?:from|into|update)\s+"?(zanzibar_\w+)', sql, re.I)
            t = t.group(1) if t else ''
            where = 'inside' if meter.inside else 'outside'; by[f'{where} {verb} {t}'] += 1
            if where == 'outside' and verb == 'SELECT' and t == 'zanzibar_edge':
                cond = sql[sql.upper().index('WHERE'):]
                m = re.search(r'\(zanzibar_edge\.subject_id, zanzibar_edge\.object_id\) IN \(VALUES ((?:\(\?, \?\)(?:, )?)+)\)', cond)
                if m:
                    k = m.group(1).count('('); ids = params[1:1 + 2 * k]
                    pairs[tuple(zip(ids[::2], ids[1::2]))] += 1
                elif 'subject_id = ?' in cond and 'object_id = ?' in cond:
                    pairs[((params[1], params[2]),)] += 1
                else:
                    one_sided[re.sub(r'\s+', ' ', cond)[:160]] += 1
        meter.reset(); by.clear(); writer.apply(ops)
        st, outside = meter.statements, meter.outside
        sess.close(); eng.dispose()
        con = sqlite3.connect(work); after = set(con.execute(edge_sql))
        people = {n for n, in con.execute("select id from zanzibar_node where store_id='gidx' and type='user' and predicate='...'")}
        con.close()
        b = {r[:2]: r[2:] for r in before - after}; a = {r[:2]: r[2:] for r in after - before}
        changed = set(a) | set(b); subj = {s for s, _ in changed}; obj = {o for _, o in changed}
        side = 0 if len(subj) <= len(obj) else 1
        # one record per key of the narrow side; one bitmap for each different (direct, paths, derived) change
        recs = {}
        for p in changed:
            x, y = a.get(p, (0, 0, 0)), b.get(p, (0, 0, 0))
            recs.setdefault((p[side], x[0] - y[0], x[1] - y[1], x[2] - y[2]), []).append(p[1 - side])
        size = 0
        for v in recs.values():
            m = BitMap(v); m.run_optimize(); size += len(m.serialize())
        touched = set(subj) & people if kind.endswith('team_member') else set()
        r = dict(kind=kind, target=target, statements=st, outside=outside, reconciles=meter.reconciles,
                 closure_reads=by['outside SELECT zanzibar_edge'], all_closure=sum(v for k, v in by.items() if k.endswith(' zanzibar_edge')),
                 by=dict(by.most_common()),
                 point_reads=sum(pairs.values()), distinct_point_reads=len(pairs), one_sided_reads=sum(one_sided.values()),
                 distinct_objects_probed=len({o for k in pairs for _, o in k}), distinct_subjects_probed=len({s for k in pairs for s, _ in k}),
                 point_reads_about_changed_person=sum(n for k, n in pairs.items() if any(s in touched for s, _ in k)) if touched else None,
                 changed_pairs=len(changed), n_subj=len(subj), n_obj=len(obj), narrow_side='subject' if side == 0 else 'object',
                 narrow_keys=min(len(subj), len(obj)), narrow_bitmaps=len(recs), narrow_bytes=size)
        out.append(r); save(d, f'reads-{name}.json', out)
        print(name, json.dumps({k: v for k, v in r.items() if k != 'by'}), flush=True)
    (d / 'work.sqlite').unlink()


if __name__ == '__main__':
    {'build': build, 'pack': pack, 'churn': churn, 'codecs': codecs, 'reads': reads}[sys.argv[1]](*sys.argv[2:4])
