"""compiled_read.py WORLD BASE [pgdb]: one compiled SELECT that fetches everything the evaluation of one group of relations needs, for a few objects
and one person, against the reads of the cascade (step3.prefetch + the evaluation context), on the same objects. Same facts? How much CPU?"""
import os, sys, random, time, json; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import bench, step3, fuse, mapbatch
from collections import defaultdict; from sqlalchemy import text, event
world, base, *pg = sys.argv[1:]; step3.install('RpMAG'); mapbatch.install(); fuse.install(); r = bench.rules()
w, sess, eng = bench.probe.shipped_writer(bench.PG + pg[0] if pg else __import__('pathlib').Path(base), r); proc = w.proc if hasattr(w, 'proc') else w.processor
C = r.compiled; G, LV = fuse.groups(C)
def compile_read(t, rels, no, np):
    """The statement for the group ``rels`` of type ``t``, ``no`` objects and ``np`` people: tables of the plan as VALUES, one join each."""
    far, near = set(), {(x,) for x in rels}
    for rel in rels:
        p = C.plans[t, rel]
        for spec, n in zip(p.leaves, p.leaf_nodes):
            if spec.kind == 'derived-ttu': far |= {(n.tupleset_rel, pt, n.target_rel) for pt in n.parent_types}
            elif spec.kind == 'derived-computed': near.add((n.relation,))
            else: near.add((n.predicate,))
    q = lambda rows: ','.join('(' + ','.join(f"'{x}'" for x in x_) + ')' for x_ in sorted(rows))
    stars = sorted({(b, a) for a, b in proc.subject_shapes})
    return f"""with want(obj) as (values {','.join(f'(:o{i})' for i in range(no))}), who(p, t, n, w) as (values {','.join([f"('...', cast(:pt{i} as varchar), cast(:pn{i} as varchar), '')" for i in range(np)] + [f"('{p}','{t_}','*','any')" for p, t_ in stars])}),
 far(ts, pt, tgt) as (values {q(far)}), near(rel) as (values {q(near)}),
 people as (select a.id, who.n as name from who join zanzibar_node a on a.store_id='gidx' and a.predicate=who.p and a.type=who.t and a.name=who.n and a.wildcard=who.w),
 par as (select distinct want.obj, far.ts, s.type, s.name from want cross join (select distinct ts from far) far join zanzibar_node o on o.store_id='gidx' and o.predicate=far.ts and o.type='{t}' and o.name=want.obj and o.wildcard=''
   join zanzibar_edge e on e.store_id='gidx' and e.object_id=o.id and e.direct_edge_count>0 join zanzibar_node s on s.id=e.subject_id and s.predicate='...' and s.wildcard=''),
 op as (select par.obj, par.type, par.name, far.tgt as rel from par join far on far.ts=par.ts and far.pt=par.type union select want.obj, '{t}', want.obj, near.rel from want cross join near)
 select op.type, op.name, op.rel, n.id, r.stars, r.neg, people.name, e.direct_edge_count from op
  join zanzibar_node n on n.store_id='gidx' and n.predicate=op.rel and n.type=op.type and n.name=op.name and n.wildcard=''
  left join zanzibar_residue r on r.store_id='gidx' and r.object_node_id=n.id
  left join zanzibar_edge e on e.store_id='gidx' and e.object_id=n.id and e.subject_id in (select id from people) left join people on people.id=e.subject_id"""
t = 'ticket'; g = G[t, 'can_view']; rels = sorted(k[1] for k in G if G[k] == g)
c = sess.connection(); names = [x[0] for x in c.execute(text("select name from zanzibar_node where store_id='gidx' and type='ticket' and predicate='can_view' and wildcard='' order by name"))]
users = [x[0] for x in c.execute(text("select name from zanzibar_node where store_id='gidx' and type='user' and predicate='...' and wildcard='' order by name"))]
rng = random.Random(1); picks = [(rng.sample(names, k), [rng.choice(users)]) for k in (1, 1, 1, 8, 8, 40) for _ in range(5)]
nst = [0]; event.listen(eng, 'before_cursor_execute', lambda *a: nst.__setitem__(0, nst[0] + 1)); tot = defaultdict(lambda: [0.] * 5)
from pathlib import Path
for objs, who in picks * 2:
    sess.rollback(); sess.expunge_all()
    s = compile_read(t, rels, len(objs), len(who)); par = {f'o{i}': x for i, x in enumerate(objs)} | {f'pt{i}': 'user' for i in range(len(who))} | {f'pn{i}': x for i, x in enumerate(who)}
    c = sess.connection(); nst[0] = 0; a = time.process_time(); rows = c.execute(text(s), par).fetchall(); a = time.process_time() - a; one = nst[0]
    fact = {(x[0], x[2], x[1], x[6]) for x in rows if x[6] is not None}
    sess.rollback(); sess.expunge_all(); nst[0] = 0; b = time.process_time()
    keys = {(t, rel, o): {('...', 'user', who[0])} for o in objs for rel in rels}
    with proc._residue_cache_scope(), proc._stored_cache_scope(), proc.idx._node_cache_scope():
        step3.prefetch(proc, sorted(keys), keys); nst1 = nst[0]
        old = set()
        for o in objs:
            ctx = fuse.Fused(proc, t, o, rels, {('...', 'user', who[0])})
            for rel in rels:
                for spec, n in zip(C.plans[t, rel].leaves, C.plans[t, rel].leaf_nodes):
                    ops = [(t, n.relation, o)] if spec.kind == 'derived-computed' else [(x, n.target_rel, y) for x, y in proc._expand_tupleset_parents(*proc._stored_tupleset_subjects(t, o, n.tupleset_rel, n.parent_types))]
                    for k in ops:
                        ids = proc.idx.resolve_node_ids([(k[1], k[0], k[2], ''), ('...', 'user', who[0], '')])
                        if len(ids) == 2 and proc.session.execute(text("select 1 from zanzibar_edge where store_id='gidx' and object_id=:o and subject_id=:s"), dict(o=ids[k[1], k[0], k[2], ''], s=ids['...', 'user', who[0], ''])).first(): old.add((*k, who[0]))
    b = time.process_time() - b
    mine = {x for x in fact if x[3] == who[0] and x[1] not in rels}; theirs = {x for x in old if x[1] not in rels}
    assert mine == theirs, (sorted(mine ^ theirs)[:5], objs, who)
    v = tot[len(objs)]; v[4] += len(mine); v[0] += 1; v[1] += a; v[2] += nst1; v[3] += len(rows)
for k, v in tot.items(): print(world, 'pg' if pg else 'sqlite', 'objects', k, 'runs', v[0], 'compiled: 1 statement', round(v[1] / v[0] * 1000, 2), 'ms client cpu, rows', v[3] / v[0], '| cascade prefetch statements', v[2] / v[0], '| same facts, person-operand pairs', v[4])
if pg:
    objs, who = picks[0]; s = compile_read(t, rels, 1, 1)
    for ex in range(2): pl = [x[0] for x in sess.connection().execute(text('explain (analyze, buffers) ' + s), dict(o0=objs[0], pt0='user', pn0=who[0]))]
    print(*[x for x in pl if 'Time' in x], sep='\n')
Path(os.path.dirname(os.path.abspath(__file__)) + '/compiled_read.sql').write_text(compile_read(t, rels, 1, 1))
