"""Sites, extra build, reads and writes of the prototype against the product code.

    python measure.py build jira|confluence F DB [deep=N] [dense=N]
    python measure.py fill DB            # the extra build step (cross shapes only)
    python measure.py reads DB [loop]    # loop: also run today's group lookup, whole
    python measure.py writes DB
STEP1=1 in the environment: build step 1 alone (reads only) instead of the full prototype.

PYTHONPATH: the worktree, its src, and this directory."""
import json
import os
import sys
import time
import warnings
from itertools import chain

from sqlalchemy import event, text
from sqlmodel import Session, select

from benchmarks import atlassian_scale_bench as base
from benchmarks import atlassian_scale_gen as gen
from zanzibar.graphindex.models import Node, Residue, ResidueRef
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor, _EvalContext
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.schema.parser import parse_schema_ast
from zanzibar.store import build_index
from zanzibar.store.schema_io import load_schema, open_graph_index

import proto as P
from shapes import Analysis

warnings.filterwarnings('ignore')
STORE = 's'


def deep_and_dense(deep, dense):
    """A page chain ``deep`` long and ``dense`` pages that are all parents of each other."""
    O = 'org1'
    yield ('...', 'organization', O, 'organization', 'space', 'XS')
    yield ('member', 'group', 'g0', 'perm_view', 'space', 'XS')
    yield ('member', 'group', 'g0', 'member', 'organization', O)       # g0 is licensed
    yield ('member', 'organization', O, 'perm_view', 'space', 'XS')
    pages = [f'DEEP{i}' for i in range(deep)] + [f'DENSE{i}' for i in range(dense)]
    for p in pages:
        yield ('...', 'space', 'XS', 'home_space', 'page', p)
        yield ('...', 'user', '*', 'view_open', 'page', p)
        yield ('...', 'user', '*', 'edit_open', 'page', p)
        yield ('member', 'group', 'g0', 'restricted_viewer', 'page', p)
    for first in ('DEEP0', 'DENSE0'):
        yield ('...', 'space', 'XS', 'space', 'page', first)
    for i in range(1, deep):
        yield ('...', 'page', f'DEEP{i - 1}', 'parent', 'page', f'DEEP{i}')
    for i in range(dense):
        for j in range(dense):
            if i != j:
                yield ('...', 'page', f'DENSE{i}', 'parent', 'page', f'DENSE{j}')


def build(world_name, f, db, deep=0, dense=0):
    if os.path.exists(db):
        os.remove(db)
    world = gen.make_world(world_name, f)
    eng = base.make_engine(__import__('pathlib').Path(db), False)
    extra = deep_and_dense(deep, dense) if deep or dense else ()
    n = base.seed(eng, STORE, gen.schema_text(world_name), chain(gen.generate(world), extra))
    t = time.time()
    with Session(eng) as s:
        build_index(s, STORE)
        s.commit()
    with eng.connect() as c:
        c.execute(text('analyze'))
        c.commit()
    print(json.dumps(dict(world=world_name, f=f, tuples=n, build_s=round(time.time() - t, 1),
                          db_mb=round(os.path.getsize(db) / 2**20, 1))))


class Site:
    def __init__(self, db):
        self.db = db
        self.eng = base.make_engine(__import__('pathlib').Path(db), False)
        self.statements = 0

        @event.listens_for(self.eng, 'before_cursor_execute')
        def count(*_):
            self.statements += 1

        self.session = Session(self.eng)
        self.widx, self.ruleset = open_graph_index(self.session, STORE)
        self.schema, _ = load_schema(self.session, STORE)
        self.analysis = Analysis(parse_schema_ast(self.schema))
        self.compiled = self.ruleset.compiled
        self.proc = DeltaProcessor(self.widx, self.compiled)
        info = self.ruleset.schema_info
        step1 = os.environ.get('STEP1') == '1'
        kind = P.Step1Wildcard if step1 else P.ProtoWildcard
        self.proto = kind(self.widx.idx, info).configure(self.analysis)
        self.pproc = (DeltaProcessor if step1 else P.ProtoProcessor)(self.proto, self.compiled)

    def names(self, type_):
        return sorted({n for n in self.session.exec(select(Node.name).where(Node.store_id == STORE)
                       .where(Node.type == type_).where(Node.wildcard == '')).all()})

    def timed(self, fn):
        before, t = self.statements, time.perf_counter()
        out = fn()
        return out, round((time.perf_counter() - t) * 1000, 1), self.statements - before

    def keys(self, widx, res):
        nodes = widx.idx._load_nodes(res.node_ids)
        return {(n.type, n.name, n.predicate) for n in nodes.values()
                if n.wildcard == ''} | res.implicit_keys

    def org(self):
        return 'J' if 'ticket' in {t for t, _ in self.analysis.ast} else 'org1'


def fill(db):
    """Give the built index the stored answers of the cross shapes, key by key, lowest
    stratum first. An upper bound: a builder would evaluate these in memory."""
    site = Site(db)
    proto, proc = site.proto, site.pproc
    size0 = os.path.getsize(db)
    refs0 = len(site.session.exec(select(ResidueRef.id)).all())
    res0 = len(site.session.exec(select(Residue.id)).all())
    keys = []
    for shape in sorted(proto.cross):
        for t, rel in sorted(proto.moved[shape]):
            if (t, rel) in site.compiled.tainted:
                keys += [(t, rel, n) for n in site.names(t)]
    keys = sorted(set(keys), key=lambda k: (site.compiled.plans[k[0], k[1]].stratum, k))
    wm = outbox_watermark(site.session, STORE)

    def run():
        for i in range(0, len(keys), 100):
            with proc.idx._write_call(), proc._stored_cache_scope():
                for k in keys[i:i + 100]:
                    proc._reconcile(*k)
        proc.run_cascade(wm)
        site.session.commit()
    _, ms, stmts = site.timed(run)
    refs1 = len(site.session.exec(select(ResidueRef.id)).all())
    res1 = len(site.session.exec(select(Residue.id)).all())
    print(json.dumps(dict(cross=sorted(map(list, proto.cross)), keys=len(keys), seconds=round(ms / 1000, 2),
                          ms_per_key=round(ms / max(1, len(keys)), 2), statements=stmts,
                          residue_rows_added=res1 - res0, residue_ref_rows_added=refs1 - refs0,
                          db_bytes_grown=os.path.getsize(db) - size0)))


def reads(db, loop=False):
    site = Site(db)
    w, p = site.widx, site.proto
    org = site.org()
    users, groups = site.names('user'), site.names('group')
    jira = org == 'J'
    otype, view = ('ticket', 'can_view') if jira else ('page', 'can_view')
    objects = site.names(otype)

    def reach(g):
        n = w._get_concrete('member', 'group', g)
        return 0 if n is None else len(w.idx.lookup_reachable(n.id))
    big = max(groups, key=reach)
    subjects = [('person', ('...', 'user', users[1])), ('group', ('member', 'group', big)),
                ('org', ('member', 'organization', org)), ('nobody', ('member', 'group', 'zz999'))]
    derived_keys = sum(len(site.names(t)) for t, _ in site.compiled.plans)
    out = dict(db=db, objects=len(objects), derived_keys=derived_keys, big_group=big, lookups={}, checks={},
               reverse={})
    p.check('member', 'group', big, view, otype, objects[0])          # warm
    w.check('member', 'group', big, view, otype, objects[0])
    for label, s in subjects:
        row = {}
        for side, x in (('proto', p), ('today', w)):
            if side == 'today' and s[0] != '...' and not loop:
                continue
            res, ms, stmts = site.timed(lambda: x.lookup(*s))
            row[side] = dict(ms=ms, statements=stmts, answers=len(site.keys(x, res)))
            row[side + '_keys'] = site.keys(x, res)
            row[side + '_markers'] = set(res.markers)
        if 'today_keys' in row:
            row['same'] = (row['today_keys'] == row['proto_keys']
                           and row['today_markers'] == row['proto_markers'])
        for k in list(row):
            if k.endswith(('_keys', '_markers')):
                del row[k]
        out['lookups'][label] = row
    # checks of the big group, and of a person, on an ordinary object and on deep pages
    targets = [objects[0]] + [f'DEEP{d}' for d in (0, 9, 99, 999) if f'DEEP{d}' in objects]
    targets += [o for o in ('DENSE0', 'DENSE5') if o in objects]
    for o in targets:
        row = {}
        for side, x in (('proto', p), ('today', w)):
            listed = 'g0' if o.startswith(('DEEP', 'DENSE')) else big
            for who, s in (('group', ('member', 'group', listed)), ('person', ('...', 'user', users[1]))):
                if side == 'today' and who == 'person':
                    continue
                if side == 'today' and o.startswith('DENSE') and len([n for n in objects if n.startswith('DENSE')]) > 7:
                    row[side + ' ' + who] = 'not run (seconds to minutes)'
                    continue
                try:
                    ans, ms, stmts = site.timed(lambda: x.check(*s, view, otype, o))
                    row[side + ' ' + who] = dict(answer=ans, ms=ms, statements=stmts)
                except RecursionError:
                    row[side + ' ' + who] = 'RecursionError'
                    site.session.rollback()
        out['checks'][o] = row
    for o in [objects[0]] + [x for x in ('DEEP99', 'DEEP999') if x in objects]:
        row = {}
        for side, x in (('proto', p), ('today', w)):
            try:
                res, ms, stmts = site.timed(lambda: x.lookup_reverse(view, otype, o))
                row[side] = dict(ms=ms, statements=stmts, answers=len(site.keys(x, res)))
                row[side + '_keys'] = (site.keys(x, res), set(res.markers),
                                       site.keys(x, type(res)(node_ids=res.excluded_node_ids))
                                       | res.implicit_excluded_keys)
            except RecursionError:
                row[side] = 'RecursionError'
                site.session.rollback()
        if 'today_keys' in row and 'proto_keys' in row:
            row['same'] = row['today_keys'] == row['proto_keys']
        row = {k: v for k, v in row.items() if not k.endswith('_keys')}
        out['reverse'][o] = row
    print(json.dumps(out))


def writes(db):
    """Each write through the product processor, then rolled back. For the cross shapes, the
    extra evaluations the stored answers would cost on the keys that write reconciled."""
    site = Site(db)
    proto = site.proto
    org = site.org()
    seen = []
    real = site.proc._evaluate_stratum
    site.proc._evaluate_stratum = lambda scopes: (seen.extend(scopes), real(scopes))[1]
    real_one = site.proc._solve_scc
    site.proc._solve_scc = lambda sid, sched: (seen.extend(sched), real_one(sid, sched))[1]
    users, groups = site.names('user'), site.names('group')
    if org == 'J':
        cases = [('small: a person joins a group', ('...', 'user', users[7], 'member', 'group', groups[1])),
                 ('wide: a group gets a project role', ('member', 'group', groups[2], 'role_developers', 'project', 'P0')),
                 ('wide: everyone may browse a scheme', ('member', 'organization', org, 'browse_grant', 'permission_scheme', 'S1'))]
    else:
        pages = site.names('page')
        cases = [('small: a page gets a viewer', ('...', 'user', users[7], 'restricted_viewer', 'page', pages[3])),
                 ('wide: a group gets a space', ('member', 'group', groups[2], 'perm_view', 'space', 'SP0')),
                 ('wide: everyone gets a space', ('member', 'organization', org, 'perm_view', 'space', 'SP1'))]
    out = []
    for label, raw in cases:
        seen.clear()

        def run():
            wm = outbox_watermark(site.session, STORE)
            sp = Ellipsis if raw[0] == '...' else raw[0]
            triple = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
            for d in site.ruleset.apply(triple):
                site.widx.add_tuple('...' if d.subject_predicate is Ellipsis else d.subject_predicate,
                                    d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
            site.proc.run_cascade(wm)
        _, ms, stmts = site.timed(run)
        keys = sorted(set(seen))
        extra = [(k, s) for s in sorted(proto.cross) for k in keys if (k[0], k[1]) in proto.moved[s]]

        def evaluate():
            for (t, rel, n), shape in extra:
                for name in site.names_cache[shape[0]]:
                    ctx = _EvalContext(site.pproc, t, n, reflexive=True)
                    site.compiled.plans[t, rel].check_fn(ctx, (shape[1], shape[0], name))
        site.names_cache = {s[0]: site.names(s[0]) for s in proto.cross}
        _, extra_ms, extra_stmts = site.timed(evaluate)
        out.append(dict(write=label, ms=ms, statements=stmts, keys=len(keys), extra_evaluations=len(extra),
                        extra_ms=extra_ms if extra else 0, extra_statements=extra_stmts if extra else 0))
        site.session.rollback()
    print(json.dumps(dict(db=db, cross=sorted(map(list, proto.cross)), writes=out)))


if __name__ == '__main__':
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == 'build':
        kw = {a.split('=')[0]: int(a.split('=')[1]) for a in args[3:]}
        build(args[0], float(args[1]), args[2], **kw)
    elif cmd == 'fill':
        fill(args[0])
    elif cmd == 'reads':
        reads(args[0], 'loop' in args)
    else:
        writes(args[0])
