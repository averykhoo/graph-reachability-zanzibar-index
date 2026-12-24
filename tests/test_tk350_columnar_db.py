"""The set-based closure of ``benchmarks/columnar_db_probe.py`` gives the shipped index's facts and the oracle's answers.

``docs/tk350-columnar-database-2026-12-24.md`` compares databases with it, so a wrong prototype would make its numbers
worthless. The same statements run on every database; here on SQLite, and on DuckDB where it is installed (the project does not
require it). PostgreSQL and ClickHouse were run by hand with ``columnar_db_probe history``.

The sabotages, seed 11, as observed on 2026-12-24 (unbroken: 1542 facts, equal)::

    exclusion ignored                      2 of 58 facts differ; first (0, ('user', 'u0', '...'), ('project', 'p0', 'viewer')): set form (1, 1, 1), shipped None
    one relation never re-evaluated        2 of 110 facts differ; first (2, ('ticket', 't1', 'can_edit'), ('user', '*', '...')): set form None, shipped (0, 1, 0)
    dependents through from forgotten      4 of 52 facts differ; first (0, ('user', 'u1', '...'), ('ticket', 't1', 'can_view')): set form (1, 1, 1), shipped None
    paths through two new edges forgotten  14 of 30 facts differ; first (0, ('group', 'g0', 'member'), ('project', 'p0', 'dev')): set form None, shipped (0, 1, 0)

"Dependents through from forgotten" stays green on seeds 3 and 12, and the two-edge one stayed green on every seed until
``history`` wrote chains of three edges at once; so the test runs three seeds and asks for one red.
"""
import importlib.util

import pytest

from benchmarks import columnar_db_probe as probe
from tests.oracle import Oracle, OracleTuple

DBS = ['sqlite'] + (['duckdb'] if importlib.util.find_spec('duckdb') else [])


def _run(db, seed, n, tmp_path):
    seen = probe.history(lambda rules: probe.open_db(db, tmp_path, rules), seed, n, tmp_path)
    return seen, *probe.history.last


def _grid(rows):
    users = sorted({r[2] for r in rows if r[1] == 'user' and r[2] != '*'}) + ['nobody']
    subjects = [('...', 'user', u) for u in users] + [('...', 'user', '*')]
    objects = [('can_view', 'ticket', f't{i}') for i in range(3)] + [('can_edit', 'ticket', f't{i}') for i in range(3)]
    objects += [('viewer', 'project', f'p{i}') for i in range(2)] + [('member', 'group', f'g{i}') for i in range(4)]
    return [(*s, *o) for s in subjects for o in objects]


@pytest.mark.parametrize('db', DBS)
@pytest.mark.parametrize('seed', [3, 11])
def test_random_history_equals_the_shipped_index_and_the_oracle(db, seed, tmp_path):
    seen, ix, rows = _run(db, seed, 20, tmp_path)
    assert seen > 500                                       # facts really were compared
    grid = _grid(rows)
    oracle = Oracle(probe.TINY, [OracleTuple(*r) for r in sorted(rows)])
    want = [oracle.check(*q) for q in grid]
    assert ix.check_many(grid) == want and 0 < sum(want) < len(want)
    for u in ('u0', 'u1', 'nobody'):
        got = ix.see('user', u, 'ticket', 'can_view')
        assert got == {f't{i}' for i in range(3) if oracle.check('...', 'user', u, 'can_view', 'ticket', f't{i}')}
    ix.compact()
    assert ix.check_many(grid) == want
    ix.close()


def _world(tmp_path, db='sqlite'):
    _, ix, rows = _run(db, 11, 8, tmp_path)
    return ix, rows


@pytest.mark.parametrize('db', DBS)
@pytest.mark.parametrize('step', ['closure done, and / but not still old', 'before commit'])
def test_a_write_that_stops_half_way_leaves_nothing(db, step, tmp_path):
    ix, rows = _world(tmp_path, db)
    before = probe.state_of(ix)
    ban = ('...', 'user', 'u0', 'blocked', 'ticket', 't0')

    def stop(at):
        if at == step:
            raise KeyboardInterrupt
    ix.hook = stop
    op = 'remove' if ban in rows else 'add'
    with pytest.raises(KeyboardInterrupt):
        ix.write([(op, ban)])
    assert probe.state_of(ix) == before
    ix.hook = lambda at: None
    ix.write([(op, ban)])
    assert probe.state_of(ix) != before                     # the write was a real one
    ix.close()


def test_a_cycle_through_two_new_edges_is_refused(tmp_path):
    ix, _ = _world(tmp_path)
    before = probe.state_of(ix)
    ring = [('add', ('member', 'group', a, 'member', 'group', b)) for a, b in (('x1', 'x2'), ('x2', 'x3'), ('x3', 'x1'))]
    with pytest.raises(ValueError, match='cycle'):
        ix.write(ring)
    assert probe.state_of(ix) == before
    ix.close()


def test_shapes_the_prototype_does_not_evaluate_are_refused():
    from zanzibar.schema import parse_openfga_schema
    recursive = '''model
  schema 1.1
type user
type page
  relations
    define parent: [page]
    define banned: [user]
    define viewer: ([user] or viewer from parent) but not banned
'''
    with pytest.warns(Warning):
        rules = parse_openfga_schema(recursive)
    with pytest.raises(probe.Unsupported):
        probe.SetIndex(rules)


def _sabotage(monkeypatch, name):
    if name == 'exclusion ignored':
        real = probe.SetIndex.formula
        monkeypatch.setattr(probe.SetIndex, 'formula', lambda self, node, number, star: real(
            self, node.base if isinstance(node, probe.PExclusion) else node, number, star))
    elif name == 'one relation never re-evaluated':
        real = probe.SetIndex.derive
        monkeypatch.setattr(probe.SetIndex, 'derive', lambda self, plan: None if plan.key[1] == 'can_edit' else real(self, plan))
    elif name == 'dependents through from forgotten':
        real = probe.SetIndex.derive

        def derive(self, plan):
            kept = self.touched
            self.touched = {k for k in kept if k != ('project', 'viewer')}
            real(self, plan)
            self.touched |= kept
        monkeypatch.setattr(probe.SetIndex, 'derive', derive)
    else:                                                   # 'paths through two new edges forgotten'
        real = probe.SetIndex.run
        monkeypatch.setattr(probe.SetIndex, 'run', lambda self, q: real(self, q) if not q.startswith('insert into t (s,o,p) select s,o,p') else [])


@pytest.mark.parametrize('name', ['exclusion ignored', 'one relation never re-evaluated', 'dependents through from forgotten',
                                  'paths through two new edges forgotten'])
def test_sabotage_is_seen(name, tmp_path, monkeypatch):
    """Permanent: each weakening of the set form must make the comparison with the shipped index fail."""
    _sabotage(monkeypatch, name)
    red = 0
    for seed in (3, 11, 12):
        d = tmp_path / str(seed)
        d.mkdir()
        try:
            _run('sqlite', seed, 20, d)
        except AssertionError as e:
            assert 'facts differ' in str(e), e
            red += 1
    assert red
