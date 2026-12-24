"""What the closure is made of, and what cutting hub nodes out of it would save. Counts only, no times.

Evidence for docs/graph-index-redesign-2026-12-24.md. Builds a real graph index with the bulk builder, then reads its rows.

  python <this> build WORLD PROFILE F DB [key=value ...]     e.g. build jira open 1e-4 /tmp/x.db
  python <this> cut DB                                        prints one JSON record

A CUT node c keeps every row that starts or ends at c and drops every pair (a, b), neither a cut, whose every path passes
through a cut. Kept rows = rows touching a cut + the closure of the direct graph with the cuts removed. A check is then
row(u, o) OR exists cut c with row(u, c) and row(c, o). Cuts are chosen greedily by (rows into c) x (rows out of c) in the
graph without the cuts chosen so far, and the kept rows are then counted exactly.
"""
import json, sqlite3, sys
from collections import Counter, defaultdict


def build(world, profile, f, db, knobs):
    from sqlmodel import Session, create_engine
    from benchmarks import atlassian_scale_gen as gen
    from benchmarks.atlassian_scale_bench import seed
    from zanzibar.store import build_index
    w = gen.make_world(world, float(f), profile=profile, **knobs)
    eng = create_engine(f'sqlite:///{db}')
    n = seed(eng, 'src', gen.schema_text(world), gen.generate(w))
    with Session(eng) as s:
        build_index(s, 'src', index_store_id='gidx', bulk=True)
        s.commit()
    print(json.dumps(dict(tuples=n, counts=w.counts)))


def closure_without(succ, order, cut):
    """Rows of the closure of the direct graph with the nodes in ``cut`` removed; also in/out row counts per node."""
    desc = {}
    for v in order:                                # reverse topological: successors first
        if v in cut:
            continue
        d = set()
        for x in succ.get(v, ()):
            if x not in cut:
                d.add(x)
                d |= desc[x]
        desc[v] = d
    n_in = Counter()
    for v, d in desc.items():
        for x in d:
            n_in[x] += 1
    return sum(len(d) for d in desc.values()), {v: len(d) for v, d in desc.items()}, n_in


def cut(db):
    con = sqlite3.connect(db)
    node = {i: (t, p, w) for i, t, p, w in con.execute("select id, type, predicate, wildcard from zanzibar_node where store_id='gidx'")}
    rows = con.execute("select subject_id, object_id, direct_edge_count, derived from zanzibar_edge where store_id='gidx'").fetchall()
    sizes = dict(con.execute("select name, sum(pgsize) from dbstat where name like '%zanzibar_edge%' or name like '%outbox%' group by name"))
    outbox = con.execute("select count(*) from zanzibar_delta_outbox").fetchone()[0]
    derived_nodes = {o for _, o, _, dv in rows if dv}

    def cls(i):
        t, p, w = node[i]
        if w:
            return f'{t}: star node'
        if p == '...':
            return f'{t}: entity'
        if '.' in p:
            return f'{t}: leaf of a boolean rule'
        return f'{t}#{p}' + (' (and / but not result)' if i in derived_nodes else '')

    by_obj = Counter()
    for s, o, d, dv in rows:
        by_obj[cls(o)] += 1
    total = len(rows)
    n_der = sum(1 for r in rows if r[3])
    # rows a cut can never remove unaided: a result row written by the processor is a DIRECT edge from the person
    succ, pred = defaultdict(list), defaultdict(list)
    for s, o, d, dv in rows:
        if d:
            succ[s].append(o)
            pred[o].append(s)
    indeg = {v: len(pred.get(v, ())) for v in node}
    stack, topo = [v for v in node if indeg[v] == 0], []
    while stack:
        v = stack.pop()
        topo.append(v)
        for x in succ.get(v, ()):
            indeg[x] -= 1
            if indeg[x] == 0:
                stack.append(x)
    order = topo[::-1]
    full, n_out, n_in = closure_without(succ, order, set())
    if full != total:
        raise SystemExit(f'closure recomputed from direct edges has {full} rows, the table has {total}')
    full_in, full_out = dict(n_in), dict(n_out)
    into = defaultdict(set)                         # full closure, object -> subjects, for cuts per object
    for s, o, d, dv in rows:
        into[o].add(s)
    cuts, steps = set(), []
    for k in range(1, 33):
        best = max((v for v in node if v not in cuts), key=lambda v: n_in.get(v, 0) * n_out.get(v, 0))
        gain = n_in.get(best, 0) * n_out.get(best, 0)
        cuts.add(best)
        rest, n_out, n_in = closure_without(succ, order, cuts)
        touching = sum(1 for s, o, d, dv in rows if s in cuts or o in cuts)
        if k in (1, 2, 4, 8, 16, 32):
            per_obj = sorted(len(into[o] & cuts) for o in into if o not in cuts)
            steps.append(dict(cuts=k, rows_kept=rest + touching, share_kept=round((rest + touching) / total, 4),
                              last_cut=cls(best), last_cut_in_x_out=gain,
                              cuts_per_object=dict(median=per_obj[len(per_obj) // 2], p99=per_obj[int(len(per_obj) * 0.99)],
                                                   max=per_obj[-1], objects_with_a_cut=sum(1 for c in per_obj if c))))
    print(json.dumps(dict(rows=total, direct_rows=sum(1 for r in rows if r[2]), processor_written_rows=n_der,
                          share_processor_written=round(n_der / total, 4), nodes=len(node),
                          rows_by_object_class=dict(by_obj.most_common()), bytes=sizes, outbox_rows=outbox, cut_steps=steps), indent=1))


if sys.argv[1] == 'build':
    build(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5], {k: float(v) for k, v in (x.split('=') for x in sys.argv[6:])})
else:
    cut(sys.argv[2])
