"""The closure storage prototype (benchmarks/closure_blocks_probe.py) holds the same pairs as the shipped index.

A size measured on a shape that forgets a removal is worth nothing, so slim rows and compressed blocks follow a random
history that the SHIPPED index writes, with merges in between, and every pair, count and flag is compared in both
directions. The ``test_sabotage_*`` tests are permanent: each breaks one thing that would leave a stale ALLOW and
requires the comparison to refuse. Runs on SQLite, and on PostgreSQL where ``ZANZIBAR_TEST_DSN`` names a server.

SABOTAGE (RUN 2026-12-24, SQLite). Each edit was made in the script alone, in a copy of the tree, and this module run.

- M1 a merge clears the waiting changes of later blocks too: 6 failed, ``221 wrong checks after merge 3``.
- M2 a read ignores a tombstone when the block still has the pair: 8 failed, ``1 wrong checks after write 1``.
- M3 a second change to a pair that already waits is ignored: 3 failed, ``2 wrong checks after write 9``.
- M4 a split drops the last pairs: 3 failed, ``1 wrong checks after merge 3`` and ``old state, write 6``.
- M5 a block that starts exactly at the asked key is skipped: 3 failed, ``1 wrong checks after merge 3``. (A first try, the
  subselect made strict, stayed GREEN and is harmless: it only reads one block more.)
- M6 rows are never deleted: 4 failed, ``1 wrong checks after write 1``.
- M7 changes are written for one direction only: 5 failed, ``old state, write 6``.
- M8 a merge keeps the counts the block had: 3 failed, ``way 0 after write 9``.
"""
import random
import sqlite3
from types import SimpleNamespace

import pytest

from benchmarks import atlassian_scale_gen as gen
from benchmarks import closure_blocks_probe as probe
from benchmarks import tk345_closure_blobs as tk
from tests.dbengine import rdbms_dsn, server_engine
from zanzibar.schema import parse_openfga_schema

MOVABLE = ('member', 'reporter', 'assignee', 'security_level', 'has_level', 'role_developers', 'project', 'browse_grant')
STEPS = 60


@pytest.fixture
def database(tmp_path):
    """Opens the database under test; every shape made from it shares nothing but the server."""
    dsn = rdbms_dsn()
    if dsn:
        engine = server_engine(dsn, clean=True)
        with engine.connect():
            pass
        dsn = engine.url.set(drivername='postgresql').render_as_string(hide_password=False)
        engine.dispose()
    opened = []

    def connect(name='shape'):
        opened.append(probe.Db(dsn or 'sqlite', tmp_path / f'{name}.sqlite'))
        return opened[-1]
    yield connect
    for db in opened:
        db.con.close()


def _make(cls, db, rows, **kw):
    shape = cls(db, **kw)
    db.begin()
    for table in shape.tables:              # the server's clean schema already has the shipped one
        db.run(f'drop table if exists {table}')
    shape.create()
    shape.load(sorted(rows), sorted(rows, key=lambda r: (r[1], r[0])))
    db.commit()
    return shape


def _write(shape, act):
    shape.db.begin()
    got = act()
    shape.db.commit()
    return got


@pytest.fixture(scope='module')
def history(tmp_path_factory):
    """``(rows at the start, [changes of each write], rows at the end)``, as the shipped index wrote them."""
    d = tmp_path_factory.mktemp('world')
    probe.build('open-u40', d)
    w, tuples = probe.make_tuples('open-u40')
    tuples = set(tuples)
    r = random.Random(350)
    plan = [raw for _, _, ops, _ in tk.write_plan(w, tuples) for _, raw in ops]
    pool = sorted({t for t in tuples if t[3] in MOVABLE})
    pool = sorted(set(r.sample(pool, 30) + r.sample(sorted(set(plan)), 30)))
    eng, sess, _, writer = tk.open_meter(d / 'base.sqlite', parse_openfga_schema(gen.schema_text('jira')))
    touched = probe.watch_edges(sess)
    con = sqlite3.connect(d / 'base.sqlite')

    def rows():
        return {(s, o): (n, p, bool(x)) for s, o, n, p, x in con.execute(probe.EDGES)}
    start = now = rows()
    writes = []
    for _ in range(STEPS):
        raws = r.sample(pool, r.choice((1, 1, 2, 5)))
        touched.clear()
        writer.apply([('remove' if t in tuples else 'add', t) for t in raws])
        tuples ^= set(raws)
        after = rows()
        assert {k for k, _ in now.items() ^ after.items()} <= touched
        writes.append([(*k, now.get(k), after.get(k)) for k in sorted(touched) if now.get(k) != after.get(k)])
        now = after
    con.close()
    sess.close()
    eng.dispose()
    flat = [c for ch in writes for c in ch]
    kinds = (sum(old is None for *_, old, _ in flat), sum(new is None for *_, new in flat),
             sum(None not in (old, new) for *_, old, new in flat))
    assert min(kinds) > 20, f'the history must insert, delete and update pairs, got {kinds}'
    return SimpleNamespace(start=_rows(start), writes=writes, end=_rows(now))


def _rows(closure: dict) -> list:
    return sorted((s, o, *state) for (s, o), state in closure.items())


def _replay(shape, history, seed=1, merge_chance=0.4):
    """Follow the history. After every write, and again after every merge, each changed pair is asked for."""
    r = random.Random(seed)
    now = {(s, o): tuple(rest) for s, o, *rest in history.start}
    merged = 0
    for n, changes in enumerate(history.writes):
        pairs = [(s, o) for s, o, _, _ in changes]
        assert shape.states(pairs) == {(s, o): old for s, o, old, _ in changes if old}, f'old state, write {n}'
        _write(shape, lambda: shape.apply(changes))
        for s, o, _, new in changes:
            now[s, o] = new
            if new is None:
                del now[s, o]
        for when in ('write', 'merge'):
            wrong = [(s, o) for s, o, _, new in changes if shape.check(s, o) != bool(new)]
            assert not wrong, f'{len(wrong)} wrong checks after {when} {n}'
            if r.random() > merge_chance:
                break
            merged += _write(shape, lambda: shape.merge(r.choice((1, 1, 6, 40))))['blocks']
        if n % 10 == 9:
            for way in (0, 1):
                assert shape.everything(way) == _rows(now), f'way {way} after write {n}'
    _write(shape, shape.merge)
    for way in (0, 1):
        assert shape.everything(way) == history.end, f'way {way} at the end'
    for node in r.sample(sorted({n for row in history.end for n in row[:2]}), 40):
        assert shape.see(node) == {o for s, o, *_ in history.end if s == node}
        assert shape.who(node) == {s for s, o, *_ in history.end if o == node}
    return merged


@pytest.mark.parametrize('name', ['today', 'slim', 'slim-narrow', 'slim-null'])
def test_rows_follow_the_shipped_index(database, history, name):
    _replay(_make(probe.SHAPES[name], database(), history.start), history)


@pytest.mark.parametrize('size, seed', [(16, 1), (64, 2), (4096, 3)])
def test_blocks_follow_the_shipped_index(database, history, size, seed):
    shape = _make(probe.Blocks, database(), history.start, size=size)
    assert _replay(shape, history, seed) > 5
    assert shape.pending() == 0
    if size == 16:                          # blocks were split and dropped on the way
        assert shape.db.run('select max(n) from closure_block')[0][0] <= 2 * size


# ---------------------------------------------------------------------------
# Controls: each must be refused
# ---------------------------------------------------------------------------

class LosesRemovals(probe.Blocks):
    def apply(self, changes):
        return super().apply([c for c in changes if c[3] is not None])


class MergeDropsOneChange(probe.Blocks):
    def merge(self, least=1):
        self.db.run('delete from closure_change where pair = (select max(pair) from closure_change)')
        return super().merge(least)


class MergeForgetsTheChanges(probe.Blocks):
    """Clears the change table without folding it in."""
    def merge(self, least=1):
        self.db.run('delete from closure_change')
        return dict(blocks=1)


class MergesOneDirection(probe.Blocks):
    def merge(self, least=1):
        self.db.run('delete from closure_change where pair >= ?', (probe.WAY,))
        return super().merge(least)


class IgnoresTheChanges(probe.Blocks):
    READ = probe.Blocks.READ.replace('pair between ? and ?', 'pair between ? and ? and paths < 0')


@pytest.mark.parametrize('broken, says', [
    (LosesRemovals, 'wrong checks after write'), (MergeDropsOneChange, 'way 1|old state'),
    (MergeForgetsTheChanges, 'wrong checks after merge'),
    (MergesOneDirection, 'way 1|old state'), (IgnoresTheChanges, 'wrong checks after write')])
def test_sabotage_a_lost_change_is_refused(database, history, broken, says):
    with pytest.raises(AssertionError, match=says):
        _replay(_make(broken, database(), history.start, size=64), history)


def test_sabotage_two_statement_read_hides_a_removal(database):
    """A merge committed between "read the block" and "read the changes" gives a stale ALLOW; the one statement does not."""
    rows = [(1, o, 0, 1, False) for o in range(10, 20)]
    writer = _make(probe.Blocks, database(), rows)
    reader = probe.Blocks(database())
    key = probe.keys_of(1, 15)[0]
    _write(writer, lambda: writer.apply([(1, 15, (0, 1, False), None)]))
    assert not reader.check(1, 15)
    payload = reader.db.run('select payload from closure_block where first = 0')[0][0]
    _write(writer, writer.merge)
    late = reader.db.run('select paths from closure_change where pair = ?', (key,))
    assert probe.decode(payload, key, key) and not late, 'the two-statement read must be fooled, or this shows nothing'
    assert not reader.check(1, 15)


# ---------------------------------------------------------------------------
# Rollback and the codec
# ---------------------------------------------------------------------------

def test_a_rolled_back_write_and_merge_leave_nothing(database, history):
    shape = _make(probe.Blocks, database(), history.start, size=64)
    shape.db.begin()
    shape.apply([(s, o, tuple(rest), None) for s, o, *rest in history.start[::3]])
    shape.merge()
    assert len(shape.everything()) < len(history.start)
    shape.db.con.rollback()
    assert shape.everything(0) == shape.everything(1) == history.start
    assert shape.pending() == 0


def test_an_emptied_closure_and_its_first_pairs(database):
    shape = _make(probe.Blocks, database(), [], size=2)
    top = probe.LOW
    pairs = [(1, 2), (1, top), (top, 1), (top, top - 1), (5, 6)]
    for new, old in (((1, 1, False), None), (None, (1, 1, False)), ((2, 7, True), None)):
        _write(shape, lambda: shape.apply([(s, o, old, new) for s, o in pairs]))
        want = sorted((s, o, *new) for s, o in pairs) if new else []
        for _ in range(2):
            assert shape.everything(0) == shape.everything(1) == want
            assert [shape.check(s, o) for s, o in pairs] == [bool(new)] * 5
            _write(shape, shape.merge)


def test_codec_round_trip():
    r = random.Random(1)
    top = probe.LOW
    for states in ([(0, 1, False)], [(d, d + 2**31 - 300, bool(d % 2)) for d in range(300)]):     # one state; more than a byte of them
        keys = sorted({probe.keys_of(r.choice((1, 2, 9, top)), r.randrange(1, top + 1))[r.randrange(2)] for _ in range(900)})
        items = [(k, r.choice(states)) for k in keys]
        payload = probe.encode(items)
        assert probe.decode(payload) == items
        for _ in range(50):
            lo, hi = sorted(r.sample(keys, 2))
            lo, hi = lo + r.choice((0, 1)), hi - r.choice((0, 1))
            assert probe.decode(payload, lo, hi) == [q for q in items if lo <= q[0] <= hi]
    assert probe.decode(probe.encode([])) == []
