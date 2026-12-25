"""The ``BitmapStore`` cells of benchmarks/atlassian_scale_bench.py measure and decide what they say.

Their numbers decide what is built next (docs/tk332-finish-plan-2026-12-23.md section 6), so: the cell
runs whole at a tiny size, every answer is compared with ``SetEngine``, a damaged view is seen, what one
lookup reads is written out by hand, and every row of the verdict is seen to flip and to refuse.
SQLite, a file; PostgreSQL too when ``ZANZIBAR_TEST_DSN`` is set. No time in here is evidence.

Sabotages, each a change of one place in the benchmark in a copy of the tree, on SQLite (RUN 2026-12-24, literal):

- a ``SetEngine`` opened beside the cell: ``AssertionError: a SetEngine beside the bitmaps``
- load, memory and ``decides`` left out of the records: ``KeyError: 'decides'``
- the database left behind: ``assert not [PosixPath('.../db/jira-open-0.0002-0-bitmap-1798118140283497536.sqlite')]``
  and on PostgreSQL the schema: ``assert not ['tk325_1798120429294462140']``
- a failed check only logged: ``assert (0 == 1)``
- ``differences()`` finds none: ``assert (1, {False, True}) == (0, {True})``
- the referee is the bitmap store itself: ``assert 0 == 1  +  where 0 = len([])``
- the reverse answer loses "everyone, but": ``{'equals the set engine': False, 'equals the oracle': True, ...}``
- statements not counted, and a clock that stops before the call ends: ``assert (1, {False, True}) == (0, {True})``
- rows read counted once per call: ``assert (1 == 5)`` and ``assert 1 == (-69 + 300)``
- the filter query without its filter: ``At index 4 diff: 'T5' != 'T0'``
- a new ``Table`` for every query, which the statement cache keeps: ``assert (0 == 0 and 31 == 30)``
- taking back an add that was there removes the tuple: ``assert ([] == [] and 3 == 2)``
- "first mention" builds the shipped order: ``At index 1 diff: 'T2' != 'T1'``; the shipped one never comes back: ``'T1' != 'T2'``
- the forced ways of reading change nothing: ``assert 71 == (1 + 300)``
- earlier runs of another world count: ``At index 0 diff: {'ghost0': {92168}, ...} != {}``
- the free-memory floor ignored: ``subprocess.TimeoutExpired``
- the writer beside the lookups writes nothing: ``assert 0 > 0`` (on PostgreSQL too)
- a verdict at any size, from a busy machine, or after a failed check: ``assert (12 == 12 and False)``
- the pin bar at 1 s: ``assert 'none' == 'BUILD a pin for this relation'``; live ranges on bytes alone: ``assert 'MEASURE a vi...' == 'no'``
- the last lookup of a person instead of the first: ``assert {'pins': 'BUI...'} == {'pins': 'non...'}``
- an old run of the same cell mixed in: PASSED at first, so the count of undecided rows was added; then
  ``assert 0 == 11``

What a second agent broke unseen, and the checks that came of it (same way, RUN 2026-12-24, literal):

- an engine whose writes do nothing, one that leaves the view behind and one that loses its commit all finished with exit 0 and a
  write time. Now exit 1, ``a write is not all in the database when it returns``, and the control ``equals the set engine, while
  writes are applied`` says ``{'the stored tuples are not the ones written': 0, 'the writes change no answer of': ['check', ...]}``
- that look goes through a read of the store, which first brings the view up to date: ``assert (0 == 1)``
- it does not compare the watermark: ``At index 1 diff: 'add: the bitmap by object' != 'the log ends at 3, the view at 2, the token is 3'``
- it does not see the object side: ``At index 0 diff: ['add: the tuple', 'add: the bitmap by subject', 'add: the log row of its token', ...``
- the control accepts writes that change no answer: ``assert {'the stored ...s written': 0} == {'the stored ...', 'reverse']}``
- ``check`` not held against ``check_many``: ``AssertionError: check  assert {'check and c...any disagree'} <= set()``
- the answers of the warm rounds are not looked at: the same line
- a read without a statement is fine: ``check_many  assert {'a surface a...the database'} <= {'a surface a...und a change'}``
- nobody asks while the person is gone: ``check  assert {'a surface a...the database'} <= {'check answe...the database'}``
- pages not held against the lookup: ``lookup_page  assert {'a surface a...r repeat one'} <= {'a surface a...und a change'}``
- the second page ignores its cursor: ``assert (1, [{'cell':...', ...}, ...]) == (0, [])``
- ``load_max`` is only the load now: ``At index 1 diff: 0.4 != 3.5``; ``idle()`` never waits: ``assert ([] == [2.0, 2.0, 2.0]``
- the free-disk floor ignored: ``subprocess.TimeoutExpired``; ``settle_db`` does nothing: ``assert 24752 == 0``
- ``p50_s`` is the minimum: ``assert {'first_s': 8...reps': 5, ...} == {'first_s': 8...reps': 5, ...}``
- ``translate_s`` keeps the app's part: ``assert (1.0, 3.0, 1.0, 2.0, []) == (1.0, 3.0, 1.0, 1.0, [])``
- an add of a tuple that was there counts as a write: ``... True and (2, 1) == (1, 1)``; BEGIN counts as a statement: ``assert 4 == 3``
"""
from __future__ import annotations

import copy
import itertools
import json
import os
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest
from sqlalchemy import create_engine, delete, event, text
from sqlmodel import Session

from benchmarks import atlassian_scale_bench as bench
from benchmarks import atlassian_scale_gen as gen
from tests.dbengine import rdbms_dsn, shared_engine
from zanzibar.setengine import RoaringSets, SetEngine

pytestmark = pytest.mark.filterwarnings('ignore::zanzibar.UnprovenExtensionWarning')

SMALL = {'jira': '0.0002', 'confluence': '0.0002'}


@pytest.fixture(autouse=True)
def _no_watchdog_outlives_its_test():
    """A test that builds a cell itself has no ``main`` to stop its watchdog."""
    yield
    bench.Watchdog.stop_all()


def _argv(tmp_path, *more) -> list:
    dsn = rdbms_dsn()
    return ['--out', str(tmp_path / 'out.jsonl'), '--dbdir', str(tmp_path / 'db'), '--users', '80', '--checks', '700', '--check-rounds', '1',
            '--write-reps', '2', '--lookup-reps', '1', '--free-floor-mb', '1', '--disk-floor-mb', '1',
            *(['--db', 'pg', '--dsn', dsn] if dsn else []), *more]


def _main(monkeypatch, tmp_path, *more) -> tuple[int, list]:
    monkeypatch.setattr(sys, 'argv', ['bench', *_argv(tmp_path, *more)])
    rc = bench.main()
    return rc, _records(tmp_path)


def _records(tmp_path) -> list:
    return [json.loads(line) for line in (tmp_path / 'out.jsonl').read_text().splitlines()]


def _left_behind(tmp_path) -> list:
    """Databases a run did not clean up."""
    if not rdbms_dsn():
        return list((tmp_path / 'db').iterdir())
    eng = create_engine(rdbms_dsn())
    with eng.connect() as c:
        got = list(c.execute(text("select nspname from pg_namespace where nspname like 'tk325%'")).scalars())
    eng.dispose()
    return got


# ---------------------------------------------------------------------------
# A whole cell, and the controls
# ---------------------------------------------------------------------------

TIMED = ('bitmap_build', 'bitmap_open', 'bitmap_lookup', 'bitmap_scan', 'bitmap_names', 'checks', 'bitmap_check_many', 'bitmap_page',
         'bitmap_reverse', 'bitmap_sql', 'bitmap_beside_writer', 'write')


@pytest.mark.parametrize('world', ['jira', 'confluence'])
def test_a_cell_measures_everything_and_holds_no_set_engine(world, monkeypatch, tmp_path):
    """Every part ran; beside every time stand its statements, what came back, the load and what the
    number decides; the database is gone afterwards; and nothing built a ``SetEngine``."""
    shared_engine(tmp_path, 'unused.sqlite').dispose()

    def refuse(*_a, **_k):
        raise AssertionError('a SetEngine beside the bitmaps')
    monkeypatch.setattr(bench, 'SetEngine', refuse)
    monkeypatch.setattr('zanzibar.setengine.engine.SetEngine.__init__', refuse)
    rc, recs = _main(monkeypatch, tmp_path, '--backend', 'bitmap', '--world', world, '--scale', SMALL[world])
    assert (rc, [r for r in recs if r['phase'] == 'assertion_failed']) == (0, [])
    assert {r['phase'] for r in recs} >= {*TIMED, 'seed', 'db', 'idle', 'bitmap_reference', 'done'}
    assert {r['dialect'] for r in recs if r['phase'] != 'start'} == {'postgresql' if rdbms_dsn() else 'sqlite'}
    for r in recs:
        if r['phase'] not in TIMED:
            continue
        assert r['decides'] == bench.DECIDES[r['phase']]
        assert r['load_max'] >= r['load'] >= 0 and r['rss_peak_mb'] >= r['rss_now_mb'] > 0
        for part in {'bitmap_scan': [r.get('as_shipped')], 'bitmap_beside_writer': r.get('subjects')}.get(r['phase'], [r]):
            counted = part['statements']
            assert (counted if isinstance(counted, int) else counted.get('p50') or counted['all']['p50']) > 0, r
            size = {'bitmap_build': 'rows', 'bitmap_lookup': 'visible', 'bitmap_scan': 'visible', 'checks': 'n_checks', 'write': 'tuples',
                    'bitmap_open': 'statements', 'bitmap_beside_writer': 'reps'}.get(r['phase'], 'result_size')
            assert part[size] is not None and part[size] != {}
    assert [r['kind'] for r in recs if r['phase'] == 'bitmap_build'] == ['first', 'rebuild_first_mention', 'rebuild_schema_order']
    assert {r['order'] for r in recs if r['phase'] == 'bitmap_lookup'} == {'schema', 'first_mention'}
    assert next(r for r in recs if r['phase'] == 'bitmap_beside_writer')['writes_meanwhile'] > 0
    settings = next(r for r in recs if r['phase'] == 'db')['settings']
    assert rdbms_dsn() or (settings['journal_mode'], settings['synchronous']) == ('wal', 1)
    assert not _left_behind(tmp_path)
    page = bench.bitmap_report(tmp_path / 'out.jsonl')
    assert 'finished' in page and 'NOT DECIDED: f=0.0002' in page


@pytest.mark.parametrize('world', ['jira', 'confluence'])
def test_the_controls_pass_and_all_of_them_ran(world, monkeypatch, tmp_path):
    shared_engine(tmp_path, 'unused.sqlite').dispose()
    truths = []
    monkeypatch.setattr(bench, 'SetEngine', lambda *a, **k: truths.append(SetEngine(*a, **k)) or truths[-1])
    rc, recs = _main(monkeypatch, tmp_path, '--mode', 'controls-bitmap', '--world', world, '--scale', SMALL[world],
                     '--checks', '150', '--control-reverse', '25', *(['--seed', '17'] if world == 'jira' else []))
    ran = {r['name']: r['passed'] for r in recs if r['phase'] == 'control'}
    assert (rc, set(ran.values())) == (0, {True}), ran
    assert list(ran) == [
        'equals the set engine', 'equals the oracle', 'equals the set engine, names in the order of first mention',
        'equals the set engine, after writes that were taken back', 'equals the set engine, while writes are applied', 'sees rows lost from the lookup side',
        'sees rows lost from the check side', 'equals the set engine, rebuilt after the damage',
        'a delay per statement shows in the times', 'the cell saw nothing wrong']
    assert len(truths) == 4                         # the referee is the other engine: once, and before, during and after the writes
    # A public ticket is visible to user:*: "everyone, but". One is in the sample, or that form goes unread.
    assert world != 'jira' or {r['covers_all'] > 0 for r in recs if 'covers_all' in r} == {True}
    assert not _left_behind(tmp_path)


def test_a_cell_with_a_wrong_answer_says_so_and_decides_nothing(monkeypatch, tmp_path):
    """The cell has no referee in memory: ``check`` (object side) against the lookups (subject side)."""
    shared_engine(tmp_path, 'unused.sqlite').dispose()
    from zanzibar.bitmapengine import BmObj
    build = bench.BitmapCell.build

    def damaged(self, kind):
        build(self, kind)
        with self.eng.begin() as c:
            c.execute(delete(BmObj.__table__).where(BmObj.__table__.c.relation == 'project'))
    monkeypatch.setattr(bench.BitmapCell, 'build', damaged)
    rc, recs = _main(monkeypatch, tmp_path, '--backend', 'bitmap', '--world', 'jira', '--scale', SMALL['jira'], '--pass', 'reads')
    wrong = {r['where'] for r in recs if r['phase'] == 'assertion_failed'}
    assert rc == 1 and {'check_many and the SQL filter disagree', 'a row is shown that check refuses'} <= wrong
    assert any(w.startswith('checks: degenerate check mix') for w in wrong)
    assert {v['verdict'].split(': ')[1] for v in bench.bitmap_verdicts(recs)} == {'the run failed its own check'}
    assert not any(r['phase'] == 'write' for r in recs)             # --pass reads


def _writes_nothing(monkeypatch, S, sb):
    token = itertools.count(10**6)
    monkeypatch.setattr(S, 'add_tuple', lambda self, *a: next(token))
    monkeypatch.setattr(S, 'remove_tuple', lambda self, *a: next(token))


def _leaves_the_view_behind(monkeypatch, S, sb):
    def write(self, op, *raw):
        s = self.session
        sb.lock_source(s, self.store_id)
        view, header = self._lock_view(s)
        self._apply_log(view, header.watermark)
        getattr(self._schema.admission, 'admit_add' if op == 'ADD' else 'admit_remove')(view, *raw)
        token = self._store_tuple(op, *raw)
        s.commit()
        return token
    monkeypatch.setattr(S, '_write', write)


def _loses_the_commit(monkeypatch, S, sb):
    write, commit = S._write, sb.commit_owned

    def lost(self, *a):
        sb.commit_owned = lambda s: s.rollback()
        try:
            return write(self, *a)
        finally:
            sb.commit_owned = commit
    monkeypatch.setattr(S, '_write', lost)


_ALL = ['add: the tuple', 'add: the bitmap by subject', 'add: the bitmap by object', 'add: the log row of its token']


@pytest.mark.parametrize('engine, lacks, end', [(_writes_nothing, _ALL, 'it sent no statement'),
                                                (_leaves_the_view_behind, _ALL[1:3], 'the log ends at 3, the view at 2, the token is 3'),
                                                (_loses_the_commit, _ALL, 'the log ends at 0, the view at 0, the token is ')])
def test_an_engine_that_skips_a_part_of_a_write_is_no_fast_engine(engine, lacks, end, monkeypatch, tmp_path):
    """All its writes are taken back, and a read brings a late view up to date: only a look at the tables
    straight after the write can tell. ``bitmap_verdicts`` then decides nothing."""
    from zanzibar.store import bitmap as sb
    shared_engine(tmp_path, 'unused.sqlite').dispose()
    writes = bench.BitmapCell.writes

    def one(self):
        engine(monkeypatch, sb.BitmapStore, sb)
        try:
            writes(self)
        except ValueError:                      # taking back what never was
            pass
    monkeypatch.setattr(bench.BitmapCell, 'writes', one)
    rc, recs = _main(monkeypatch, tmp_path, '--backend', 'bitmap', '--world', 'jira', '--scale', SMALL['jira'], '--pass', 'writes')
    red = [r for r in recs if r['phase'] == 'assertion_failed']
    assert rc == 1 and red[0]['where'] == 'a write is not all in the database when it returns'
    assert red[0]['op'] == 'add_issue(3 tuples)'
    missing = list(dict.fromkeys(red[0]['missing']))
    assert missing[:len(lacks)] == lacks and missing[-1].startswith(end) and all(m.startswith('the log ends') for m in missing[len(lacks):-1])
    assert {v['verdict'].split(': ')[1] for v in bench.bitmap_verdicts(recs)} == {'the run failed its own check'}


def _small_cell(monkeypatch, tmp_path, world: str):
    """A cell that is seeded, built and open, with its questions."""
    shared_engine(tmp_path, 'unused.sqlite').dispose()
    got: list = []
    with monkeypatch.context() as m:
        m.setattr(bench, 'run_cell', lambda a: got.append(a) or 0)
        m.setattr(sys, 'argv', ['bench', *_argv(tmp_path, '--backend', 'bitmap', '--world', world, '--scale', SMALL[world], '--lookup-reps', '2')])
        bench.main()
    a = got[0]
    (tmp_path / 'db').mkdir(exist_ok=True)
    w = gen.make_world(world, a.scale, n_users=a.users)
    log = bench.Log(tmp_path / 'out.jsonl', dict(id='c'))
    cell = bench.BitmapCell(a, w, log, bench.Watchdog(log, 1e9, 1e9, None), bench.make_target(a, tmp_path / 'db'))
    cell.seed()
    cell.build('first')
    cell.open()
    bench.fill_app_table(cell.eng, world, cell.n_objects)
    cell.sigs = {}
    return cell, (gen.jira_queries if world == 'jira' else gen.confluence_queries)(w, n_checks=a.checks)


def test_a_run_that_raises_leaves_no_watchdog(monkeypatch, tmp_path):
    """A left watchdog keeps its last deadline and ends the whole test process with ``os._exit(3)`` and
    no message (gate run 51650215457: ``tests (3)`` and ``postgres``, about 15 minutes later).

    Sabotage (RUN 2026-12-24): ``main`` without its ``finally`` -> ``assert [<Watchdog(...)>] == []``."""
    def broken(self, *_a, **_k):
        self.wd.set_phase('fresh', 900.0)
        raise RuntimeError('broken cell')
    monkeypatch.setattr(bench.BitmapCell, 'seed', broken)
    with pytest.raises(RuntimeError, match='broken cell'):
        _main(monkeypatch, tmp_path, '--backend', 'bitmap', '--world', 'jira', '--scale', SMALL['jira'])
    assert [x for x in threading.enumerate() if isinstance(x, bench.Watchdog)] == []


def test_a_cell_sees_wrong_answers_and_answers_from_memory(monkeypatch, tmp_path):
    """No ``SetEngine`` beside a cell, so its parts have to catch each other. ``remembers``: the surface
    answers from a dict. The others are wrong now and then."""
    from zanzibar.store.bitmap import BitmapStore
    cell, qs = _small_cell(monkeypatch, tmp_path, 'jira')
    pair = [next(x for x in qs['lookups'] if x[0] == label) for label in ('typical', 'heavy')]

    parts = dict(lookups=lambda: cell.lookups(pair), reverse=lambda: cell.reverse(qs['reverses'][:10]), fresh=lambda: cell.fresh(pair[0][1]),
                 checks=lambda: cell.compare_checks(bench.phase_checks(cell.store, qs['checks'], cell.w, cell.log, cell.wd, None, 1), qs['checks']))

    def run(*only) -> set:
        cell.wrong.clear()
        for part in only or parts:
            parts[part]()
        return set(cell.wrong)

    def remembers(name):
        ask, known = getattr(BitmapStore, name), {}

        def answer(self, *a, **k):
            key = repr((a, sorted((x, str(getattr(y, 'source', y))) for x, y in k.items())))
            if key not in known:
                known[key] = ask(self, *a, **k)
            return known[key]
        return name, answer

    def every(n, name, bad):
        ask, i = getattr(BitmapStore, name), itertools.count(1)

        def answer(self, *a, **k):
            got = ask(self, *a, **k)
            return got if next(i) % n else bad(got)
        return name, answer
    silent = 'a timed read sent no statement: its answer is not from the database'
    stale = 'a surface answers wrongly around a change'
    try:
        assert run() == set()
        for (name, answer), only, says in [
                (remembers('check'), ('checks', 'fresh'), {'check answers without asking the database', stale}),
                (remembers('check_many'), ('lookups', 'fresh'), {silent, stale}),
                (remembers('lookup_page'), ('lookups', 'fresh'), {silent, stale}),
                (remembers('lookup_reverse_bitmap'), ('fresh',), {stale}),
                (remembers('lookup_bitmap'), ('lookups', 'fresh'), {silent, 'a lookup did not notice that the person left the organization'}),
                (every(97, 'check', lambda got: not got), ('checks',), {'check and check_many disagree'}),
                (every(1000, 'check', lambda got: not got), ('checks',), {'check and check_many disagree'}),       # after the first round
                (every(1, 'lookup_page', lambda got: got._replace(names=got.names[1:])), ('lookups', 'fresh'), {'the first two pages miss a name or repeat one', stale})]:
            with monkeypatch.context() as m:
                m.setattr(BitmapStore, name, answer)
                assert says <= run(*only), name
        with monkeypatch.context() as m:                    # the second page is the first one again
            page = BitmapStore.lookup_page
            m.setattr(BitmapStore, 'lookup_page', lambda self, *a, cursor=None, **k: page(self, *a, **k))
            assert run('lookups') == {'the first two pages miss a name or repeat one'}
        with monkeypatch.context() as m:                    # "who can see this" loses a person
            m.setattr(bench.BitmapCell, 'can_see', lambda self, *a, see=bench.BitmapCell.can_see: (lambda n, e: (set(sorted(n)[1:]), e))(*see(self, *a)))
            assert 'the same "who can see this" twice, two answers' in run('reverse')
        assert run('lookups', 'fresh') == set()             # and every change was taken back
    finally:
        cell.close()
        cell.target.cleanup()


def test_the_control_with_applied_writes_needs_them_to_change_an_answer(monkeypatch, tmp_path):
    """It compares the stores while one write of every kind is applied. A store that wrote nothing agrees
    with the referee, so the stored tuples and the referee's own answers must have moved."""
    from zanzibar.store import bitmap as sb
    cell, qs = _small_cell(monkeypatch, tmp_path, 'jira')
    try:
        cell.a.write_reps = 1
        cell.writes()
        assert not cell.wrong and bench.judge_applied_writes(cell, qs) == {}
        with cell.eng.begin() as c:
            c.execute(delete(bench.app_table()).where(bench.app_table().c.key == 'TW0'))
        with monkeypatch.context() as m:
            _writes_nothing(m, sb.BitmapStore, sb)
            wrong = bench.judge_applied_writes(cell, qs)
        assert wrong == {'the stored tuples are not the ones written': 0,
                         'the writes change no answer of': ['check', 'check_many', 'lookup', 'page', 'sql', 'reverse']}
    finally:
        cell.close()
        cell.target.cleanup()


@pytest.mark.parametrize('floor, wall', [('--free-floor-mb', 'free_memory'), ('--disk-floor-mb', 'free_disk')])
def test_a_run_short_of_memory_or_disk_stops_and_keeps_what_it_has(floor, wall, tmp_path):
    """The floor is on the MACHINE's free memory: a server's is not in this process."""
    shared_engine(tmp_path, 'unused.sqlite').dispose()
    root = Path(bench.__file__).parent.parent
    run = subprocess.run([sys.executable, '-m', 'benchmarks.atlassian_scale_bench', *_argv(tmp_path, '--backend', 'bitmap', '--world', 'jira'),
                          '--scale', '0.001', '--checks', '20000', floor, '1e9'],
                         cwd=root, env=dict(os.environ, PYTHONPATH=f'{root}{os.pathsep}{root / "src"}'), capture_output=True, text=True, timeout=300)
    recs = _records(tmp_path)
    if rdbms_dsn():
        eng = create_engine(rdbms_dsn(), isolation_level='AUTOCOMMIT')
        with eng.connect() as c:
            c.execute(text(f"drop schema {next(r['schema'] for r in recs if r['phase'] == 'db')} cascade"))
        eng.dispose()
    assert run.returncode == 3, run.stderr[-2000:]
    assert [r['wall'] for r in recs if r['phase'] == 'wall'] == [wall] and recs[0]['phase'] == 'start'
    assert len(recs) > 2 and not any(r['phase'] == 'done' for r in recs)
    assert f'STOPPED by {wall} in ' in bench.bitmap_report(tmp_path / 'out.jsonl')


# ---------------------------------------------------------------------------
# The clock, the load and the state of the database
# ---------------------------------------------------------------------------

class _Clock:
    """One second passes at every look, and as many as a caller sleeps."""

    def __init__(self):
        self.now, self.slept = 0.0, []

    def perf_counter(self) -> float:
        self.now += 1.0
        return self.now
    monotonic = perf_counter

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)


def _bare_cell(tmp_path, **a):
    cell = object.__new__(bench.BitmapCell)
    cell.a, cell.wd, cell.stmts = types.SimpleNamespace(**a), types.SimpleNamespace(set_phase=lambda *_a, **_k: None), types.SimpleNamespace(n=0)
    cell.log, cell.wrong, cell.max_load = bench.Log(tmp_path / 'out.jsonl', dict(id='c')), [], 0.0
    return cell


def test_the_load_of_a_record_is_the_highest_since_the_one_before(monkeypatch, tmp_path):
    """Another program that ran in the middle of a measurement and is gone at its end still counts."""
    cell, now = _bare_cell(tmp_path), [0.2]
    monkeypatch.setattr(bench, 'load1', lambda: now[0])
    looks = iter([(False, 3.5), (False, 0.4), (True, 0.4)])

    def wait(_seconds) -> bool:                 # what the poller sees, second by second
        over, now[0] = next(looks)
        return over
    cell.stop = types.SimpleNamespace(wait=wait)
    cell._poll()
    first, second = cell._live(), cell._live()
    assert (first['load'], first['load_max'], second['load_max']) == (0.4, 3.5, 0.4)
    now[0] = None
    assert cell._live()['load_max'] is None


def test_a_cell_waits_for_a_quiet_machine_but_not_for_ever(monkeypatch, tmp_path):
    clock = _Clock()
    monkeypatch.setattr(bench, 'time', clock)
    load = iter([3.0, 2.0, 1.51, 1.5])
    monkeypatch.setattr(bench, 'load1', lambda: next(load))
    cell = _bare_cell(tmp_path, idle_wait=900)
    cell.max_load = 3.0
    cell.idle()
    assert clock.slept == [2.0] * 3 and cell.max_load == 0.0 and _records(tmp_path)[-1]['waited_s'] > 0
    monkeypatch.setattr(bench, 'load1', lambda: 9.0)
    clock.slept.clear()
    cell.a.idle_wait = 5
    cell.idle()
    assert 0 < len(clock.slept) < 6


def test_a_time_is_the_median_and_the_apps_own_part_is_taken_out(monkeypatch, tmp_path):
    """By hand: a call costs a second (two looks at the clock); with ids three, one of them the app's."""
    clock = _Clock()
    monkeypatch.setattr(bench, 'time', clock)
    cell = _bare_cell(tmp_path, lookup_reps=5, call_cap=1)
    cost = iter([7, 1, 2, 9, 3])

    def work():
        clock.now += next(cost)
        cell.stmts.n += 1
    assert cell.repeat(work)[0] == dict(first_s=8.0, p50_s=4.0, max_s=10.0, reps=5, statements=1)
    answer = types.SimpleNamespace(bitmap=lambda: [1, 2], unmapped=())

    def lookup(_user, ids=None):
        cell.stmts.n += 1
        if ids is not None:
            assert ids.resolve(['T4', 'T7']) == {'T4': 4, 'T7': 7}
        return answer
    cell.lookup, cell.prefix = lookup, 'T'
    cell.names([('heavy', 'h')])
    got = _records(tmp_path)[-1]
    assert (got['plain_p50_s'], got['p50_s'], got['resolve_s'], got['translate_s'], cell.wrong) == (1.0, 3.0, 1.0, 1.0, [])


def test_a_database_is_settled_before_it_is_timed(tmp_path):
    """SQLite: the log is empty and there are statistics. PostgreSQL: the table was vacuumed and analyzed."""
    if rdbms_dsn():
        shared_engine(tmp_path, 'unused.sqlite').dispose()
        eng = create_engine(rdbms_dsn())
    else:
        eng = bench.make_engine(tmp_path / 's.sqlite', wal=True)
    with eng.begin() as c:
        c.execute(text('create table bench_settle (x integer primary key, y integer)'))
        c.execute(text('create index bench_settle_y on bench_settle (y)'))
        c.execute(text('insert into bench_settle values (1, 1), (2, 2), (3, 2)'))
    try:
        assert rdbms_dsn() or (tmp_path / 's.sqlite-wal').stat().st_size > 0
        assert bench.settle_db(eng) >= 0
        with eng.connect() as c:
            if rdbms_dsn():
                assert tuple(c.execute(text("select reltuples, relallvisible from pg_class where relname = 'bench_settle'")).one()) == (3, 1)
            else:
                assert (tmp_path / 's.sqlite-wal').stat().st_size == 0
                assert c.execute(text("select stat from sqlite_stat1 where idx = 'bench_settle_y'")).scalar_one() == '3 2'
    finally:
        with eng.begin() as c:
            c.execute(text('drop table bench_settle'))
        eng.dispose()


# ---------------------------------------------------------------------------
# What it counts
# ---------------------------------------------------------------------------

SCHEMA = '''
type user
type group
  relations
    define member: [user]
type project
  relations
    define viewer: [user, group#member]
type ticket
  relations
    define project: [project]
    define can_view: viewer from project
'''


def _hand_cell(tmp_path):
    """alice is in g; g views P1 and P2, alice herself views P2; T0..T3 in P1, T4 in P2, T5 in P3."""
    from zanzibar.store.bitmap import BitmapStore
    eng = shared_engine(tmp_path, 'hand.sqlite')
    cell = object.__new__(bench.BitmapCell)
    cell.eng, cell.sess, cell.obj, cell.prefix, cell.n_objects = eng, Session(eng), 'ticket', 'T', 6
    cell.a = type('A', (), dict(lookup_reps=1))
    cell.stmts = bench.Stmts(eng)
    cell.store = BitmapStore(cell.sess, bench.STORE, schema=SCHEMA)
    for t in [('user:alice', 'member', 'group:g'), ('group:g#member', 'viewer', 'project:P1'), ('group:g#member', 'viewer', 'project:P2'),
              ('user:alice', 'viewer', 'project:P2'), *((f'project:P{p}', 'project', f'ticket:T{i}') for i, p in enumerate((1, 1, 1, 1, 2, 3)))]:
        cell.store.add_tuple(*t)
    bench.fill_app_table(eng, 'jira', 6)
    return cell


def test_rows_read_by_hand_and_the_sql_filter(tmp_path):
    """alice's lookup reads her two rows (member of g; viewer of P2), g's row (viewer of P1, P2) and
    the tickets of P1 and of P2: five rows."""
    cell = _hand_cell(tmp_path)
    seen = cell.lookup('alice')
    read = cell.rows_read('alice')
    assert read['rows_read'] == 5 and read['bytes_read'] == sum(
        len(RoaringSets.serialize(RoaringSets.new(range(n)))) for n in (1, 1, 2, 4, 1))
    assert len(seen.bitmap()) == 5
    assert cell.sql(seen, 'count') == 5
    shapes = len(cell.eng._compiled_cache)
    assert cell.sql(cell.lookup('bob'), 'count') == 0 and len(cell.eng._compiled_cache) == shapes
    assert cell.sql(seen, ['T0', 'T5', 'T4']) == {'T0', 'T4'}
    newest = sorted(range(5), key=lambda i: i * 2654435761 % 4294967296, reverse=True)
    assert cell.sql(seen, 'newest') == [f'T{i}' for i in newest] and newest != sorted(newest) != newest[::-1]
    assert type(cell.store.ops) is not bench.CountingOps
    cell.sess.close()
    cell.eng.dispose()


def test_the_two_forced_ways_of_reading_do_read_that_way(tmp_path):
    """alice views 70 of 300 projects, a ticket in each: 70 rows by name, or the family's 300. Shipped: under a quarter, by name."""
    from zanzibar.bitmapengine import evaluator
    from zanzibar.setengine.models import RelationTuple
    from zanzibar.store import save_schema
    from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
    eng = shared_engine(tmp_path, 'scan.sqlite')
    cell = object.__new__(bench.BitmapCell)
    cell.obj, cell.sess = 'ticket', Session(eng)
    save_schema(cell.sess, 'x', SCHEMA, frozenset())
    cell.sess.add_all([RelationTuple(store_id='x', subject_predicate='...', subject_type=st, subject_name=sn, relation=r, object_type=ot, object_name=on)
                       for i in range(300) for st, sn, r, ot, on in [('project', f'P{i}', 'project', 'ticket', f'T{i}'),
                                                                     ('user', 'alice' if i < 70 else 'bob', 'viewer', 'project', f'P{i}')]])
    cell.sess.commit()
    build_bitmap_view(cell.sess, 'x')
    cell.store = BitmapStore(cell.sess, 'x')
    base = cell.rows_read('alice')['rows_read'] - 70
    with bench.scan_fraction(0.0):
        assert cell.rows_read('alice')['rows_read'] == base + 300
    with bench.scan_fraction(2.0):
        assert cell.rows_read('alice')['rows_read'] == base + 70
    assert 0 < base < 5 and evaluator._SCAN_FRACTION == 0.25
    cell.sess.close()
    eng.dispose()


def test_statements_and_tuples_are_counted_and_a_revert_leaves_the_world_alone(tmp_path):
    """``g`` views P2 already: that add writes nothing, so its revert must not take the tuple away."""
    cell = _hand_cell(tmp_path)
    with cell.eng.connect() as c:                       # what opens a transaction is not counted
        assert cell.call(lambda: [c.execute(text('select 1')).all() for _ in range(3)])[1] == 3
    sent: list = []
    event.listen(cell.eng, 'before_cursor_execute', lambda _c, _cur, statement, *_a: sent.append(statement.split()[0].upper()))
    assert cell.call(lambda: cell.store.watermark())[1] == 1 and sent[0] == ('SET' if rdbms_dsn() else 'BEGIN') and len(sent) == 2
    writer = bench.Writer('bitmap', cell.store, cell.sess)
    writer.stmts = cell.stmts
    there, new = ('member', 'group', 'g', 'viewer', 'project', 'P2'), ('...', 'user', 'bob', 'member', 'group', 'g')
    writer.apply([('add', there), ('add', new)])
    assert writer.noops == [there] and cell.store.check(*new) and (cell.stmts.tuples, cell.stmts.already) == (1, 1)
    assert bench.not_landed(cell.eng, writer.last, writer.token) == [] and [t is None for _, _, t in writer.last] == [True, False]
    writer.apply([('remove', there), ('remove', new)])
    assert writer.noops == [] and cell.stmts.tuples == 2                    # the skipped one is no write
    assert not cell.store.check(*new)
    assert cell.store.lookup_reverse_bitmap('viewer', 'project:P2', subject_type='group', subject_predicate='member').bitmap()
    cell.sess.close()
    cell.eng.dispose()


def test_the_order_of_first_mention_is_the_one_before_grouping(tmp_path):
    """The tickets come in turns from two projects: with the schema's order each project is a run."""
    from zanzibar.bitmapengine import BmEntity
    from zanzibar.store import save_schema
    from zanzibar.store.bitmap import build_bitmap_view
    from zanzibar.setengine.models import RelationTuple
    eng = shared_engine(tmp_path, 'order.sqlite')
    e = BmEntity.__table__
    with Session(eng) as s:
        save_schema(s, 'o', SCHEMA, frozenset())
        s.add_all([RelationTuple(store_id='o', subject_predicate='...', subject_type='project', subject_name=f'P{i % 2}', relation='project',
                                 object_type='ticket', object_name=f'T{i}') for i in range(6)])
        s.commit()

        def order() -> list:
            return list(s.execute(e.select().with_only_columns(e.c.name).where(e.c.store_id == 'o', e.c.type == 'ticket')
                                  .order_by(e.c.ordinal)).scalars())
        with pytest.raises(ZeroDivisionError), bench.first_mention_order():
            build_bitmap_view(s, 'o')
            assert order() == ['T0', 'T1', 'T2', 'T3', 'T4', 'T5']
            s.rollback()
            raise ZeroDivisionError
        build_bitmap_view(s, 'o')                                           # the shipped order is back
        assert order() == ['T0', 'T2', 'T4', 'T1', 'T3', 'T5']
    eng.dispose()


# ---------------------------------------------------------------------------
# Answers of earlier runs
# ---------------------------------------------------------------------------

def test_every_reference_file_is_there_and_covers_the_full_size():
    for world, tuples in (('jira', 3077807), ('confluence', 3674054)):
        w = gen.make_world(world, 1.0)
        sizes, sigs = bench.reference_answers(w, 20261206, tuples)
        assert len(sizes) >= 31 and all(len(v) == 1 for v in sizes.values())
        # TK-314 ran confluence on 1,998 tuples fewer (the generator grew since): the probe alone covers it.
        assert {n: len(v) for n, v in sigs.items()} == ({5000: 1} if world == 'jira' else {})
        assert bench.reference_answers(w, 20261206, tuples - 1) == ({}, {})
        assert bench.reference_answers(w, 7, tuples) == ({}, {})
    assert bench.reference_answers(gen.make_world('jira', 1.0, profile='scoped'), 20261206, 3077807) == ({}, {})


def test_an_answer_size_or_check_that_an_earlier_run_saw_otherwise_is_red(monkeypatch, tmp_path):
    w = gen.make_world('confluence', 0.5)
    start = dict(phase='start', cell='old', world='confluence', profile='open', scale=0.5, group_depth=0, seed=3, users=1000)
    old = [start, dict(phase='seed', cell='old', tuples=9), dict(phase='checks', cell='old', n_checks=600, answers_sig500='beef'),
           *(dict(phase='lookup', cell='old', user=u, visible=v, completed=v is not None) for u, v in (('u1', 5), ('u2', 6), ('u3', None))),
           dict(start, cell='other', seed=4), dict(phase='seed', cell='other', tuples=9),
           dict(phase='lookup', cell='other', user='u1', visible=77, completed=True)]
    (tmp_path / 'old.jsonl').write_text('\n'.join(map(json.dumps, old)))
    monkeypatch.setattr(bench, 'RESULTS', tmp_path)
    monkeypatch.setattr(bench, 'REFERENCES', ('old.jsonl', 'not-there.jsonl'))

    def judged(answers, sig, checks=600, tuples=9) -> tuple[list, int]:
        cell = object.__new__(bench.BitmapCell)
        cell.w, cell.a, cell.tuples, cell.wrong = w, types.SimpleNamespace(seed=3, checks=checks, check_rounds=1), tuples, []
        cell.wd = types.SimpleNamespace(set_phase=lambda *_a: None)
        cell.log = bench.Log(tmp_path / 'out.jsonl', dict(id='c'))
        cell.compare({u: (n, 'sha') for u, n in answers.items()})
        cell.store = types.SimpleNamespace(check_many=lambda qs: [q == 'yes' for q in qs])
        cell.compare_checks(dict(n_checks=checks, answers_sig500=sig, answers_sha256_all=bench.answers_sha([True, False]), warm_statements_per_check=9.0, warm_answers_that_differ=0),
                            [('a', 'yes'), ('b', 'no')])
        return cell.wrong, next(r for r in reversed(_records(tmp_path)) if r['phase'] == 'bitmap_reference')['subjects_compared']
    assert judged(dict(u1=5, u2=6, u3=1, u4=1), 'beef') == ([], 2)
    assert judged(dict(u1=5, u2=7), 'beef') == (['an earlier run saw another number of objects'], 2)
    assert judged(dict(u1=5), 'cafe') == (['earlier runs answered the first 500 checks otherwise'], 1)
    assert judged(dict(u1=1), 'cafe', checks=700) == (['an earlier run saw another number of objects'], 1)      # other questions
    assert judged(dict(u1=1), 'cafe', tuples=8) == ([], 0)                                                     # another world


# ---------------------------------------------------------------------------
# The verdicts
# ---------------------------------------------------------------------------

def _full_run() -> list:
    """The records of a finished run in which every number is under its bar."""
    def rec(phase, **kw):
        return dict(phase=phase, cell='c', dialect='sqlite', load=1.0, load_max=1.0, **kw)
    out = [dict(phase='start', cell='c', backend='bitmap', scale=1.0, users=1000, group_depth=0, profile='open', date='d')]
    for order in ('schema', 'first_mention', 'schema'):
        for label, user in (('typical', 't'), ('heavy', 'h'), ('ghost', 'g')):
            out.append(rec('bitmap_lookup', user=user, label=label, order=order, p50_s=0.2, visible=5, bytes_read=1000))
    flat = dict(p50_s=0.1)
    out += [rec('bitmap_scan', user='t', label='typical', as_shipped=flat, never_scan=flat, always_scan=flat),
            rec('checks', warm=dict(p50_us=1000.0)), rec('write', op='one tuple of a user:* family', apply=dict(p50_us=4000.0)),
            rec('write', op='other', apply=dict(p50_us=99e6)), rec('bitmap_names', label='heavy', translate_s=0.1),
            rec('bitmap_names', label='typical', translate_s=9.0), rec('bitmap_sql', label='heavy', p50_s=0.1),
            rec('bitmap_beside_writer', busy_processes=2, writes_meanwhile=9, subjects=[dict(quiet_p50_s=0.1, busy_p50_s=0.12)]),
            rec('bitmap_page', label='heavy', p50_s=0.1), rec('bitmap_reverse', p50_s=0.1, max_s=0.2), rec('bitmap_check_many', label='heavy', p50_s=0.1),
            rec('done', rc=0)]
    return out


def _said(recs) -> dict:
    return {v['question'].split(' (')[0]: v['verdict'] for v in bench.bitmap_verdicts(recs)}


def _with(change) -> list:
    recs = copy.deepcopy(_full_run())
    for r in recs:
        change(r)
    return recs


def _set(phase_, user_or_label=None, **new):
    def change(r):
        if r['phase'] == phase_ and user_or_label in (None, r.get('user'), r.get('label')):
            r.update(new)
    return change


QUIET = {'pins': 'none', 'when to scan a row family': 'keep 0.25', 'a shortcut in check': 'no', 'live id ranges': 'no',
         'the order of names': 'keep it the default', 'read one container on a write': 'no', 'a stored translation to caller ids': 'no',
         'another form of the SQL filter': 'no', 'reads beside a writer': 'no change', 'DEC-42: the first page of names': 'met',
         'DEC-42: who can see this': 'met', 'DEC-42: asking again for 50 rows': 'met'}


def _unordered(**new):
    def change(r):
        if r['phase'] == 'bitmap_lookup' and r['order'] == 'first_mention':
            r.update(new)
    return change


def test_nothing_is_built_when_every_number_is_under_its_bar():
    assert _said(_full_run()) == QUIET


@pytest.mark.parametrize('question, change, says', [
    ('pins', _set('bitmap_lookup', 'heavy', p50_s=0.51), 'BUILD a pin for this relation'),
    ('pins', _set('bitmap_lookup', 'typical', p50_s=0.51), 'BUILD a pin for this relation'),
    ('when to scan a row family', _set('bitmap_scan', never_scan=dict(p50_s=0.08)), 'CHANGE _SCAN_FRACTION: never_scan is faster'),
    ('when to scan a row family', _set('bitmap_scan', always_scan=dict(p50_s=0.08)), 'CHANGE _SCAN_FRACTION: always_scan is faster'),
    ('a shortcut in check', _set('checks', warm=dict(p50_us=2001.0)), 'BUILD the shortcut'),
    ('live id ranges', _unordered(bytes_read=2000, p50_s=0.26), 'MEASURE a view that grew by 10%'),
    ('the order of names', _unordered(p50_s=0.1), 'RECONSIDER: it makes lookups slower'),
    ('read one container on a write', _set('write', apply=dict(p50_us=15001.0)), 'BUILD it'),
    ('a stored translation to caller ids', _set('bitmap_names', 'heavy', translate_s=0.26), 'BUILD it'),
    ('another form of the SQL filter', _set('bitmap_sql', p50_s=0.51), 'BUILD a callback that tests the bitmap'),
    ('reads beside a writer', _set('bitmap_beside_writer', subjects=[dict(quiet_p50_s=0.1, busy_p50_s=0.1), dict(quiet_p50_s=0.1, busy_p50_s=0.16)]),
     'FIND THE CAUSE before any claim against DEC-42'),
    ('DEC-42: the first page of names', _set('bitmap_page', p50_s=0.51), 'NOT MET'),
    ('DEC-42: who can see this', _set('bitmap_reverse', max_s=0.51), 'NOT MET'),
    ('DEC-42: asking again for 50 rows', _set('bitmap_check_many', p50_s=0.51), 'NOT MET'),
])
def test_one_number_over_its_bar_flips_its_own_row(question, change, says):
    got = _said(_with(change))
    assert got.pop(question) == says
    # The live ranges row reads the same lookups as the pins row, and the order row; nothing else moves.
    linked = {'pins', 'the order of names', 'live id ranges'} if question in ('pins', 'the order of names', 'live id ranges') else set()
    assert {q: v for q, v in got.items() if q not in linked} == {q: v for q, v in QUIET.items() if q != question and q not in linked}


@pytest.mark.parametrize('new', [dict(bytes_read=2000), dict(p50_s=0.26), dict(bytes_read=1900, p50_s=0.26)])
def test_live_ranges_need_both_more_bytes_and_a_slow_lookup(new):
    assert _said(_with(_unordered(**new)))['live id ranges'] == 'no'


def test_a_ghost_or_a_typical_translation_flips_nothing():
    """And neither does a lookup made after the writes, on a view that has grown."""
    assert _said(_with(_set('bitmap_lookup', 'ghost', p50_s=9.0))) == QUIET
    recs = _full_run()
    last = next(r for r in reversed(recs) if r['phase'] == 'bitmap_lookup' and r['label'] == 'heavy')
    last['p50_s'] = 9.0
    assert _said(recs) == QUIET


@pytest.mark.parametrize('change, why', [
    (_set('start', scale=0.1), 'f=0.1, the bars are for f=1.0'),
    (_set('start', users=50), 'not the world the bars are for'),
    (_set('start', profile='scoped'), 'not the world the bars are for'),
    (lambda r: r.update(load_max=2.51) if 'load_max' in r else None, 'the machine was busy (load 2.51)'),
    (lambda r: r.update(load_max=None) if 'load_max' in r else None, 'the load of the machine is not known'),
    (_set('done', phase='assertion_failed', where='x'), 'the run failed its own check: x'),
])
def test_no_verdict_from_a_run_that_cannot_carry_one(change, why):
    got = bench.bitmap_verdicts(_with(change))
    assert len(got) == len(QUIET) and all(v['verdict'].startswith(f'NOT DECIDED: {why}') and v['would_be'] for v in got)


def test_load_counts_against_the_rows_that_read_it_and_a_writer_beside_is_allowed():
    busy = _said(_with(_set('bitmap_sql', load_max=1.6)))
    assert busy.pop('another form of the SQL filter') == 'NOT DECIDED: the machine was busy (load 1.6)'
    assert busy == {q: v for q, v in QUIET.items() if q != 'another form of the SQL filter'}
    assert _said(_with(_set('bitmap_beside_writer', load_max=2.4))) == QUIET


def test_what_was_not_measured_is_not_decided(tmp_path):
    recs = _full_run()[:3]                                  # stopped in the lookups
    said = _said(recs)
    assert said.pop('pins') == 'none' and set(said.values()) == {'NOT DECIDED: not measured'}
    assert _said(_with(_set('bitmap_beside_writer', writes_meanwhile=0)))['reads beside a writer'] == 'NOT DECIDED: not measured'
    out = tmp_path / 'r.jsonl'
    other = [dict(r, cell='set cell', backend='set') for r in _full_run()]
    out.write_text('\n'.join(json.dumps(r) for r in [*_full_run(), *other, *recs]))
    page = bench.bitmap_report(out)                         # the last run of a cell counts
    assert page.count('NOT DECIDED: not measured') == 11
    assert page.count('STOPPED after bitmap_lookup') == 1 and 'finished' not in page and 'set cell' not in page
