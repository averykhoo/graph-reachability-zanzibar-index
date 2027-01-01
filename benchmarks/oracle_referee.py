"""The independent oracle judges the answers in full-size records (TK-362).

    python -m benchmarks.oracle_referee <records.jsonl> [--out <verdicts.jsonl>]

It rebuilds each record's world from its options (once per world), cuts out the tuples a question can read and asks
``tests/oracle.py``. A slice is found by walking the schema, EVERY arm of every operator, and never by a list per site:
a slice without a subtracting row would pass an engine's wrong ALLOW. The generator and ``write_plan`` give the input;
only the oracle judges. Exit: 0 all refereed answers right and no evidence missing, 1 a wrong one or a check of the run
itself that failed, 2 nothing was refereed, or something the cell should have recorded is not there to judge (``gaps``), or
something other than a time limit stopped the run, 3 nothing wrong and nothing lost, but time limits cut a part of it.
What it covers and what it does not: docs/tk362-oracle-referee-2026-12-27.md.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import re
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
#: ``full_scale.ORGANIZATION``, asked in Confluence only: judged as ``LOOKUPS`` are, and no kind every cell answers.
ORGANIZATION = 'what can an organization see'
#: The record fields that name a cell (``full_scale.Cell``).
CELL = ('site', 'profile', 'scale', 'share', 'users', 'seed', 'engine', 'db')
#: Every cell answers each of these; a run in which one was never judged is not a pass.
KINDS = ('check', 'check, group', 'who can see Y', 'what can X see', 'what can X see, group', 'write, before', 'write, after')
#: ``{(engine, kind): why}``: an engine that refuses every question of a kind BY DESIGN. Its recorded refusals are then
#: no gap. Empty: all three engines answer all the kinds (docs/tk362-oracle-referee-2026-12-27.md).
BY_DESIGN: dict = {}
#: What decides which questions a cell asks: a later run replaces an earlier one only if it asked the same.
ASKED = (*WORLD_OPTIONS, 'checks', 'reverses', 'write_reps', 'wide_reps', 'graph_form')
#: How ``full_scale`` words a stop that is a time limit and nothing else.
BY_TIME = re.compile(r'cut at \S+ s\b|the time box of|a call took over|^time \(limit')
#: The stages whose records are judged; each ends with a ``wrote`` line that counts them.
STAGES = ('reads', 'writes')


class NotRefereed(Exception):
    """Why the oracle cannot be asked about a slice of this question."""


def by_object(tuples, sha=None) -> tuple[dict, int]:
    """``({(object type, object name): [raw tuple]}, how many)`` of a stream of raw tuples, read once. ``sha``: a
    hash that is fed as ``atlassian_scale_gen.tuples_sha`` feeds one."""
    index: dict = {}
    n = 0
    intern = sys.intern
    was = gc.isenabled()
    gc.disable()                # millions of small objects and no cycle among them
    try:
        for t in tuples:
            t = tuple(map(intern, t))
            if sha is not None:
                sha.update(repr(t).encode())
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

def stopped_by_time(recs: list, stage: str) -> bool:
    """Did a time limit, and nothing else, end this stage or the build it needs?"""
    return any(r['phase'] == 'stopped' and r['stage'] in (stage, 'build') and BY_TIME.search(r['why']) for r in recs)


def failed_checks(recs: list) -> list:
    """What the run itself found wrong: its ``assertion_failed`` lines, or else an end with exit 1."""
    found = [r['where'] for r in recs if r['phase'] == 'assertion_failed']
    return found or ['the run ended with exit 1' for r in recs if r['phase'] == 'done' and r['rc'] == 1]


def run_end(recs: list) -> tuple[list, list]:
    """``(gaps, timed)`` of how the run ended: a stop that is not a time limit, or an exit that nothing explains, is a gap."""
    stops = [r for r in recs if r['phase'] == 'stopped']
    gaps = [f'the stage {r["stage"]} was stopped: {r["why"][:150]}' for r in stops if not BY_TIME.search(r['why'])]
    timed = [f'the stage {r["stage"]}: {r["why"][:150]}' for r in stops if BY_TIME.search(r['why'])]
    gaps += [f'the run ended with exit {r["rc"]}, and no stop says why' for r in recs
             if r['phase'] == 'done' and (r['rc'] not in (0, 1, 3) or r['rc'] == 3 and not stops)]
    return gaps, timed


def uncounted(recs: list) -> list:
    """The stages whose closing count is missing or higher than what is here. A line that is here twice is one."""
    here = Counter(json.loads(x)['phase'] for x in {json.dumps(r, sort_keys=True) for r in recs})
    told = {r['stage']: r for r in recs if r['phase'] == 'wrote'}
    out = [f'the stage {x} left no count of its records' for x in STAGES if x not in told and not stopped_by_time(recs, x)]
    for phase in ('op', 'so_far', 'sampled'):
        n = sum(r.get(phase, 0) for r in told.values())
        if here[phase] < n:
            out.append(f'{n - here[phase]} of the {n} "{phase}" records that the stages wrote are not here')
    return out


def claims(recs: list, plans: list | None, gaps: list | None = None) -> tuple[list, list]:
    """``(claims, skipped)`` of one run's records. A claim is ``(source, question, recorded answer, ops)``; ``ops`` is
    the write under which the answer was given. ``skipped``: ``(source, what, why)`` of answers that cannot be judged.
    ``gaps`` gets a line for each that no engine and no time box explains."""
    gaps = [] if gaps is None else gaps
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
            yes, k = sum(map(bool, r['said'].values())), r.get('k', 0)
            if not k or not {'listed', 'unlisted', 'near'} <= r.keys() or any(x not in r['said'] for x in r.get('near', ())):
                gaps.append(f'the sample of {r["op"]} of {name} does not hold what it says it was drawn with')
            if yes < min(k, r.get('listed', 0)) or len(r['said']) - yes < min(k, r.get('unlisted', 0)):
                gaps.append(f'the sample of {r["op"]} of {name} holds fewer names than it was drawn with')
            if r.get('strange'):
                gaps.append(f'{r["op"]} of {name} lists {r["strange"]} names that are not of the generated world')
    writes: dict = {}                   # kind -> {rep: {bits: None}}
    cut: dict = {}                      # kind of write -> why it stopped short
    # The names come from the form by the app's numbers, which can be cut where the other form was not.
    own = {read: [r for r in recs if r['phase'] == 'op' and r['op'].startswith(f'{read}, own ids')] for read in LOOKUPS}
    short = {read for read in own if any(BY_TIME.search(r.get('stopped') or '') for r in own[read])}
    inserted: set = set()
    removed: dict = {}                  # kind -> how many times it was taken back
    for r in recs:
        if r['phase'] not in ('op', 'so_far'):
            continue
        op = r['op']
        if r['phase'] == 'op' and not op.startswith(('insert: ', 'delete: ')) and len(r.get('answers') or {}) < r.get('distinct', 0):
            gaps.append(f'{op} holds fewer answers than the {r["distinct"]} questions it timed')
        if op.startswith('check'):
            for name, said in (r.get('answers') or {}).items():
                out.append(('check, group' if op.startswith('check, group') else 'check', tuple(name.split(' ')), bool(said), ()))
        elif op.startswith('insert: '):
            for i, bits in (r.get('answers') or {}).items():        # two lines that differ are both judged
                writes.setdefault(r['kind'], {}).setdefault(i, {})[bits] = None
            if r['phase'] == 'op':
                inserted.add(r['kind'])
                if r.get('stopped'):
                    cut[r['kind']] = r['stopped']
        elif op.startswith('delete: '):
            removed[r['kind']] = r.get('count', 0)          # its answers are those of its ``insert: ``
        elif op.startswith(('expand', *LOOKUPS, ORGANIZATION)):
            read = next(x for x in ('expand', 'who can see Y', 'what can X see, group, can_view',
                                    'what can X see, group', 'what can X see', ORGANIZATION) if op.startswith(x))
            for name in r.get('answers') or {}:
                if read == 'expand':
                    skipped.append(('expand', name, 'the record holds a digest of the answer only'))
                elif (read, name) not in sampled:
                    if read in short and not any(name in r['answers'] for r in own[read]):
                        skipped.append((read, name, 'cut by time: the form whose names are sampled was not asked'))
                        continue
                    skipped.append((read, name, 'the record holds no sample of the names of the answer'))
                    if not stopped_by_time(recs, 'reads'):
                        gaps.append(f'no sample of {read} of {name}')
        elif r.get('answers'):
            skipped.append((op, f'{len(r["answers"])} answers', 'the referee does not know this kind of record'))
            gaps.append(f'the referee does not know the record {op}')
        for name, said in (r.get('refusals') or {}).items():
            skipped.append((op.split(',')[0], name, f'the engine refused: {said}'))
    for kind in inserted:
        if kind not in removed:
            gaps.append(f'the write {kind} has no record of its removals')
        elif len(writes.get(kind, {})) < removed[kind]:
            gaps.append(f'the write {kind} was made and taken back {removed[kind]} times and fewer answers of it are recorded')
    by_kind = {p['kind']: p for p in plans or []}
    for p in by_kind.values():
        lost = [i for i in range(len(p['reps'])) if str(i) not in writes.get(p['kind'], {})]
        why = cut.get(p['kind']) or ('cut by time, with its stage' if stopped_by_time(recs, 'writes') else '')
        skipped += [('write', f'{p["kind"]} {i}', f'the record holds no answers of it{why and ": "}{why}') for i in lost]
        if lost and not why:
            gaps.append(f'no answers of the write {p["kind"]}, and no reason')
    for kind, i, bits in [(kind, i, bits) for kind, reps in writes.items() for i, those in reps.items() for bits in those]:
        plan = by_kind.get(kind)
        rep = plan and int(i) < len(plan['reps']) and plan['reps'][int(i)]
        if not rep or len(bits) != 2 * len(rep['probes']):
            skipped.append(('write', f'{kind} {i}', 'the write plan cannot be rebuilt as the cell made it'))
            gaps.append(f'the write {kind} {i} does not fit the plan')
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
        self.digest = ''                # of the tuples of the world last asked for

    def get(self, options: dict) -> tuple:
        """``(world, index, tuples, seconds)``."""
        from benchmarks import atlassian_scale_gen as gen
        from benchmarks.full_scale import make_world
        key = json.dumps([options.get(x) for x in WORLD_OPTIONS])
        if key not in self.made:
            self.made.clear()           # one world at a time in memory
            t0 = time.perf_counter()
            w = make_world(argparse.Namespace(**options))
            sha = hashlib.sha256()
            index, n = by_object(gen.generate(w), sha)
            self.generated += 1
            self.made[key] = (w, index, n, round(time.perf_counter() - t0, 1), {}, sha.hexdigest())
        self.digest = self.made[key][5]
        return self.made[key][:4]

    def judges(self, options: dict) -> dict:
        return self.made[json.dumps([options.get(x) for x in WORLD_OPTIONS])][4]


def checks_excused(recs: list) -> int:
    """How many checks the cell may have left unasked: what its own check records say they stopped short of."""
    most = 0
    for r in recs:
        if r['phase'] == 'op' and r['op'] in ('check', 'check, allowed', 'check, refused') and r.get('stopped'):
            m = re.match(r'after (\d+) of (\d+)', r['stopped'])
            most = max(most, int(m[2]) - int(m[1]) if m else r.get('asked', 0))
    return most


def kind_of(op: str) -> str:
    """The kind of ``KINDS`` whose questions the records of ``op`` answer."""
    if op.startswith(('insert: ', 'delete: ')):
        return 'write, after'
    for kind in ('check, group', 'what can X see, group', 'who can see Y', 'what can X see', 'check'):
        if op.startswith(kind):
            return kind
    return op


def cut_by_time(recs: list, kind: str) -> bool:
    """Do the records of this kind say, all of them, that a time limit is why there is no answer? A refusal is not one."""
    stage = 'writes' if kind.startswith('write') else 'reads'
    kind = 'write, after' if kind.startswith('write') else kind
    mine = [r for r in recs if r['phase'] == 'op' and kind_of(r['op']) == kind and not r.get('answers')]
    if any(r.get('refusals') or r.get('refused') for r in mine):
        return False
    if stopped_by_time(recs, stage):
        return True
    return bool(mine) and all(BY_TIME.search(r.get('stopped') or '') for r in mine)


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
    if seed.get('tuples_sha') not in (None, worlds.digest):
        return dict(why='the world rebuilt here is not the one of the record: the digest of the tuples differs', verdicts=[])
    plans = write_plan(w, a['write_reps'], a['wide_reps'], a['seed'])
    gaps: list = [] if seed.get('tuples_sha') else ['the seed record holds no digest of the tuples']
    made, skipped = claims(recs, plans, gaps)
    ask = gen.team_queries if a['profile'] == 'team' else gen.jira_queries if a['world'] == 'jira' else gen.confluence_queries
    met = {q for source, q, *_ in made if source == 'check'} | {tuple(what.split(' ')) for source, what, _ in skipped if source == 'check'}
    lost = [q for q in dict.fromkeys(tuple(q) for _, q in ask(w, n_checks=a['checks'], n_reverse=a['reverses'])['checks']) if q not in met]
    skipped += [('check', ' '.join(q), 'the record holds no answer to it') for q in lost]
    if len(lost) > checks_excused(recs) and not stopped_by_time(recs, 'reads'):
        gaps.append(f'{len(lost)} of the checks the cell asks have no answer in the record, and no reason for all of them')
    t0 = time.perf_counter()
    judges = worlds.judges(a)
    verdicts = judge(gen.schema_text(a['world']), index, made, judges)
    refused = {kind_of(r['op']) for r in recs if r['phase'] == 'op' and (r.get('refusals') or r.get('refused'))}
    if 'write, after' in refused:
        refused.add('write, before')
    designed: list = []
    stopped, timed = run_end(recs)
    gaps += uncounted(recs) + stopped
    for k in KINDS:
        if not any(v[1] == k and v[0] != NOT for v in verdicts):
            why = BY_DESIGN.get((start.get('engine'), k))
            if why and k in refused:
                designed.append(f'{start.get("engine")}, {k}: {why}')
            elif cut_by_time(recs, k):
                timed.append(f'every question of the kind "{k}"')
            else:
                gaps.append(f'no answer of the kind "{k}" was judged')
    verdicts += [(NOT, source, (what,), None, why) for source, what, why in skipped]
    if not any(r['phase'] == 'done' for r in recs):
        gaps.append('the run did not end')
    return dict(why=None, gaps=gaps, designed=designed, timed=timed, verdicts=verdicts, tuples=n, world_s=seconds, judge_s=round(time.perf_counter() - t0, 1),
                largest_slice=max((j.largest for j in judges.values()), default=0), ended=any(r['phase'] == 'done' for r in recs))


def runs_in(path: Path) -> dict:
    """``{run: records}``. A line cut short is left out, as ``full_scale.read_records`` does."""
    from benchmarks.full_scale import read_records
    runs: dict = {}
    for r in read_records(path):
        runs.setdefault(r['run'], []).append(r)
    return runs


def torn_lines(path: Path) -> list:
    """For each line that cannot be read, the run it was of: that of the line before it, as one cell writes at a time."""
    out: list = []
    before = None
    for x in path.read_text().splitlines():
        try:
            before = json.loads(x)['run']
        except ValueError:
            if x.strip():
                out.append(before)
    return out


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('records', type=Path)
    p.add_argument('--out', type=Path, help='one JSON line per wrong or unrefereed answer, and one per run')
    a = p.parse_args(argv)
    if not a.records.is_file():         # exit 1 would say that an answer is wrong (TK-334)
        print(f'GAP: there is no record file {a.records}')
        return 2
    worlds, totals, lines = Worlds(), Counter(), []
    holes = 0                           # what should have been there to judge and was not
    timed = 0                           # kinds and stages that a time limit ended
    failed = 0                          # checks of the runs themselves
    runs = runs_in(a.records)
    # A cell that was started again is judged whole in its last run. What an earlier run found wrong still counts if the
    # last run is of the same code: nothing was mended, so the fault only did not show again. Else it is told in words.
    # The last is both the last by its number, the time it began, and the last in the file, which the report publishes.
    asked = {run: next((r['options'] for r in recs if r['phase'] == 'start'), {'run': run}) for run, recs in runs.items()}
    cells = {run: (*(recs[0].get(x) for x in CELL), *(asked[run].get(x) for x in (*ASKED, 'run'))) for run, recs in runs.items()}
    last = {cells[run]: run for run in sorted(runs, key=lambda x: (len(x), x))}
    finals = {*last.values(), *{cells[run]: run for run in runs}.values()}
    code = {run: next((r.get('code') for r in recs if r['phase'] == 'start'), None) for run, recs in runs.items()}
    counts = {run for run in runs if run in finals or any(cells[x] == cells[run] and code[x] == code[run] for x in finals)}
    # Stopped before its first line was whole: it asked nothing, and a later run of the cell stands for it.
    begun = [x for x in finals if any(r['phase'] == 'start' for r in runs[x])]
    finals -= {run for run in finals if run not in begun and not any(r['phase'] in ('op', 'assertion_failed', 'done') for r in runs[run])
               and any(cells[x][:len(CELL)] == cells[run][:len(CELL)] and int(x) > int(run) for x in begun)}
    mended = 0                          # what replaced runs of other code found wrong
    if (broken := sum(run is None or run in finals for run in torn_lines(a.records))):
        print(f'GAP: {broken} lines of the file cannot be read')
        holes += 1
    for run, recs in runs.items():
        head = recs[0]
        final = run in finals
        cell = ' '.join(str(head.get(k)) for k in ('site', 'profile', 'scale', 'engine', 'db') if head.get(k) is not None)
        wrong = failed_checks(recs)
        told = '' if run in counts else 'replaced by a run of other code, not counted: '
        failed += len(wrong) if run in counts else 0
        mended += 0 if run in counts else len(wrong)
        for where in wrong[:20]:
            print(f'run {run} ({cell}): {told}FAILED CHECK OF THE RUN: {where}')
        got = referee(recs, worlds)
        if got['why']:
            print(f'run {run} ({cell}): NOT REFEREED: {got["why"]}')
            totals[NOT] += 1
            holes += final
            lines.append(dict(run=run, cell=cell, why=got['why'], failed=wrong, counted=run in counts))
            continue
        count = Counter((source, v) for v, source, *_ in got['verdicts'])
        print(f'run {run} ({cell}){"" if got["ended"] else ", which did not end"}: {got["tuples"]} tuples in {got["world_s"]} s, '
              f'judged in {got["judge_s"]} s, largest slice {got["largest_slice"]}')
        for source in sorted({s for s, _ in count}):
            print(f'  {source}: ' + ', '.join(f'{count[source, v]} {v}' for v in (RIGHT, ALLOW, DENY, NOT) if count[source, v]))
        for v, source, question, said, why in got['verdicts']:
            if v in (ALLOW, DENY) and run not in counts:
                mended += 1
            else:
                totals[v] += 1
            if v != RIGHT:
                lines.append(dict(run=run, cell=cell, verdict=v, source=source, question=question, recorded=said, why=why))
        holes += final * len(got['gaps'])
        for gap in got['gaps'][:20]:
            print(f'  GAP: {gap}' if final else f'  gap of a run that a later run of the cell replaces: {gap}')
        timed += final * len(got['timed'])
        for line in got['timed']:
            print(f'  not refereed, cut by time: {line}')
        for line in got['designed']:
            print(f'  refused by design: {line}')
        for v, source, question, *_ in [x for x in got['verdicts'] if x[0] in (ALLOW, DENY)][:20]:
            print(f'  {told}{v}: {source}: {" ".join(question)}')
        for (source, why), k in Counter((x[1], x[4]) for x in got['verdicts'] if x[0] == NOT).items():
            print(f'  not refereed, {k}: {source}: {why[:150]}')
        lines.append(dict(run=run, cell=cell, gaps=got['gaps'] if final else [], failed=wrong, counted=run in counts, cut_by_time=got['timed'], counts={f'{s}: {v}': k for (s, v), k in count.items()}))
    if a.out:
        a.out.write_text(''.join(json.dumps(x) + '\n' for x in lines))
    print('total: ' + ', '.join(f'{totals[v]} {v}' for v in (RIGHT, ALLOW, DENY, NOT)) + (f'; INCOMPLETE, {holes} gaps' if holes else '') + (f'; {timed} cut by time' if timed else '')
          + (f'; {failed} failed checks of the runs' if failed else '')
          + (f'; {mended} wrong or failed in replaced runs of other code, not counted' if mended else ''))
    return 1 if totals[ALLOW] or totals[DENY] or failed else 2 if holes or not (totals[RIGHT] or timed) else 3 if timed else 0


if __name__ == '__main__':
    sys.exit(main())
