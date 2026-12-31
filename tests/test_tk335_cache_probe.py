"""The TK-335 probe (benchmarks/tk335_cache_probe.py) counts and decides what it says.

Its numbers choose how the bitmap cache is built (docs/roaring-build-plan-2026-12-23.md section 3, row M-G), so: the rows
a write deletes are written out by hand for a small world, answers are judged by the oracle, the hit rate is compared
with a formula and with a replay of every single read, and each rule of the verdict is seen to fire and to refuse.
SQLite, a file; PostgreSQL too when ``ZANZIBAR_TEST_DSN`` is set.

SABOTAGE (RUN 2026-12-24). Each edit was made in the script alone, this module run, the file restored; control ``36 passed``
on SQLite and on PostgreSQL 16. P1, P2, P3 and P6 were red with the same output on PostgreSQL.

- P1 changed ``neg`` / ``upos`` not noted: 2 failed, ``AssertionError: a is blocked on it``, ``assert {} == {'a': {'T3'}}``.
- P1b changed ``stars`` not noted: 1 failed, ``an issue everyone sees: a residue, no change of reachability for can_view``.
- P2 the name ``*`` treated as an ordinary one: 1 failed, the same line as P1b, ``assert {} == {'a': {'T3'},...``.
- P3 the old residue read after the write: 2 failed, the same line as P1b.
- P4 an id that names no node ignored: 1 failed, ``assert (0 == 5)``.
- P5 the object's relation ignored: 1 failed, ``z is blocked on an issue z cannot see: another relation of the ticket changes``,
  ``assert {'z': {'T1'}} == {}``. That row was added because P5 was caught only by the check on the two rules before.
- P6 blocked people left inside a star: 1 failed, ``a is blocked on it``.
- P7 a fill survives any write: 1 failed, ``assert 0.0899999898733912 == 0``.
- P8 fills while a write runs: 4 failed, ``assert 0.5311842799482666 == 0.511565080074215 +- 0.01``.
- P9 a row gone when the write begins, not when it commits: 8 failed, ``assert 0.4332447131469798 == 0.511565080074215 +- 0.01``.
- P10 OR for AND in the flip rule: 5 failed, ``At index 0 diff: 'KEEP AND RECHECK' != 'DELETE'``.
- P11 the faster tier: 1 failed, ``assert 'DELETE' == 'KEEP AND RECHECK'``.
- P13 a stopped world judged: 3 failed, ``assert False`` / ``where False = any(``. P14 the smallest world judged: 18 failed,
  ``At index 1 diff: 'NOT DECIDED' != 'YES'``. Both run again after the verdict changed; P12 became Q4.
- P15 the file written only at the end: 1 failed, ``assert (-9 == -<Signals.SIGKILL: 9> and False)``.
- P16 ``--dsn`` ignored, on PostgreSQL: at first ``36 passed``, because the file repeated what was asked for. Since the dialect is
  read off the live connection: 2 failed, ``At index 1 diff: 'sqlite' != 'postgresql'``.
- P17 the timed answer not compared with the index: 1 failed, ``Regex pattern did not match``.

Second round, after an independent check found gaps (RUN 2026-12-24; control ``62 passed`` on both databases; Q1 to Q3 were
red with the same output on PostgreSQL 16; each run left out the four slowest tests, 10 cases):

- Q1 the file records only the people whose answer changed: 1 failed, ``P3 closes; d sees T5 as before and is dropped all the same``,
  ``assert ['a', 'b', 'c', 'z'] == ['a', 'b', 'c', 'd', 'z']``. Q14 the reverse, all deleted rows counted as changed: 1 failed,
  ``assert (5, []) == (4, [])``.
- Q2 a stale row never recorded: 1 failed, ``At index 0 diff: [] != ['a']``.
- Q3 watching time added: 1 failed, ``assert (2.0, 170.0) == (2, 100)``. Q3b not subtracted: ``assert (2.0, 135.0) == (2, 100)``.
- Q4 a stale row does not block the verdict: 14 failed; Q5 only in its own database: 13 failed, both ``assert ('**RULE UNSOUND**' in``;
  Q6 only in finished worlds: 3 failed, ``assert 'NOT DECIDED' == 'RULE UNSOUND'``.
- Q7 a smaller world gives a final verdict: 9 failed, ``At index 0 diff: 'DELETE' != 'NOT DECIDED'``.
- Q8 M1 judged only in a world whose writes finished: 7 failed; Q9 load after M1 held against M1: 2 failed, both
  ``At index 1 diff: 'NOT DECIDED' != 'YES'``.
- Q10 load during M1 ignored: 6 failed; Q10b only the last M1 step's ignored: 2 failed, both ``At index 1 diff: 'YES' != 'NOT DECIDED'``.
- Q11 an unfinished file preferred to the finished one: 1 failed, ``At index 1 diff: 'NO' != 'YES'``.
- Q12 no note when one kind of write decides otherwise: 1 failed, ``DELETE and [] == ['open-1000: ...he other one']``.
- Q13 the page after ``--all`` leaves out the files put aside: 1 failed, ``assert '**RULE UNSOUND**' in``.
- Q15 the page does not pass on the other database's stale row: 12 failed, ``assert (1 == 2)``.
"""
import json
import math
import random
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlmodel import create_engine

from benchmarks import tk335_cache_probe as probe
from tests.dbengine import rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple

# ---------------------------------------------------------------------------
# A world small enough to count by hand
# ---------------------------------------------------------------------------

SCHEMA = '''
type user
type group
  relations
    define member: [user]
type project
  relations
    define viewer: [user, user:*, group#member]
type ticket
  relations
    define project: [project]
    define blocked: [user]
    define can_view: viewer from project but not blocked
'''


def _u(name, relation, obj):
    return ('...', 'user', name, relation, *obj.split(':'))


def _in(ticket, project):
    return ('...', 'project', project, 'project', 'ticket', ticket)


#: a views P1 directly, b through group g; everyone views P2; d views P3. No tuple mentions z.
START = [_u('a', 'viewer', 'project:P1'), ('member', 'group', 'g', 'viewer', 'project', 'P1'), _u('b', 'member', 'group:g'),
         _u('*', 'viewer', 'project:P2'), _u('d', 'viewer', 'project:P3'), _in('T1', 'P1')]
PEOPLE = ['a', 'b', 'c', 'd', 'z']
TICKET, PROJECT = ('ticket', 'can_view'), ('project', 'viewer')
ALL = dict.fromkeys(PEOPLE)


def _all(obj):
    return {p: {obj} for p in PEOPLE}


#: (what, op, tuple, deleted ticket rows, deleted project rows), each row with the objects that changed.
BY_HAND = [
    ('an issue in P1, seen by a and by b through g', 'add', _in('T2', 'P1'), {'a': {'T2'}, 'b': {'T2'}}, {}),
    ('c joins g', 'add', _u('c', 'member', 'group:g'), {'c': {'T1', 'T2'}}, {'c': {'P1'}}),
    ('an issue everyone sees: a residue, no change of reachability for can_view', 'add', _in('T3', 'P2'), _all('T3'), {}),
    ('a is blocked on it', 'add', _u('a', 'blocked', 'ticket:T3'), {'a': {'T3'}}, {}),
    ('z is blocked on an issue z cannot see: another relation of the ticket changes', 'add', _u('z', 'blocked', 'ticket:T1'), {}, {}),
    ('P3 opens to everyone; d saw it already and is dropped all the same', 'add', _u('*', 'viewer', 'project:P3'), {}, _all('P3')),
    ('a joins g, a second path to what a sees', 'add', _u('a', 'member', 'group:g'), {}, {}),
    ('c leaves g', 'remove', _u('c', 'member', 'group:g'), {'c': {'T1', 'T2'}}, {'c': {'P1'}}),
    ('a is unblocked', 'remove', _u('a', 'blocked', 'ticket:T3'), {'a': {'T3'}}, {}),
    ('T3 leaves P2', 'remove', _in('T3', 'P2'), _all('T3'), {}),
    ('an issue in P3, which is open', 'add', _in('T5', 'P3'), _all('T5'), {}),
    ('P3 closes; d sees T5 as before and is dropped all the same', 'remove', _u('*', 'viewer', 'project:P3'), _all('T5'), _all('P3')),
]


@pytest.fixture
def hand(tmp_path):
    eng = shared_engine(tmp_path, 'hand.sqlite')
    store = probe.build(eng, START, SCHEMA)
    yield probe.DropMeter(store)
    store.session.close()
    eng.dispose()


def _oracle(tuples, shape) -> dict:
    oracle = Oracle(SCHEMA, [OracleTuple(*t) for t in tuples])
    names = sorted({t[5] for t in tuples if t[4] == shape[0]} | {t[2] for t in tuples if t[1] == shape[0]})
    return {p: {o for o in names if oracle.check('...', 'user', p, shape[1], shape[0], o)} for p in PEOPLE}


def _index(session, shape) -> dict:
    number: dict = {}
    answers = probe.all_answers(session, PEOPLE, shape, number)
    back = {n: k for k, n in number.items()}
    return {p: {back[n] for n in bits} for p, bits in answers.items()}


def test_the_rows_a_write_deletes_written_out_by_hand(hand):
    """Every write, both shapes: the rows and objects above, no more and no fewer, and never a changed answer that keeps its
    row, judged by the oracle. The answers the probe reads off the index are the oracle's as well."""
    subjects = [('user', p, '...') for p in PEOPLE]
    live, session = list(START), hand.store.session
    truth = {s: _oracle(live, s) for s in (TICKET, PROJECT)}
    rules = set()
    for what, op, raw, tickets, projects in BY_HAND:
        hand.write([(op, raw)])
        live.append(raw) if op == 'add' else live.remove(raw)
        for shape, expected in ((TICKET, tickets), (PROJECT, projects)):
            got = {s[1]: objects for s, objects in hand.dropped(subjects, shape).items()}
            assert got == expected, what
            now = _oracle(live, shape)
            assert _index(session, shape) == now, what
            changed = {p for p in PEOPLE if now[p] != truth[shape][p]}
            assert changed <= got.keys(), what
            rules |= {(rule, bool(changed - {s[1] for s in hand.dropped(subjects, shape, (rule,))})) for rule in ('edge', 'residue')}
            truth[shape] = now
        session.rollback()
    assert rules == {(r, m) for r in ('edge', 'residue') for m in (True, False)}, 'one rule alone must miss some change'


def test_several_tuples_are_one_write(hand):
    """An issue and its block arrive in one index transaction: a, blocked at once, gains nothing on the way."""
    hand.write([('add', _in('T9', 'P1')), ('add', _u('a', 'blocked', 'ticket:T9'))])
    assert 'b' in {s[1] for s in hand.dropped([('user', p, '...') for p in PEOPLE], TICKET)}
    assert _index(hand.store.session, TICKET)['a'] == {'T1'} and _index(hand.store.session, TICKET)['b'] == {'T1', 'T9'}


def test_an_id_that_names_no_node_deletes_every_row_of_the_shape(hand):
    hand.reset()
    hand.proc._store_residue('ticket', 'can_view', 'T1', frozenset(), {987654321}, set())
    subjects = [('user', p, '...') for p in PEOPLE]
    assert len(hand.dropped(subjects, TICKET)) == len(PEOPLE) and not hand.dropped(subjects, PROJECT)
    hand.store.session.rollback()


def _run_by_hand(tmp_path, monkeypatch) -> dict:
    """The hand-made world through ``run_world``: only the generator is replaced. The result is read back from the file."""
    monkeypatch.setattr(probe.gen, 'make_world', lambda *a, **kw: SimpleNamespace(index=SimpleNamespace(users=PEOPLE), counts=dict(issues=1)))
    monkeypatch.setattr(probe.gen, 'generate', lambda w: iter(START))
    monkeypatch.setattr(probe.gen, 'schema_text', lambda app: SCHEMA)
    monkeypatch.setattr(probe, 'write_plan', lambda w, live: [(what, 0, [(op, raw)], []) for what, op, raw, *_ in BY_HAND])
    probe.run_world('open-u40', tmp_path / 'hand.json', tmp_path, rdbms_dsn(), all_kinds=True)
    return json.loads((tmp_path / 'hand.json').read_text())


def _changed_by_hand() -> list[set]:
    live, out = list(START), []
    before = _oracle(live, TICKET)
    for _, op, raw, *_ in BY_HAND:
        live.append(raw) if op == 'add' else live.remove(raw)
        now = _oracle(live, TICKET)
        out.append({p for p in PEOPLE if now[p] != before[p]})
        before = now
    return out


def test_the_result_file_holds_the_rows_written_out_by_hand(tmp_path, monkeypatch):
    """Not only the meter: what ``run_world`` writes down for M2 is every deleted row, also of a person whose answer stays."""
    w, changed = _run_by_hand(tmp_path, monkeypatch), _changed_by_hand()
    assert w['status'] == 'complete' and [x['kind'] for x in w['writes']] == [row[0] for row in BY_HAND]
    for x, (what, _, _, tickets, _), who in zip(w['writes'], BY_HAND, changed, strict=True):
        assert [PEOPLE[i] for i in x['dropped']] == [p for p in PEOPLE if p in tickets], what
        assert (x['changed'], x['missed']) == (len(who), []), what
        sizes = sorted(map(len, tickets.values()))
        assert x['objects_per_row'] == ([sizes[len(sizes) // 2], sizes[-1]] if sizes else [0, 0]), what
    assert (len(w['writes'][-1]['dropped']), w['writes'][-1]['changed']) == (5, 4)


def test_sabotage_a_rule_that_forgets_one_person_is_written_down_as_stale(tmp_path, monkeypatch):
    """PERMANENT. The meter loses a's row: every write that changed a's answer names a in the file, no other write does, and
    the page gives no verdict that builds on the rule."""
    class Forgets(probe.DropMeter):
        def dropped(self, *a, **kw):
            return {s: o for s, o in super().dropped(*a, **kw).items() if s[1] != 'a'}
    monkeypatch.setattr(probe, 'DropMeter', Forgets)
    w = _run_by_hand(tmp_path, monkeypatch)
    expected = [sorted({'a'} & who) for who in _changed_by_hand()]
    assert [x['missed'] for x in w['writes']] == expected and ['a'] in expected and [] in expected
    assert '**RULE UNSOUND**' in probe.report([w]) and probe.decide(_pair(), [w])['cache'] == 'RULE UNSOUND'


def test_the_time_spent_watching_is_not_the_writes(hand, monkeypatch):
    """A clock that only this test moves: 2 s to log a tuple, 100 s to apply it, 7 s for each note the meter takes."""
    now, notes, store = [0.0], [], hand.store

    def slow(f, seconds, seen=None):
        def g(*a, **kw):
            now[0] += seconds
            if seen is not None:
                seen.append(a)
            return f(*a, **kw)
        return g
    monkeypatch.setattr(probe, 'time', SimpleNamespace(perf_counter=lambda: now[0]))
    monkeypatch.setattr(hand, '_note', slow(hand._note, 7, notes))
    monkeypatch.setattr(store, 'add_tuple', slow(store.add_tuple, 2))
    monkeypatch.setattr(store, 'catch_up', slow(store.catch_up, 100))
    assert hand.write([('add', _in('T3', 'P2'))]) == (2, 100)
    assert hand.hook_s == 7 * len(notes) and {a[0] is hand.residue for a in notes} == {True, False}, 'both hooks took notes'


def test_a_fill_that_is_not_the_indexs_answer_stops_the_run(hand):
    """PERMANENT sabotage: the expected answer is off by one ticket in each direction."""
    eng = hand.store.session.get_bind()
    hand.store.session.rollback()
    got = probe.measure_fill(eng, 'residue', 'a', {'T1'}, reps=2)
    assert (got['visible'], len(got['fills']), got['tier']) == (1, 2, 'residue') and got['fill_s'] > 0 < got['newest50_s']
    for wrong in ({'T1', 'T2'}, set()):
        with pytest.raises(AssertionError, match='lookup_bitmap and the index tables disagree'):
            probe.measure_fill(eng, 'off', 'a', wrong, reps=1)


# ---------------------------------------------------------------------------
# The hit rate
# ---------------------------------------------------------------------------

def _formula(d, share, every, fill) -> float:
    """Every write deletes the row. Then per cycle of ``g + d`` seconds (``g`` free) the row is there from ``x + fill`` to
    the end, for a first read at ``x`` with ``x + fill < g``: the integral of ``(g + d - fill - x) * exp(-x / every) / every``."""
    g = d * (1 - share) / share
    end, c = g - fill, g + d - fill
    return (c - every - math.exp(-end / every) * (c - end - every)) / (g + d)


@pytest.mark.parametrize('d, share, every, fill', [(10, .1, 60, 0), (10, .1, 60, 5), (30, .5, 20, 1), (20, .01, 600, .3)])
def test_the_hit_rate_is_the_formula(d, share, every, fill):
    got = probe.hit_rate([(d, {0})], 1, share, every, fill, rounds=40_000)
    assert got == pytest.approx(_formula(d, share, every, fill), abs=0.01)


def test_the_hit_rate_at_its_limits():
    everyone = frozenset(range(4))
    assert probe.hit_rate([(10, everyone)], 4, .1, 1e-6, 0) == pytest.approx(1, abs=1e-3)       # reads all the time: the old row serves until the commit
    assert probe.hit_rate([(10, everyone)], 4, .1, 1e-6, 45) == pytest.approx(.55, abs=1e-3)    # half of the 90 free seconds go to the fill
    assert probe.hit_rate([(10, everyone)], 4, .1, 1e-6, 91) == 0                               # no fill ends before the next write
    assert probe.hit_rate([(10, everyone)], 4, .1, 1e9, 0) < 1e-3
    assert probe.hit_rate([(.01, frozenset())], 4, .5, 1e9, 1) == 1                             # nobody's row is ever deleted
    assert probe.hit_rate([(10, {0}), (10, frozenset())], 4, .1, 1e-6, 100) == pytest.approx(.75 + .25 * (190 - 100 + 10) / 200, abs=1e-3)


def _replay(writes, people, share, every, fill, rounds, seed) -> float:
    """The same schedule read by read, with a table of rows, as an app would live it."""
    log, t = [], 0.0
    for d, who in writes * (2 * rounds):
        t += d * (1 - share) / share
        log.append((t, t + d, who))
        t += d
    start, stop = log[len(log) // 2 - 1][1], t
    r = random.Random(seed)
    reads = hits = 0
    for p in range(people):
        rows, t, w = (0.0, math.inf), 0.0, 0        # (there from, there until)
        while (t := t + r.expovariate(1 / every)) < stop:
            while w < len(log) and log[w][1] <= t:
                w += 1
            busy = w < len(log) and log[w][0] <= t
            if rows[1] == math.inf:                 # the row that is there at the outset
                killer = next((x for x in log if p in x[2]), None)
                rows = (0.0, killer[1] if killer else stop)
            hit = rows[0] <= t < rows[1]
            if t >= start:
                reads, hits = reads + 1, hits + hit
            if not hit and not busy and t >= rows[1]:
                killer = next((x for x in log[w:] if p in x[2]), None)
                if killer is None:
                    rows = (t + fill, stop)
                elif killer[0] > t + fill:
                    rows = (t + fill, killer[1])
                else:
                    rows = (killer[1], killer[1])   # the claim is deleted, and until then nobody else fills
    return hits / reads


@pytest.mark.parametrize('seed', range(4))
def test_the_hit_rate_agrees_with_a_replay_of_every_read(seed):
    r = random.Random(seed)
    writes = [(r.uniform(1, 30), frozenset(p for p in range(12) if r.random() < .4)) for _ in range(5)]
    share, every, fill = r.choice([.05, .1, .5]), r.uniform(5, 60), r.uniform(0, 6)
    got = probe.hit_rate(writes, 12, share, every, fill, rounds=400)
    assert 0.02 < got < 0.98
    assert got == pytest.approx(_replay(writes, 12, share, every, fill, 150, seed + 50), abs=0.025)


def test_the_break_even_is_where_half_the_reads_hit():
    writes = [(10, frozenset(range(50)))]
    even = probe.break_even(writes, 50, .1, .1)
    assert 50 < even < 80                                       # the formula crosses one half at about 62 s
    assert _formula(10, .1, even, .1) == pytest.approx(.5, abs=.02)
    assert probe.break_even(writes, 50, .1, 95) is None
    assert probe.break_even([(10, frozenset())], 50, .1, .1) == math.inf


# ---------------------------------------------------------------------------
# The verdict
# ---------------------------------------------------------------------------

def _world(name, profile, issues, *, fill=.05, seconds=100.0, load=.5, **over):
    """A finished world of 100 people where every write deletes every row. With 100 s writes about 90% of the reads hit at
    a 10% writer share, with 1 s writes about 8%."""
    return dict(name=name, profile=profile, extra=False, status='complete', dialect='sqlite', write_tier='residue', people=100,
                world=dict(issues=issues), closure_rows=1, build_s=1.0, load=[('starting', load), ('M1: median person, paranoia residue', load + 1), ('M2: write 1 of 6', load + 1), ('complete', load + 1)],
                planned=[(k, 0) for k in probe.ROUTINE],
                m1=[dict(who=who, person='u', tier=t, visible=1, fill_s=fill, fills=[fill], newest50_s=.1, lookup_s=.1)
                    for who in ('widest', 'median') for t in probe.TIERS],
                writes=[dict(kind=k, target=0, seconds=seconds, source_s=.1, dropped=list(range(100)), missed=[], changed=100,
                             by_edge_rule=100, by_residue_rule=0, objects_per_row=[1, 1]) for k in probe.ROUTINE]) | over


def _pair(**kw):
    return [_world('open-1000', 'open', 1000, **kw), _world('scoped-2000', 'scoped', 2000)]


def test_the_thresholds_are_the_plans_and_were_fixed_before_a_run():
    assert (probe.MIN_HIT, probe.SHARE, probe.FILL_FLIPS, probe.FILL_MAX, probe.SEARCH_EVERY_S, probe.MAX_LOAD) == (.5, .1, .1, .5, 60, 1.5)
    assert probe.SHARES == (.01, .1, .5)
    assert probe.WORLDS['open-1000'] == ('open', 1e-3, 1000, None) and probe.WORLDS['scoped-2000'] == ('scoped', 2e-3, 1000, None)


@pytest.mark.parametrize('kw, cache, enough', [
    (dict(), 'DELETE', 'YES'),
    (dict(fill=.11, seconds=1.0), 'KEEP AND RECHECK', 'YES'),
    (dict(fill=.10, seconds=1.0), 'DELETE', 'YES'),                 # a live answer is as fast as a kept row needs to be
    (dict(fill=.51), 'DELETE', 'NO'),                               # the rows are found; a miss is still too slow
    (dict(fill=.51, seconds=1.0), 'KEEP AND RECHECK', 'NO'),
    (dict(fill=.50), 'DELETE', 'YES'),
])
def test_what_each_number_decides(kw, cache, enough):
    got = probe.decide(_pair(**kw))
    assert (got['cache'], got['enough'], got['judged'], got['skipped']) == (cache, enough, ['open-1000', 'scoped-2000'], [])
    text_ = probe.report(_pair(**kw))
    assert f'**{cache}**. {probe.MEANING[cache]}' in text_ and f'**{enough}**. {probe.ENOUGH[enough]}' in text_


def test_the_slower_tier_and_the_median_person_count():
    ws = _pair(seconds=1.0)
    ws[0]['m1'][3]['fill_s'] = .2                                   # the median person at residue only
    assert probe.decide(ws)['cache'] == 'KEEP AND RECHECK'
    ws = _pair(seconds=1.0)
    ws[0]['m1'][0]['fill_s'] = ws[0]['m1'][1]['fill_s'] = .2        # the one who sees most: said, not judged
    got = probe.decide(ws)
    assert got['cache'] == 'DELETE' and any('sees most' in n for n in got['notes'])


def _stopped(w):
    """The time box ended the writes after two of them; M1 is whole."""
    w.update(status='STOPPED (time box) before write 3 of 15', writes=w['writes'][:2])
    w['load'][-1] = (w['status'], 1.5)


BUSY_FROM_THE_START = [('starting', 1.6), ('M1: x', 1.6), ('M2: x', 1.6), ('complete', 1.6)]
BUSY_IN_M1 = [('starting', .1), ('M1: x', .1), ('M2: x', 2.6), ('complete', 1.0)]
BUSY_IN_M2 = [('starting', .1), ('M1: x', .1), ('M2: x', .1), ('complete', 2.6)]


@pytest.mark.parametrize('smaller', [False, True])
@pytest.mark.parametrize('spoil, reason, m1_stands', [
    (_stopped, 'STOPPED', True),
    (lambda w: w['writes'].pop(2), 'add_team_member is missing', True),
    (lambda w: w['m1'].pop(), 'M1 is missing', False),
    (lambda w: w.update(load=BUSY_FROM_THE_START), 'busy', False),
    (lambda w: w.update(load=BUSY_IN_M1), 'busy', False),
    (lambda w: w.update(load=BUSY_IN_M2), 'busy', True),
    (lambda w: w.update(load=[('starting', None)]), 'unknown', False),
])
def test_sabotage_a_world_that_cannot_be_trusted_is_not_judged(spoil, reason, m1_stands, smaller):
    """PERMANENT. The largest open world is spoiled: no verdict is final, whether or not a smaller open world is finished,
    the reason is named, and so is what is waited for. Its M1 still counts when only the writes are spoiled."""
    ws = _pair() + [_world('open-200', 'open', 200)] * smaller
    spoil(ws[0])
    got = probe.decide(ws)
    assert (got['cache'], got['enough']) == ('NOT DECIDED', 'YES' if m1_stands else 'NOT DECIDED')
    assert got['cache_so_far'] == ('DELETE' if smaller else 'NOT DECIDED')
    assert got['judged'] == ['open-200'] * smaller + ['scoped-2000']
    assert got['judged_m1'] == (['open-1000'] if m1_stands else ['open-200'] * smaller) + ['scoped-2000']
    assert any(x.startswith('open-1000: ') and reason in x for x in got['skipped']), got
    assert any('cache verdict waits for open-1000' in n for n in got['notes']), got
    page = probe.report(ws)
    assert ('not final: DELETE' in page) == smaller and probe.MEANING['DELETE'] not in page


def test_the_largest_world_with_a_whole_m1_says_whether_a_live_answer_is_fast_enough():
    """Its writes ran into the time box. Its slow fill is the answer, not the fast one of the smaller world."""
    ws = [_world('open-200', 'open', 200), *_pair(fill=.7, seconds=1.0)]
    _stopped(ws[1])
    got = probe.decide(ws)
    assert (got['cache'], got['enough'], got['judged_m1']) == ('NOT DECIDED', 'NO', ['open-1000', 'scoped-2000'])
    assert any('open-1000: cold fill 0.700 s' in x for x in got['why'])


@pytest.mark.parametrize('where', ['largest', 'stopped', 'busy', 'smaller', 'extra', 'other database'])
@pytest.mark.parametrize('kw', [dict(), dict(fill=.2, seconds=1.0)])
def test_sabotage_one_stale_row_anywhere_leaves_no_cache_verdict(where, kw):
    """PERMANENT. Both forms of the cache trust the rule, so neither is allowed, and every page says which write it was."""
    ws = [*_pair(**kw), _world('open-200', 'open', 200), _world('extra-team', 'team', 300, extra=True)]
    other = [dict(w, dialect='postgresql') for w in _pair(**kw)]
    assert probe.decide(ws, ws + other)['cache'] == ('KEEP AND RECHECK' if kw else 'DELETE')
    bad = {'smaller': ws[2], 'extra': ws[3], 'other database': other[1]}.get(where, ws[0])
    bad['writes'][1]['missed'] = ['u7']
    if where == 'stopped':
        _stopped(bad)
    if where == 'busy':
        bad['load'] = BUSY_FROM_THE_START
    got = probe.decide(ws, ws + other)
    assert got['cache'] == 'RULE UNSOUND'
    assert got['stale'] == [f'{bad["name"]}, {bad["dialect"]}: THE DROP RULE IS UNSOUND: add_public_issue 0 changed the answer of u7 '
                            'and kept the row']
    page = probe.report(ws + other)
    assert page.count('**RULE UNSOUND**') == 2 and not any(probe.MEANING[x] in page for x in ('DELETE', 'KEEP AND RECHECK'))


def test_only_the_largest_worlds_give_a_final_verdict_and_extra_ones_none():
    small = _world('open-200', 'open', 200, fill=.2, seconds=1.0)
    assert probe.LARGEST == {'open': 'open-1000', 'scoped': 'scoped-2000'}
    assert probe.decide([small, *_pair()])['cache'] == 'DELETE'
    for ws in ([small, _pair()[1]], [small, _world('open-1000', 'open', 1000, status='building'), _pair()[1]]):    # one not even begun
        got = probe.decide(ws)
        assert (got['cache'], got['cache_so_far']) == ('NOT DECIDED', 'KEEP AND RECHECK')
    got = probe.decide(_pair(fill=.51, seconds=1.0)[:1])                # one profile that flips is enough
    assert (got['cache'], got['enough']) == ('KEEP AND RECHECK', 'NO')
    assert probe.decide([small | dict(extra=True, world=dict(issues=9999)), *_pair()]) == probe.decide(_pair())


def test_an_unfinished_file_put_aside_does_not_hide_the_finished_one():
    """``--report DIR/*.json`` reads both."""
    aside = _world('open-1000', 'open', 1000, fill=.7)
    _stopped(aside)
    got = probe.decide([aside, *_pair()])
    assert (got['cache'], got['enough']) == ('DELETE', 'YES')


def test_a_verdict_that_hangs_on_one_kind_of_write_says_so():
    ws = _pair(fill=.2)                                                 # 100 s writes: about 90%
    ws[0]['writes'][0]['seconds'] = 1.0
    got = probe.decide(ws)
    assert got['cache'] == 'DELETE' and [n for n in got['notes'] if ' alone ' in n] == [
        'open-1000: with add_ordinary_issue alone (7%) the answer is the other one']
    assert any('one kind of write alone: from 7% (add_ordinary_issue) to ' in x for x in got['why'])


def test_a_verdict_that_hangs_on_how_often_people_search_says_so():
    notes = probe.decide(_pair(fill=.2, seconds=10.0))['notes']
    assert any('search every 600 s the answer is the other one' in n for n in notes)
    assert not probe.decide(_pair(fill=.05))['notes']


def test_a_kind_a_world_does_not_have_is_not_missing():
    ws = _pair()
    ws[0]['planned'] = [(k, 0) for k in probe.ROUTINE if k != 'add_public_issue']
    ws[0]['writes'] = [x for x in ws[0]['writes'] if x['kind'] != 'add_public_issue']
    assert probe.decide(ws)['judged'] == ['open-1000', 'scoped-2000']


def test_every_kind_weighs_the_same_and_every_target_is_used():
    w = _world('o', 'open', 1)
    extra = [dict(w['writes'][0], target=t, seconds=100.0 + t) for t in (1, 2)] + [dict(w['writes'][1], target=1, seconds=200.0)]
    w['writes'] += extra + [dict(w['writes'][0], kind='share_project_with_team', seconds=9.0)]
    seconds = [d for d, _ in probe.stream(w)]
    assert len(seconds) == 6 * len(probe.ROUTINE) and 9.0 not in seconds
    assert [seconds.count(x) for x in (101.0, 102.0, 200.0)] == [2, 2, 3]


# ---------------------------------------------------------------------------
# A whole run, on a generated world of 40 people
# ---------------------------------------------------------------------------

def _schemas(dsn) -> int:
    eng = create_engine(dsn)
    with eng.connect() as con:
        n = con.execute(text("select count(*) from pg_namespace where nspname like 'tk325\\_%'")).scalar_one()
    eng.dispose()
    return n


def test_a_small_world_from_end_to_end(tmp_path):
    """On the database the run asked for, nothing stale, and not judged: a smoke test decides nothing."""
    dsn = rdbms_dsn()
    out = tmp_path / 'w.json'
    probe.run_world('scoped-u40', out, tmp_path, dsn)
    w = json.loads(out.read_text())
    assert (w['status'], w['dialect'], w['people']) == ('complete', 'postgresql' if dsn else 'sqlite', 40)
    assert w['server'].startswith('PostgreSQL' if dsn else 'SQLite')
    assert [(m['who'], m['tier']) for m in w['m1']] == [(p, t) for t in probe.TIERS for p in ('widest', 'median')]
    assert {k for k, _ in w['planned']} == {x['kind'] for x in w['writes']} == set(probe.ROUTINE) - {'add_public_issue'}
    assert len(w['writes']) == 12 and not any(x['missed'] for x in w['writes'])
    assert sum(len(x['dropped']) for x in w['writes']) >= sum(x['changed'] for x in w['writes']) > 30
    if dsn:
        assert not _schemas(dsn)
    page = probe.report([w])
    assert 'NOT DECIDED' in page and '| scoped-u40 |' in page and 'break-even' in page


def test_a_killed_run_keeps_every_finished_step(tmp_path):
    """Kill -9 in the middle of the writes: the file is whole JSON with M1 and the writes done so far."""
    out = tmp_path / 'w.json'
    child = subprocess.Popen([sys.executable, '-m', 'benchmarks.tk335_cache_probe', '--world', 'open-u40', '--out', str(out),
                              '--workdir', str(tmp_path)], cwd=probe.ROOT, stdout=subprocess.DEVNULL)
    try:
        until = time.monotonic() + 120
        while time.monotonic() < until and child.poll() is None:
            if out.exists() and len(json.loads(out.read_text())['writes']) >= 2:
                break
            time.sleep(0.02)
    finally:
        child.kill()
        rc = child.wait()
    w = json.loads(out.read_text())
    assert rc == -signal.SIGKILL and w['status'].startswith('M2: write') and len(w['m1']) == 4 and len(w['writes']) >= 2


def test_all_keeps_finished_worlds_and_puts_unfinished_ones_aside(tmp_path):
    """The time box lets nothing start after it, a second run starts the world again, and the first file is still there."""
    dsn = rdbms_dsn()

    def run(limit):
        return probe.run_all(['scoped-u40'], tmp_path, dsn, limit, 6000, 0, idle_wait_s=0)
    # A box of 0 is over before the first write, and half of it more is over too: killed, or stopped by itself.
    [w] = run(0.0)
    assert w['status'].startswith('STOPPED') and not w['writes']
    [w] = run(300.0)
    assert w['status'] == 'complete'
    assert json.loads((tmp_path / 'scoped-u40.partial-1.json').read_text())['status'].startswith('STOPPED')
    stamp = (tmp_path / 'scoped-u40.json').stat().st_mtime_ns
    assert run(300.0) == [json.loads((tmp_path / 'scoped-u40.json').read_text())]
    assert (tmp_path / 'scoped-u40.json').stat().st_mtime_ns == stamp
    if dsn:
        assert not _schemas(dsn)
    with pytest.raises(SystemExit, match='use another --outdir'):
        probe.run_all(['scoped-u40'], tmp_path, None if dsn else 'postgresql://nowhere/x', 1, 1, 0)


def test_the_page_after_all_covers_the_files_put_aside(tmp_path, monkeypatch, capsys):
    """A stale row that a stopped run saw is still on the page after the world was run again and finished."""
    aside = _world('open-1000', 'open', 1000)
    _stopped(aside)
    aside['writes'][1]['missed'] = ['u7']
    for name, w in (('open-1000.partial-1', aside), *((w['name'], w) for w in _pair())):
        (tmp_path / f'{name}.json').write_text(json.dumps(w))
    monkeypatch.delenv('TK335_DSN', raising=False)
    assert probe.main(['--all', '--worlds', 'open-1000', 'scoped-2000', '--outdir', str(tmp_path)]) == 0      # both kept: nothing runs
    assert '**RULE UNSOUND**' in capsys.readouterr().out
