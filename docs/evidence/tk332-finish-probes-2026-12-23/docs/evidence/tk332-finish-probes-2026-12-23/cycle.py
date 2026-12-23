"""Scratch probe: admission's cycle question answered set-at-a-time from stored rows + schema templates,
against SetEngine._would_cycle (asked through add_tuple's own outcome)."""
import random, sys, time, warnings
warnings.simplefilter('ignore')
import tests.test_bitmap_evaluator as T
from tests.test_hypothesis import _op_pool, _rec_schema, _sweep_schema_asts
from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from zanzibar.schema import (AdmissionRejected, CyclicDerivedDependency, UnsupportedByGraphIndex, unparse_schema_ast,
    Entity, RelationalTriple, norm_pred, Direct, Union, Intersection, Exclusion)
from zanzibar.setengine import ALL_SETOPS
STAR = -1; BREAK = set(sys.argv[2:])
def directs(e):
    if isinstance(e, Direct): yield e
    elif isinstance(e, (Union, Intersection)):
        for c in e.children: yield from directs(c)
    elif isinstance(e, Exclusion): yield from directs(e.base); yield from directs(e.subtract)
class Topo:
    """family (obj_type, relation, subj_type, subj_pred, star subject?) -> [(from_pred, to_rel)]"""
    def __init__(s, ast, rs):
        s.rs, s.info, s.tpl = rs, rs.schema_info, {}
        for (ot, rel), e in ast.items():
            for d in directs(e):
                for r in d.restrictions:
                    k = (ot, rel, r.type, r.predicate, r.wildcard)
                    s.tpl[k] = s.pairs(k)
        s.next = {}       # static shape graph; a bridged shape needs no edge of its own (same shape)
        for (ot, rel, st, sp, w), ps in s.tpl.items():
            for f, to in ps: s.next.setdefault((st, f), set()).add((ot, to))
    def pairs(s, k):
        ot, rel, st, sp, w = k
        tr = RelationalTriple(subject=Entity(st, '*' if w else 'x'), relation=rel, object=Entity(ot, 'y'),
                              subject_predicate=Ellipsis if sp == '...' else sp)
        out = set()
        for d in s.rs.apply(tr):
            assert d.subject == tr.subject and d.object == tr.object     # rewrites keep both entities
            out.add((norm_pred(d.subject_predicate), d.relation))
        return sorted(out)
    def reach(s, a):
        seen, st = set(), [a]
        while st:
            x = st.pop()
            if x not in seen: seen.add(x); st += s.next.get(x, ())
        return seen
stat = dict(static=0, walked=0, cyc=0, adds=0, rounds=0, refused_schemas=0)
def would_cycle(store, topo, raw):
    sp, st, sn, rel, ot, on = raw
    w = sn == '*'; ps = topo.tpl[(ot, rel, st, sp, w)]
    inb, outb = topo.info.bridged_in_shapes, topo.info.bridged_out_shapes
    if w and sp != '...' and (st, sp) == (ot, rel): return True
    for f, to in ps:
        if w and f != '...' and (st, f) == (ot, to) and (st, f) in topo.info.subject_wildcard_shapes: return True
        if (st, sn, f) == (ot, on, to): return True
    so = STAR if w else store.ordinal(st, sn); oo = STAR if on == '*' else store.ordinal(ot, on)
    walked = False
    for f, to in ps:
        if (st, f) not in topo.reach((ot, to)): stat['static'] += 1; continue
        walked = True
        # forward from v=(ot,on,to) to u=(st,sn,f). Node sets: shape -> concrete ordinals, 'any' and 'all' star nodes
        keep = {x for x in topo.reach((ot, to)) if (st, f) in topo.reach(x)}
        N = lambda t, n, o: o if o is not None else ('new', t, n)
        seen, front = set(), {(ot, to, 'all' if on == '*' else N(ot, on, oo))}
        dst = (st, f, 'any' if w else N(st, sn, so))
        tent = [((st, a, 'any' if w else N(st, sn, so)), (ot, b, 'all' if on == '*' else N(ot, on, oo))) for a, b in ps]
        while front:
            stat['rounds'] += 1
            if dst in front: return True
            seen |= front; nxt = set()
            by = {}
            for (t, p, x) in front:
                nxt |= {b for a, b in tent if a == (t, p, x)}
                if x == 'all':
                    if (t, p) in outb:
                        nxt |= {(t, p, o) for o in store.population(t)} | {c for e in tent for c in e if c[:2] == (t, p) and c[2] not in ('any', 'all')}
                        if (t, p) in topo.info.crossable_shapes and 'cross' not in BREAK: nxt.add((t, p, 'any'))
                    continue
                if x != 'any' and (t, p) in inb and 'inb' not in BREAK: nxt.add((t, p, 'any'))
                by.setdefault((t, p), set()).add(STAR if x == 'any' else x)
            for (t, p), xs in by.items():
                for (ot2, r2, st2, sp2, w2), ps2 in topo.tpl.items():
                    if st2 != t: continue
                    tos = [b for a, b in ps2 if a == p and (ot2, b) in keep]
                    ords = [x for x in xs if isinstance(x, int) and (x == STAR) == w2]
                    if not tos or not ords: continue
                    for row in store.subj_rows(ot2, r2, st2, sp2, ords).values():
                        for b in tos:
                            nxt |= {(ot2, b, o) for o in row.bitmap}
                            if row.star: nxt.add((ot2, b, 'all'))
            front = nxt - seen
    stat['walked'] += walked
    return False
def drive(schema, pool, rng, ops, ctx, owc=frozenset(), n=30):
    try: ses, eng = T._open(schema, ops, owc)
    except (UnsupportedByGraphIndex, CyclicDerivedDependency, ValueError): stat['refused_schemas'] += 1; return
    se = eng.set_engine; topo = Topo(se.ast, se._ruleset)
    for raw in [rng.choice(pool) for _ in range(n)]:
        if se._tuple_present(*raw): 
            if rng.random() < .5: eng.remove(*raw)
            continue
        try: added, why = eng.add(*raw), ''
        except AdmissionRejected as e: added, why = False, str(e)
        if not added and 'cycle' not in why: continue         # another refusal
        stat['adds'] += 1; stat['cyc'] += not added
        if added: eng.remove(*raw)                            # ask against the state before the write
        got = would_cycle(eng.store, topo, raw)
        if added: eng.add(*raw)
        if got != (not added): print('WRONG', ctx, raw, got, why); print(schema); sys.exit(1)
    ses.close()
t0 = time.time(); rng = random.Random(5); i = 0
asts = list(_sweep_schema_asts(n=60, seeds=(501, 502, 503))); cfgs = rng.sample(list(enumerate_configs(3)), 400)
NEST = """type user
type group
  relations
    define member: [user, group#member, group:*#member]
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user, group#member] or viewer from parent
type org
  relations
    define member: [user, group#member, org#member]
"""
ent = {'user': 'u', 'group': 'g', 'folder': 'f', 'org': 'o'}
NP = [(p, t, f'{ent[t]}{k}' if k else '*', r, o, f'{ent[o]}{j}') for (p, t, r, o, star) in [('member','group','member','group',1),
      ('...','folder','parent','folder',1), ('member','org','member','org',0), ('member','group','viewer','folder',0), ('member','group','member','org',0)]
      for k in range(0 if star else 1, 6) for j in range(1, 6)]
OW = "type user\ntype folder\n  relations\n    define parent: [folder, folder:*]\n    define viewer: [user, folder#viewer] or viewer from parent\ntype doc\n  relations\n    define in: [folder]\n    define viewer: viewer from in\n"
OP = [r for r in NP if r[4] == 'folder' and r[1] == 'folder'] + [('...','folder','f%d'%k,'parent','folder','*') for k in range(1,6)] + [('viewer','folder','f%d'%k,'viewer','folder',j) for k in range(1,6) for j in ('*','f1','f2','f3')]
from tests.test_wildcard_property import _crossable_raw_tuples, CROSSABLE_WC, OBJECT_WC, _candidate_raw_tuples
from pathlib import Path
from tests.test_lookup_oracle import OWC_STAR_TTU_SHAPES, _owc_star_ttu_pool
from tests.test_reg_tk69_entity_crossing import *
FS = lambda f: (Path(T.__file__).parent/'fga_schemas'/f).read_text()
FX = [('owc_star_ttu.fga', _crossable_raw_tuples(), CROSSABLE_WC), ('owc_star_ttu.fga', _owc_star_ttu_pool(), OWC_STAR_TTU_SHAPES), ('wildcards.fga', _candidate_raw_tuples(), OBJECT_WC)]
while time.time() - t0 < float(sys.argv[1]):
    ops = ALL_SETOPS[i % 2]; k = i % 5
    if k == 0: a = asts[(i // 5) % len(asts)]; drive(unparse_schema_ast(a), _op_pool(a), rng, ops, f's{i}')
    elif k == 1:
        rs = _rec_schema(rng.choice(('and','inner')), *[rng.random() < .5 for _ in range(5)]); drive(rs.text, sorted(set(rs.pool)), rng, ops, f'r{i}')
    elif k == 2 and i % 10 == 2:
        import tests.test_reg_tk69_entity_crossing as X
        drive(X.SCHEMA, [X.A, X.B, X.C, X.D, X.E, ('viewer','doc','d2','member','group','g'), ('...','folder','f1','parent','doc','d2'), ('member','group','g','viewer','folder','f1')], rng, ops, f'x{i}', X.OBJ_WC, n=14)
        TM = "type user\ntype team\n  relations\n    define member: [user, group:*#member, group#member]\ntype group\n  relations\n    define member: [user, team#member]\n"
        drive(TM, [('member','group',g,'member','team',t) for g in ('*','g1','g2') for t in ('t1','t2')] + [('member','team',t,'member','group',g) for g in ('g1','g2','g3') for t in ('t1','t2')], rng, ops, f't{i}', n=14)
    elif k == 2: drive(NEST, NP, rng, ops, f'n{i}')
    elif k == 3: drive(FS(FX[i//5%3][0]), FX[i//5%3][1], rng, ops, f'o{i}', FX[i//5%3][2], n=40)
    else:
        a, owc = witness(cfgs[(i // 5) % 400]); p = swarm_op_pool(a); p = sorted(set(p) | {r[:5]+('*',) for r in p if (r[4], r[3]) in owc})
        drive(unparse_schema_ast(a), p, rng, ops, f'w{i}', owc)
    i += 1
print('OK', stat, 'cases', i)
