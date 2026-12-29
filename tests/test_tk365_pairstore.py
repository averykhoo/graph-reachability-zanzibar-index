"""The one read of all stored pairs (``graphindex/pairstore.py``), which the audits, the
conformance extractor and the tests share (TK-365).

A reader that returns too few pairs makes a check pass over a store that still allows, and two
states read through the same reader compare equal whatever it loses. So it is pinned here
against a closure computed without the storage, and the audits are run over broken readers.

SABOTAGE, 2026-12-26, each put into ``pairstore.py`` and reverted; the first red line of
``test_the_read_is_the_closure_of_what_was_written``:
* one pair dropped: ``assert (21 == 21 and {(1, 3, 0, 2,..., False), ...} == {(1, 2, 1, 1,...``;
* none returned: ``assert (0 == 0 and set() == {(1, 2, 1, 1,..., False), ...}``;
* counts lost (direct capped at 1, paths 1): ``assert (22 == 22 and {(1, 2, 1, 1,...``;
* store filter lost: ``assert (28 == 28 and {(1, 2, 1, 1,...``;
* ``direct_edge_count > 0`` lost: ``assert {(2, 3), (3, ...7, 5), (7, 6)} == {(2, 3), (3, ...3, 6),
  (7, 5)}``. Only this test saw it: the existing audit modules stayed green (73 passed);
* no direct pair found: ``assert set() == {(2, 3), (3, ...3, 6), (7, 5)}``.
The derived flag lost leaves this one green and fails ``test_the_audits_refuse_a_broken_read``:
``I5: direct edge into derived family lacks the derived flag``.
"""
from __future__ import annotations

import ast
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import insert, text
from sqlmodel import Session, create_engine

from tests.dbengine import shared_engine
from tests.test_tk118_residue_i14 import _WITNESS, _make, _write
from tests.wildcard_helpers import make_wildcard_index
from zanzibar.graphindex import IndexStore, InvariantViolation, ReachabilityIndex, core, pairstore
from zanzibar.graphindex.invariants import check_i14_delta, check_invariants, verify_outbox_deltas
from zanzibar.graphindex.pairform import start_in_rows_form
from zanzibar.graphindex.models import Edge
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema

_REPO = Path(__file__).resolve().parents[1]

# --------------------------------------------------------------------------- #
# The read against a closure computed here
# --------------------------------------------------------------------------- #

#: (subject, object) group or user names, one per write. ``g0 -> g1`` and ``g2 -> g3`` are
#: written twice, and two routes join ``u0`` to ``g4``, so the counts are not all 1.
_WRITES = [('u0', 'g0'), ('g0', 'g1'), ('g0', 'g1'), ('g1', 'g2'), ('g0', 'g2'), ('g2', 'g3'),
           ('g2', 'g3'), ('g3', 'g4'), ('g1', 'g4'), ('u1', 'g3'), ('u2', 'g0')]


def _end(name: str) -> tuple:
    return (..., 'user', name) if name[0] == 'u' else ('member', 'group', name)


def _paths(writes) -> tuple[Counter, Counter]:
    """``(direct count, path count)`` per pair of names, by walking every route."""
    direct = Counter(writes)
    paths: Counter = Counter()
    for start in {s for s, _ in writes}:
        stack = [(start, 1)]
        while stack:
            at, ways = stack.pop()
            for (s, o), n in direct.items():
                if s == at:
                    paths[(start, o)] += ways * n
                    stack.append((o, ways * n))
    return direct, paths


def test_the_read_is_the_closure_of_what_was_written(tmp_path):
    """Every pair with both counts, and none of the other store's."""
    engine = shared_engine(tmp_path, 'pairs.db')
    with closing(Session(engine)) as session:
        ids = {}
        for store, writes in (('s', _WRITES), ('other', _WRITES[:4])):
            session.add(IndexStore(id=store))
            session.commit()
            start_in_rows_form(session, store)
            session.commit()
            idx = ReachabilityIndex(session, store_id=store)
            for s, o in writes:
                idx.add_edge(*_end(s), *_end(o))
            ids[store] = {name: idx.node(*_end(name), create_if_missing=False).id
                          for pair in writes for name in pair}
            session.commit()
        direct, paths = _paths(_WRITES)
        assert len(paths) > 9 and max(paths.values()) > 4 and max(direct.values()) == 2
        want = {(ids['s'][s], ids['s'][o], direct[(s, o)], n, False)
                for (s, o), n in paths.items()}
        got = [tuple(p) for p in pairstore.iter_pairs(session, 's')]
        assert len(got) == len(set(got)) and set(got) == want
        # The direct pairs that join two groups of ids, either way round; never a mere path.
        some = [ids['s'][n] for n in ('g1', 'u1')]
        others = [ids['s'][n] for n in ('g0', 'g2', 'g3', 'g4')]
        joined = pairstore.direct_pairs_between(session, 's', some, others)
        assert joined == {(ids['s'][a], ids['s'][b]) for a, b in
                          (('g0', 'g1'), ('g1', 'g2'), ('g1', 'g4'), ('u1', 'g3'))}
        assert pairstore.direct_pairs_between(session, 'other', some, others) == set()


def test_the_read_works_on_an_autocommit_session(tmp_path):
    """An audit only reads, so it may run in AUTOCOMMIT, where PostgreSQL has no server-side
    cursor. Only the server leg can fail this.

    SABOTAGE, 2026-12-26, ``query.execution_options(yield_per=1000)`` in ``iter_pairs``, on
    PostgreSQL:
    ``psycopg2.ProgrammingError: can't use a named cursor outside of transactions``."""
    engine = shared_engine(tmp_path, 'autocommit.db')
    with closing(Session(engine)) as session:
        session.add(IndexStore(id='s'))
        session.commit()
        start_in_rows_form(session, 's')
        session.commit()
        ReachabilityIndex(session, store_id='s').add_edge(*_end('u0'), *_end('g0'))
        session.commit()
    reader = create_engine(engine.url, isolation_level='AUTOCOMMIT')
    try:
        with closing(Session(reader)) as session:
            assert len(list(pairstore.iter_pairs(session, 's'))) == 1
    finally:
        reader.dispose()


# --------------------------------------------------------------------------- #
# The read of a damaged or large store
# --------------------------------------------------------------------------- #

def _raw_store(tmp_path, name) -> Session:
    """A store ``s`` that takes any pair row: on a server the two node keys are dropped."""
    session = Session(shared_engine(tmp_path, name))
    session.add(IndexStore(id='s'))
    session.commit()
    start_in_rows_form(session, 's')
    session.commit()
    if not core.is_sqlite(session):
        for key in ('zanzibar_edge_v2_store_subject_fkey', 'zanzibar_edge_v2_store_object_fkey'):
            session.execute(text(f'ALTER TABLE zanzibar_edge_v2 DROP CONSTRAINT {key}'))
        session.commit()
    return session


def test_damaged_and_unflushed_rows_come_back_as_stored(tmp_path):
    """The audits exist to see bad rows, so the read may not filter or repair one, and it must
    see a row the session has not flushed yet.

    SABOTAGE, 2026-12-26, each put into ``iter_pairs``:
    * ``session.connection().execute`` (no autoflush): ``assert [] == [(1, 1, 0, 1, False), ...``;
    * only pairs whose ends are nodes: ``assert [] == [(1, 1, 0, 1, False), ...``;
    * ``derived and direct``: ``At index 4 diff: (2, 3, 0, 4, False) != (2, 3, 0, 4, True)``;
    * ``max(0, direct)``: ``At index 2 diff: (1, 99, 0, 3, False) != (1, 99, -1, 3, False)``.
    """
    rows = [(1, 1, 0, 1, False), (1, 2, 0, 0, False), (1, 99, -1, 3, False),
            (2, 3, 0, 4, True), (98, 2, 1, 0, False)]
    with closing(_raw_store(tmp_path, 'damaged.db')) as session:
        for s, o, direct, paths, derived in rows:
            session.add(Edge(store_id='s', subject_id=s, object_id=o, direct_edge_count=direct,
                             indirect_edge_count=paths, derived=derived))
        assert len(session.new) == len(rows), 'flushed before the read: nothing to see'
        assert sorted(tuple(p) for p in pairstore.iter_pairs(session, 's')) == rows


def test_the_reads_are_not_cut_off_on_a_large_store(tmp_path):
    """More than 10,000 pairs, and more ids than one chunk of ``direct_pairs_between``.

    SABOTAGE, 2026-12-26: ``.limit(10000)`` in ``iter_pairs``: ``assert 10000 == 10001``; only
    the first chunk of ids read: ``assert 400 == 1001``."""
    n, hub = 10_001, 20_000
    with closing(_raw_store(tmp_path, 'large.db')) as session:
        session.execute(insert(Edge), [
            dict(store_id='s', subject_id=i, object_id=hub, direct_edge_count=1,
                 indirect_edge_count=1, derived=False) for i in range(1, n + 1)])
        assert len(set(pairstore.iter_pairs(session, 's'))) == n
        some = list(range(1, 1002))
        found = pairstore.direct_pairs_between(session, 's', some, [hub])
        assert len(found) == len(some) and found == {(i, hub) for i in some}


# --------------------------------------------------------------------------- #
# The audits over a broken reader
# --------------------------------------------------------------------------- #

_BOOLEAN = """
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define blocked: [user]
    define editor: [user, group#member]
    define viewer: editor but not blocked
"""


def _boolean_store():
    """A store with a derived direct pair, closure pairs without a direct edge, and a direct
    count of 2."""
    rs = parse_openfga_schema(_BOOLEAN, enable_boolean=True)
    session, widx = make_wildcard_index(rs.schema_info, paranoia=False)
    proc = DeltaProcessor(widx, rs.compiled)
    # Each tuple twice: a direct count of 2.
    for raw in (('...', 'user', 'alice', 'member', 'group', 'g1'),
                ('member', 'group', 'g1', 'editor', 'doc', 'd1')) * 2:
        _write(rs, session, widx, proc, raw)
    return rs, session


def _audit(rs, session) -> None:
    check_invariants(session, 'test', rs.schema_info)
    verify_outbox_deltas(session, 'test', outbox_watermark(session, 'test'), verify_all=True)


def _without_first(pairs, wanted):
    gone = next(p for p in pairs if wanted(p))
    return [p for p in pairs if p is not gone]


#: A broken reader, and the clause of the audits that refuses what it reads.
_BROKEN = {
    'returns none': (lambda pairs: [], 'I13'),
    'drops a direct pair': (lambda pairs: _without_first(pairs, lambda p: p.direct_edge_count),
                            'I13'),
    'drops a closure pair': (
        lambda pairs: _without_first(pairs, lambda p: not p.direct_edge_count),
        'closure row disagrees'),
    'loses the direct counts': (
        lambda pairs: [p._replace(direct_edge_count=min(p.direct_edge_count, 1)) for p in pairs],
        'I13'),
    'loses the path counts': (
        lambda pairs: [p._replace(indirect_edge_count=0) for p in pairs], 'I1'),
    'loses the derived flag': (
        lambda pairs: [p._replace(derived=False) for p in pairs], 'I5'),
}


@pytest.mark.parametrize('how', _BROKEN)
def test_the_audits_refuse_a_broken_read(how, monkeypatch):
    """A healthy store passes, and fails once the reader loses something. The audits only ask
    that a path count be positive and not below the direct count: its exact value is pinned by
    the closure test above, not by them.

    SABOTAGE, 2026-12-26: ``_load`` and ``verify_outbox_deltas`` given their own
    ``select(Edge)`` again, so that the broken reader is not asked: ``6 failed``,
    ``Failed: DID NOT RAISE InvariantViolation``."""
    mutate, clause = _BROKEN[how]
    rs, session = _boolean_store()
    with closing(session):
        _audit(rs, session)                                     # control
        real = pairstore.iter_pairs
        healthy = list(real(session, 'test'))
        assert mutate(healthy) != healthy, 'the mutant changes nothing'
        monkeypatch.setattr(pairstore, 'iter_pairs',
                            lambda s, store: iter(mutate(list(real(s, store)))))
        with pytest.raises(InvariantViolation, match=clause):
            _audit(rs, session)


@pytest.mark.parametrize('keep', [0, -1], ids=['returns none', 'drops one'])
def test_the_cheap_tier_refuses_a_broken_read_of_the_bridges(keep, monkeypatch):
    """``check_i14_delta`` over a ``direct_pairs_between`` that loses a bridge pair."""
    rs, session, widx, proc = _make('residue', rows=True)   # the rows form's pair read
    with closing(session):
        _write(rs, session, widx, proc, _WITNESS)
        store = widx.idx.store_id
        entity = {(_WITNESS[4], _WITNESS[5])}
        check_i14_delta(session, store, rs.schema_info, entity, set())       # control
        real = pairstore.direct_pairs_between
        monkeypatch.setattr(pairstore, 'direct_pairs_between',
                            lambda *a: set(sorted(real(*a))[:keep]))
        with pytest.raises(InvariantViolation, match='I14'):
            check_i14_delta(session, store, rs.schema_info, entity, set())


# --------------------------------------------------------------------------- #
# No referee reads the pair table past the reader
# --------------------------------------------------------------------------- #

def _referees() -> list[Path]:
    return [_REPO / 'src/zanzibar/graphindex/invariants.py',
            *sorted((_REPO / 'formal/conformance').glob('*.py'))]


def _stray_pair_reads(source: str) -> list[int]:
    """The lines that name the pair row class or its table, other than to ask a row's type or
    to compare the table's name (what the flush and statement listeners of the guard do). A
    table name put into any other expression (an f-string, ``%``, ``+``, a call) is a read."""
    tree = ast.parse(source)
    allowed, docstrings, compared, kept = set(), set(), set(), {}
    loads: dict[str, list] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            compared.update([node.left, *node.comparators])
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            kept[node.value] = node.targets[0].id
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            loads.setdefault(node.id, []).append(node)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'isinstance'):
            allowed.add(node.args[1])
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            docstrings.add(node.value)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == '__tablename__':
            name = kept.get(node)
            if node in compared or name and all(use in compared for use in loads.get(name, [])):
                allowed.add(node.value)
    lines = []
    for node in ast.walk(tree):
        named = (isinstance(node, ast.Name) and node.id == 'Edge'
                 or isinstance(node, ast.Attribute) and node.attr == 'Edge'
                 or isinstance(node, ast.alias) and node.name == 'Edge' and node.asname)
        raw = (isinstance(node, ast.Constant) and isinstance(node.value, str)
               and 'zanzibar_edge' in node.value.lower() and node not in docstrings)
        if raw or named and node not in allowed:
            lines.append(node.lineno)
    return sorted(set(lines))


#: The test modules that ask which pairs exist through the reader.
_MOVED = (
    'cascade_world', 'test_bulk_build', 'test_outbox', 'test_outbox_snapshot', 'test_processor',
    'test_reg17_closure_fanout_cap', 'test_reg_tk69_entity_crossing',
    'test_tk111_path_count_bound', 'test_tk121_stall_recovery', 'test_tk158_cheap_refusal',
    'test_tk28_streaming_build',
    'test_tk339_paranoia_worklist', 'test_tk342_autoflush_off', 'test_tk349_edge_batch_guards',
    'test_tk366_pair_path',
    'test_tk368_pair_facts', 'test_tk369_pair_reads', 'test_tk372_count_referee',
    'test_tk372_pair_reader',
    'test_tk382_ref_sets', 'test_tk79_outbox_replica',
    'test_wildcard', 'test_zt_p5_readjudication',
)

_PLANTS = 'plants a bad row'
_WRITES_ROWS = 'writes rows by hand, to see what the guard records of the write'
_ROWS = 'is about edge rows, not about which pairs exist'
_CENSUS = 'looks for the name of the table; reads none of it'

#: ``(module, top-level function)`` that may name the pair table: how many lines, and why. The
#: count is exact, so one more read in a listed function is refused too.
_ALLOWED = {
    ('test_outbox', 'test_delta_verifier_catches_seeded_closure_bug'): (1, _PLANTS),
    ('test_outbox', 'test_self_pair_is_reachable_only_through_a_cycle'): (2, _PLANTS),
    ('test_outbox_snapshot', 'test_the_verifier_checks_every_pair_across_a_build'):
        (4, 'plants a row, or picks one row id and deletes it'),
    ('test_tk121_stall_recovery', 'test_rebuilt_state_equals_a_fresh_build_on_a_boolean_schema'):
        (1, _PLANTS),
    ('test_tk158_cheap_refusal', 'test_refusal_loads_no_region_rows'):
        (4, 'counts the rows the ORM loads'),
    ('test_tk158_cheap_refusal', 'test_region_counts_are_scoped_to_the_store'): (3, _PLANTS),
    ('test_tk158_cheap_refusal', 'test_count_load_mismatch_guard_fires_on_a_zero_count_row'):
        (1, _PLANTS),
    ('test_tk339_paranoia_worklist', '_ghost'): (1, _PLANTS),
    ('test_tk369_pair_reads', 'test_rebuild_of_a_set_store_marked_back_returns_it_to_rows'):
        (1, 'asks only that rows were written'),
    ('test_tk339_paranoia_worklist', 'test_ungated_schema_removed_row_is_verified'):
        (2, 'loads one row to delete it through the ORM'),
    ('test_tk339_paranoia_worklist', '_core_write'): (5, _WRITES_ROWS),
    ('test_tk339_paranoia_worklist', 'test_a_release_keeps_the_worklist_for_the_root_commit'):
        (2, _WRITES_ROWS),
    ('test_tk339_paranoia_worklist', 'test_bulk_build_under_a_full_guard_is_verified'):
        (3, _WRITES_ROWS),
    ('test_tk342_autoflush_off', 'test_the_checkers_see_a_row_staged_by_hand'): (1, _PLANTS),
    ('test_tk349_edge_batch_guards', 'test_a_closure_row_without_a_path_is_not_built_on'):
        (2, _PLANTS),
    ('test_tk366_pair_path', '_naming'): (1, _CENSUS),
    ('test_tk366_pair_path', 'test_only_the_listed_functions_name_the_pair_table'): (2, _CENSUS),
    ('test_tk366_pair_path', 'test_a_write_reaches_the_pair_table_only_through_the_module'):
        (1, _CENSUS),
    ('test_tk368_pair_facts', '<module>'): (1, 'the table the test writes the row form to'),
    ('test_tk368_pair_facts', 'test_the_referee_comparison_needs_no_edge_rows'): (1, _CENSUS),
    ('test_tk369_pair_reads', '_edges_of'): (1, 'asks that a set store has no edge row'),
    ('test_tk369_pair_reads', 'test_the_mark_of_an_uncommitted_build_is_seen_by_a_waiting_writer'):
        (2, _ROWS),
}


def _stray_by_function(module: str, source: str) -> Counter:
    spans = [(n.lineno, n.end_lineno, n.name) for n in ast.parse(source).body
             if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    return Counter((module, next((name for a, b, name in spans if a <= line <= b), '<module>'))
                   for line in _stray_pair_reads(source))


def test_the_moved_tests_read_the_pairs_through_the_reader():
    """SABOTAGE, 2026-12-26: ``select(Edge)`` put back in ``test_wildcard.py`` names
    ``('test_wildcard', '_direct_edges'): 1``; a second ``select(Edge)`` in the listed
    ``_old_lengths`` gives ``('test_tk158_cheap_refusal', '_old_lengths'): 5``."""
    found: Counter = Counter()
    importers = set()
    for path in sorted((_REPO / 'tests').glob('*.py')):
        source = path.read_text(encoding='utf-8')
        reader = 'graphindex.pairstore import' in source or 'import pairstore' in source
        if reader and path != Path(__file__).resolve():
            importers.add(path.stem)
        if path.stem in _MOVED:
            found += _stray_by_function(path.stem, source)
    assert importers <= set(_MOVED), f'list these in _MOVED: {sorted(importers - set(_MOVED))}'
    assert dict(found) == {where: n for where, (n, _why) in _ALLOWED.items()}, (
        'read pairs through graphindex/pairstore.py, or say in _ALLOWED why not')


def test_no_referee_reads_the_pairs_itself():
    """SABOTAGE, 2026-12-26, ``select(Edge)`` put back in ``extractor.py::extract_sql_state``:
    ``AssertionError: read pairs through graphindex/pairstore.py: {'extractor.py': [340]}``."""
    assert len(_referees()) > 10
    found = {p.name: lines for p in _referees()
             if (lines := _stray_pair_reads(p.read_text(encoding='utf-8')))}
    assert not found, f'read pairs through graphindex/pairstore.py: {found}'


@pytest.mark.parametrize('source', [
    'rows = session.exec(select(Edge).where(Edge.store_id == s)).all()',
    'rows = session.exec(select(models.Edge.subject_id))',
    'from zanzibar.graphindex.models import Edge as E',
    "conn.exec_driver_sql('select * from zanzibar_edge_v2')",
    'table = Edge.__table__',
    "conn.exec_driver_sql('SELECT * FROM ZANZIBAR_EDGE')",
    "conn.execute(text(f'select * from {Edge.__tablename__}'))",
    "conn.execute(text('select * from %s' % Edge.__tablename__))",
    "conn.execute(text('select * from {}'.format(models.Edge.__tablename__)))",
    "conn.execute(text('select * from ' + Edge.__tablename__))",
    "t = Edge.__tablename__; conn.execute(text(f'select * from {t}'))",
    'rows = session.exec(select(table(Edge.__tablename__)))',
])
def test_the_guard_sees_a_pair_read(source):
    """SABOTAGE, 2026-12-26: every ``__tablename__`` use allowed again: ``6 failed``,
    ``assert [] == [1]``. ``f'select * from {edge_table}'`` put into ``invariants.py``:
    ``read pairs through graphindex/pairstore.py: {'invariants.py': [1005]}``."""
    assert _stray_pair_reads(source) == [1]


def test_the_guard_passes_what_the_listeners_do():
    assert _stray_pair_reads('name = Edge.__tablename__\nisinstance(obj, Edge)\n'
                             'got = stmt.table.name == name\n'
                             'same = stmt.table.name == Edge.__tablename__\n'
                             'def f():\n    """Reads ``zanzibar_edge_v2``."""\n') == []
