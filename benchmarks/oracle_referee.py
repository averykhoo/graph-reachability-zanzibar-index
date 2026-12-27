"""The independent oracle judges the answers in full-size records (TK-362).

    python -m benchmarks.oracle_referee <records.jsonl> [--out <verdicts.jsonl>]

It rebuilds each record's world from its options (once per world), cuts out the tuples a question can read and asks
``tests/oracle.py``. A slice is found by walking the schema, EVERY arm of every operator, and never by a list per site:
a slice without a subtracting row would pass an engine's wrong ALLOW. The generator and ``write_plan`` give the input;
only the oracle judges. Exit: 0 all refereed answers right, 1 a wrong one, 2 nothing was refereed.
What it covers and what it does not: docs/tk362-oracle-referee-2026-12-27.md.
"""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from collections import Counter
from pathlib import Path

from tests import oracle

RIGHT, ALLOW, DENY, NOT = 'right', 'WRONG ALLOW', 'WRONG DENY', 'not refereed'
#: The options a world depends on, as ``full_scale.make_world`` reads them.
WORLD_OPTIONS = ('world', 'profile', 'scale', 'seed', 'group_depth', 'users', 'restricted_share', 'overlap', 'issue_mult')
#: Reads whose record is a digest of the whole answer; their names are judged only through ``sampled`` lines.
LOOKUPS = ('who can see Y', 'what can X see')


class NotRefereed(Exception):
    """Why the oracle cannot be asked about a slice of this question."""


def by_object(tuples) -> tuple[dict, int]:
    """``({(object type, object name): [raw tuple]}, how many)`` of a stream of raw tuples, read once."""
    index: dict = {}
    n = 0
    intern = sys.intern
    was = gc.isenabled()
    gc.disable()                # millions of small objects and no cycle among them
    try:
        for t in tuples:
            t = tuple(map(intern, t))
            index.setdefault((t[4], t[5]), []).append(t)
            n += 1
    finally:
        if was:
            gc.enable()
    return index, n


class Slicer:
    """The tuples a question on ``(type, name, relation)`` can read, in the world ``index`` with ``ops`` applied."""

    def __init__(self, schema: str, index: dict, ops: tuple = ()):
        self.schema, self.index = schema, index
        self.ast = oracle.parse_schema_ast(schema)
        self.added: dict = {}           # object -> {raw}; an ``op`` of a write
        self.removed: set = set()
        for op, raw in ops:
            raw = tuple(raw)
            key = (raw[4], raw[5])
            if op == 'add':
                self.removed.discard(raw)
                self.added.setdefault(key, {})[raw] = None
            else:
                self.added.get(key, {}).pop(raw, None)
                self.removed.add(raw)

    def rows(self, o_type: str, o_name: str, relation: str):
        """The tuples of one relation on one object, the object wildcard's among them."""
        for name in (o_name,) if o_name == '*' else (o_name, '*'):
            key = (o_type, name)
            for t in (*self.index.get(key, ()), *self.added.get(key, ())):
                if t[3] == relation and t not in self.removed:
                    yield t

    def arms(self, expr) -> tuple:
        """Every operand of an operator: what is subtracted or intersected is read as much as what is added."""
        if isinstance(expr, (oracle.OUnion, oracle.OIntersection)):
            return expr.children
        if isinstance(expr, oracle.OExclusion):
            return expr.base, expr.subtract
        return ()

    def slice(self, o_type: str, o_name: str, relation: str) -> list:
        out: dict = {}
        todo = [(o_type, o_name, relation)]
        seen = set(todo)

        def visit(*node) -> None:
            if node not in seen:
                seen.add(node)
                todo.append(node)

        def star(t) -> None:
            # The oracle reads a ``T:*#p`` grant or a ``T:*`` parent by going through every T it has seen, and a
            # slice has seen only some of them.
            raise NotRefereed(f'a tuple needs every instance of a type: {" ".join(t)}')

        while todo:
            typ, name, rel = todo.pop()
            exprs = [self.ast.get((typ, rel))]
            while exprs:
                expr = exprs.pop()
                if expr is None:
                    continue
                exprs.extend(self.arms(expr))
                if isinstance(expr, oracle.ODirect):
                    for t in self.rows(typ, name, rel):
                        out[t] = None
                        if t[0] != '...':
                            if t[2] == '*':
                                star(t)
                            visit(t[1], t[2], t[0])
                elif isinstance(expr, oracle.OComputed):
                    visit(typ, name, expr.relation)
                elif isinstance(expr, oracle.OTTU):
                    for t in self.rows(typ, name, expr.tupleset_rel):
                        out[t] = None
                        if t[2] == '*':
                            star(t)
                        visit(t[1], t[2], expr.target_rel)
        return list(out)


class Judge:
    """``tests/oracle.py`` over the slice of each question. A slice does not depend on the subject."""

    def __init__(self, slicer: Slicer):
        self.slicer = slicer
        self.oracle = oracle.Oracle(slicer.schema, [])
        self.last: tuple = (None, None)
        self.known: dict = {}
        self.largest = 0

    def check(self, question: tuple) -> bool:
        if question not in self.known:
            _, _, _, relation, o_type, o_name = question
            node = (o_type, o_name, relation)
            if self.last[0] != node:
                rows = [oracle.OracleTuple(*t) for t in self.slicer.slice(*node)]
                self.last = (node, rows)
                self.largest = max(self.largest, len(rows))
            self.oracle.tuples = self.last[1]
            self.known[question] = self.oracle.check(*question)
        return self.known[question]


# ---------------------------------------------------------------------------
# What a record claims
# ---------------------------------------------------------------------------

def claims(recs: list, plans: list | None) -> tuple[list, list]:
    """``(claims, skipped)`` of one run's records. A claim is ``(source, question, recorded answer, ops)``; ``ops`` is
    the write under which the answer was given. ``skipped``: ``(source, what, why)`` of answers that cannot be judged."""
    out: list = []
    skipped: list = []
    sampled: set = set()                # (source, name) of the lookups that have a sample
    for r in recs:
        if r['phase'] == 'sampled':
            ask = r['ask']
            name = next(x for x in ask[2::3] if x is not None)      # the subject's name, or the object's
            hole = ask.index(None)
            if r['said']:
                sampled.add((r['op'], name))
            for other, said in r['said'].items():
                out.append((r['op'], (*ask[:hole], other, *ask[hole + 1:]), bool(said), ()))
    writes: dict = {}                   # kind -> {rep: bits}
    for r in recs:
        if r['phase'] not in ('op', 'so_far'):
            continue
        op = r['op']
        if op.startswith('check'):
            for name, said in (r.get('answers') or {}).items():
                out.append(('check', tuple(name.split(' ')), bool(said), ()))
        elif op.startswith('insert: '):
            writes.setdefault(r['kind'], {}).update(r.get('answers') or {})
        elif op.startswith(('expand', *LOOKUPS)):
            read = next(x for x in ('expand', 'who can see Y', 'what can X see, group, can_view',
                                    'what can X see, group', 'what can X see') if op.startswith(x))
            for name in r.get('answers') or {}:
                if read == 'expand':
                    skipped.append(('expand', name, 'the record holds a digest of the answer only'))
                elif (read, name) not in sampled:
                    skipped.append((read, name, 'the record holds no sample of the names of the answer'))
        for name, said in (r.get('refusals') or {}).items():
            skipped.append((op.split(',')[0], name, f'the engine refused: {said}'))
    for kind, reps in writes.items():
        plan = next((p for p in plans or [] if p['kind'] == kind), None)
        for i, bits in reps.items():
            rep = plan and int(i) < len(plan['reps']) and plan['reps'][int(i)]
            if not rep or len(bits) != 2 * len(rep['probes']):
                skipped.append(('write', f'{kind} {i}', 'the write plan cannot be rebuilt as the cell made it'))
                continue
            n = len(rep['probes'])
            for after, ops in enumerate(((), tuple((op, tuple(t)) for op, t in rep['ops']))):
                for q, bit in zip(rep['probes'], bits[after * n:(after + 1) * n], strict=True):
                    out.append(('write, after' if after else 'write, before', tuple(q), bit == '1', ops))
    # ``check, caught up first`` asks the same again; a claim is judged once.
    return list(dict.fromkeys(out)), list(dict.fromkeys(skipped))


def judge(schema: str, index: dict, made: list, known: dict | None = None) -> list:
    """``[(verdict, source, question, recorded, why)]``. ``known``: judges to share among runs of one world, by write."""
    known = {} if known is None else known
    out = []
    for source, question, said, ops in sorted(made, key=lambda c: (c[3], c[1][3:], c[1][:3], c[0])):
        if ops not in known:
            known[ops] = Judge(Slicer(schema, index, ops))
        try:
            truth = known[ops].check(question)
        except NotRefereed as why:
            out.append((NOT, source, question, said, str(why)))
            continue
        out.append((RIGHT if truth == said else ALLOW if said else DENY, source, question, said, ''))
    return out


# ---------------------------------------------------------------------------
# A record file
# ---------------------------------------------------------------------------

class Worlds:
    """Each world of a record file is generated once, streamed, and kept by object."""

    def __init__(self):
        self.made: dict = {}
        self.generated = 0

    def get(self, options: dict) -> tuple:
        """``(world, index, tuples, seconds)``."""
        from benchmarks import atlassian_scale_gen as gen
        from benchmarks.full_scale import make_world
        key = json.dumps([options.get(x) for x in WORLD_OPTIONS])
        if key not in self.made:
            self.made.clear()           # one world at a time in memory
            t0 = time.perf_counter()
            w = make_world(argparse.Namespace(**options))
            index, n = by_object(gen.generate(w))
            self.generated += 1
            self.made[key] = (w, index, n, round(time.perf_counter() - t0, 1), {})
        return self.made[key][:4]

    def judges(self, options: dict) -> dict:
        return self.made[json.dumps([options.get(x) for x in WORLD_OPTIONS])][4]


def referee(recs: list, worlds: Worlds) -> dict:
    """One run of one cell. ``verdicts`` as ``judge`` gives them; an answer that cannot be judged is NOT among them as right."""
    from benchmarks import atlassian_scale_gen as gen
    from benchmarks.full_scale import write_plan
    start = next((r for r in recs if r['phase'] == 'start'), None)
    seed = next((r for r in recs if r['phase'] == 'seed'), None)
    if start is None or seed is None:
        return dict(why='the run has no start or no seed record, so its world is not known', verdicts=[])
    a = start['options']
    w, index, n, seconds = worlds.get(a)
    if (n, w.counts) != (seed['tuples'], seed['counts']):
        return dict(why=f'the world rebuilt here is not the one of the record: {n} tuples, recorded {seed["tuples"]}', verdicts=[])
    plans = write_plan(w, a['write_reps'], a['wide_reps'], a['seed'])
    made, skipped = claims(recs, plans)
    t0 = time.perf_counter()
    judges = worlds.judges(a)
    verdicts = judge(gen.schema_text(a['world']), index, made, judges)
    verdicts += [(NOT, source, (what,), None, why) for source, what, why in skipped]
    return dict(why=None, verdicts=verdicts, tuples=n, world_s=seconds, judge_s=round(time.perf_counter() - t0, 1),
                largest_slice=max((j.largest for j in judges.values()), default=0), ended=any(r['phase'] == 'done' for r in recs))


def runs_in(path: Path) -> dict:
    """``{run: records}``. A line cut short is left out, as ``full_scale.read_records`` does."""
    from benchmarks.full_scale import read_records
    runs: dict = {}
    for r in read_records(path):
        runs.setdefault(r['run'], []).append(r)
    return runs


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('records', type=Path)
    p.add_argument('--out', type=Path, help='one JSON line per wrong or unrefereed answer, and one per run')
    a = p.parse_args(argv)
    worlds, totals, lines = Worlds(), Counter(), []
    for run, recs in runs_in(a.records).items():
        head = recs[0]
        cell = ' '.join(str(head.get(k)) for k in ('world', 'profile', 'scale', 'engine', 'db') if head.get(k) is not None)
        got = referee(recs, worlds)
        if got['why']:
            print(f'run {run} ({cell}): NOT REFEREED: {got["why"]}')
            totals[NOT] += 1
            lines.append(dict(run=run, cell=cell, why=got['why']))
            continue
        count = Counter((source, v) for v, source, *_ in got['verdicts'])
        print(f'run {run} ({cell}){"" if got["ended"] else ", which did not end"}: {got["tuples"]} tuples in {got["world_s"]} s, '
              f'judged in {got["judge_s"]} s, largest slice {got["largest_slice"]}')
        for source in sorted({s for s, _ in count}):
            print(f'  {source}: ' + ', '.join(f'{count[source, v]} {v}' for v in (RIGHT, ALLOW, DENY, NOT) if count[source, v]))
        for v, source, question, said, why in got['verdicts']:
            totals[v] += 1
            if v != RIGHT:
                lines.append(dict(run=run, cell=cell, verdict=v, source=source, question=question, recorded=said, why=why))
        for v, source, question, *_ in [x for x in got['verdicts'] if x[0] in (ALLOW, DENY)][:20]:
            print(f'  {v}: {source}: {" ".join(question)}')
        for (source, why), k in Counter((x[1], x[4]) for x in got['verdicts'] if x[0] == NOT).items():
            print(f'  not refereed, {k}: {source}: {why[:150]}')
        lines.append(dict(run=run, cell=cell, counts={f'{s}: {v}': k for (s, v), k in count.items()}))
    if a.out:
        a.out.write_text(''.join(json.dumps(x) + '\n' for x in lines))
    print('total: ' + ', '.join(f'{totals[v]} {v}' for v in (RIGHT, ALLOW, DENY, NOT)))
    return 1 if totals[ALLOW] or totals[DENY] else 0 if totals[RIGHT] else 2


if __name__ == '__main__':
    sys.exit(main())
