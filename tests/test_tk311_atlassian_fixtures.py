"""
TK-311: the reference Confluence and Jira fixtures, run against DOCUMENTATION-derived
expectations on every backend that can take them.

Provenance (docs/tk311-fixtures-build-2026-12-05.md; docs/tk311-atlassian-semantics-2026-12-05.md):
the expected value of every row below comes from the cited Atlassian rules in sections 6.1
and 6.2 of that doc (via ``tests/atlassian_worlds.py``), NEVER from a backend or the oracle.
So this is a 4-way comparison with the table as the referee of all four: handwritten
expectations, the independent oracle (``tests/oracle.py``), the set engine under both
``SetOps``, and the graph index.

``confluence.fga`` is POSITIVE recursion through a derived relation (``page.can_view`` reads
``can_view from parent`` under ``and``). Until TK-312 (2026-12-08) the graph index refused it
(``CyclicDerivedDependency``) and this module pinned the refusal; the delta processor now
solves the recursive SCC as a least fixpoint, so ``test_confluence_doc_rows[graph-*]`` and the
4-way ``ParityEngine`` prefix run below are the flip's evidence (the old refusal pin became
``test_confluence_compiles_for_the_graph_as_a_recursive_scc``).

Since TK-323 (DEC-31, DEC-32) both fixtures are DATA CENTER; the DC rows and sources are in
docs/tk323-dc-fixtures-build-2026-12-06.md. Rows flagged REASONED (C3, C24, C25, C41, C48, J7, J19,
J25, J33, J43, J44) ship in their own
tests, flagged REASONED in the docstring: the doc derived them by inference, not from a quoted
sentence. J27 (the project-name leak; the DC KB
allow-assignees-to-browse-issues-without-exposing-project-info calls it an effect, treated as
unintended) is excluded by default and is not run.

Sabotage (docs/sabotage-procedure.md), 2026-12-05c. The instrument: ``mismatches`` compares
rows to an answerer. Dropping the expected grant of C1 (alice can_view A, flipped from True to
False in ``CONFLUENCE_ROWS``) while running the matrix tests, literal output::

    FAILED tests/test_tk311_atlassian_fixtures.py::test_confluence_doc_rows[oracle-C1]
    FAILED tests/test_tk311_atlassian_fixtures.py::test_confluence_doc_rows[set:py-C1]
    FAILED tests/test_tk311_atlassian_fixtures.py::test_confluence_doc_rows[set:roaring-C1]
    E   AssertionError: C1 ('...', 'user', 'alice', 'can_view', 'page', 'A'): table says False, oracle says True

The same flip on the Jira row J1 reddens the oracle, both set engines AND the graph index
(``test_jira_doc_rows[graph-J1]``; 7 failed, 289 deselected for the C1+J1 flip together).
Schema-side sabotage, 2026-12-05c, one edit per run, each restored afterwards::

    jira.fga  viewer: (browse_named and licensed) or ...  ->  viewer: browse_named or ...
      4 failed, 160 passed: test_jira_reasoned_rows[{oracle,set:py,set:roaring,graph}-J33]
    confluence.fga  can_view_pages from space  ->  can_view_pages from home_space (in page.can_view)
      6 failed, 117 passed: test_confluence_doc_rows[{oracle,set:py,set:roaring}-{C8,C11}]
    instrument: ``mismatches`` made to ``return []`` (control test)
      1 failed: test_row_comparison_reports_a_flipped_expectation   (E  assert (0 == 1))

TK-323 sabotage, 2026-12-06: ``logged_in_via_anonymous`` given the site switch back (the Cloud
shape) -> 4 failed: ``test_confluence_doc_rows[{oracle,set:py,set:roaring}-C45]``
(``C45 ('...', 'user', 'ola', 'can_view', 'page', 'Q1'): table says True, oracle says False``) and
``test_confluence_parity_engine_runs_four_way_on_a_world_prefix``; jira ``can_edit``
without ``but not archived`` -> 4 failed ``test_jira_doc_rows[{oracle,set:py,set:roaring,graph}-J45]``.
The permanent form of that control is
``test_row_comparison_reports_a_flipped_expectation``: it flips one expected value in a copy and
asserts ``mismatches`` names exactly that row, so the comparison cannot degrade into a no-op.
"""
import pytest
from sqlmodel import Session, SQLModel, create_engine

from tests.atlassian_worlds import (CONFLUENCE_ROWS, CONFLUENCE_WORLD, J_SLICE_ROWS, JIRA_ROWS,
                                    JIRA_WORLD, Row, jira_slice)
from tests.fga_graph_refused import GRAPH_REFUSED
from tests.oracle import Oracle, OracleTuple
from tests.parity import ParityEngine
from tests.test_matrix import GraphBackend
from zanzibar.schema import CyclicDerivedDependency, parse_openfga_schema
from zanzibar.schema.reports import w4_fragment_report
from zanzibar.setengine import ALL_SETOPS, SetEngine

FIXTURE_DIR = __import__('pathlib').Path(__file__).parent / 'fga_schemas'
C_SCHEMA = (FIXTURE_DIR / 'confluence.fga').read_text(encoding='utf-8')
J_SCHEMA = (FIXTURE_DIR / 'jira.fga').read_text(encoding='utf-8')

#: J27 is BUG-DEPENDENT (doc 6.2): not part of the default expectations.
C_ROWS = [r for r in CONFLUENCE_ROWS if r.flag != 'BUG']
J_ROWS = [r for r in JIRA_ROWS if r.flag != 'BUG']


def _split(rows, flag_is_reasoned):
    return [r for r in rows if (r.flag == 'REASONED') == flag_is_reasoned]


def mismatches(rows, answer) -> list[str]:
    """The comparison under test: one line per row whose backend answer differs from the table."""
    out = []
    for r in rows:
        got = answer(r.query)
        if got != r.expected:
            out.append(f'{r.id} {r.query}: table says {r.expected}, backend says {got}')
    return out


# --------------------------------------------------------------------------- backends

def _fresh_session() -> Session:
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    return Session(engine)


class _Answerers:
    """Every backend that can take a fixture, loaded with its whole world."""

    def __init__(self, schema, world, *, with_graph):
        self.world = world
        self.oracle = Oracle(schema, [OracleTuple(*t) for t in world])
        self.sessions = []
        self.by_name = {'oracle': lambda q: self.oracle.check(*q)}
        for ops in ALL_SETOPS:
            session = _fresh_session()
            self.sessions.append(session)
            se = SetEngine(session, 's_' + ops.name, schema, ops=ops)
            for t in world:
                se.add_tuple(*t)
            session.commit()
            self.by_name[f'set:{ops.name}'] = lambda q, se=se: se.check(*q)
        self.graph = None
        if with_graph:
            self.graph = GraphBackend(schema, paranoia=False)
            for t in world:
                assert self.graph.apply(t, 'add'), f'graph refused world tuple {t}'
            if self.graph.proc is not None:
                self.graph.proc.audit_fixpoint()           # I9, all keys, once at the end
            self.by_name['graph'] = self.graph.check

    def close(self):
        for s in self.sessions:
            s.close()
        if self.graph is not None:
            self.graph.close()


@pytest.fixture(scope='module')
def confluence():
    a = _Answerers(C_SCHEMA, CONFLUENCE_WORLD, with_graph=True)
    yield a
    a.close()


@pytest.fixture(scope='module')
def jira():
    a = _Answerers(J_SCHEMA, JIRA_WORLD, with_graph=True)
    yield a
    a.close()


def _ids(rows):
    return [r.id for r in rows]


_PE_PREFIX = 20      # world tuples the 4-way ParityEngine test loads (see its docstring)
_C_BACKENDS = ['oracle'] + [f'set:{o.name}' for o in ALL_SETOPS] + ['graph']   # TK-312: graph joined
_J_BACKENDS = _C_BACKENDS


def _check_row(answerers, backend, row):
    got = answerers.by_name[backend](row.query)
    assert got == row.expected, (
        f'{row.id} {row.query}: table says {row.expected}, {backend} says {got}')


# --------------------------------------------------------------------------- Confluence

@pytest.mark.parametrize('row', _split(C_ROWS, False), ids=_ids(_split(C_ROWS, False)))
@pytest.mark.parametrize('backend', _C_BACKENDS)
def test_confluence_doc_rows(confluence, backend, row):
    """Doc-derived rows (DOC provenance): oracle, both set engines AND the graph index answer the table."""
    _check_row(confluence, backend, row)


@pytest.mark.parametrize('row', _split(C_ROWS, True), ids=_ids(_split(C_ROWS, True)))
@pytest.mark.parametrize('backend', _C_BACKENDS)
def test_confluence_reasoned_rows(confluence, backend, row):
    """REASONED rows (C3, C24, C25, C41, C48): the doc inferred these from DOC rules; no sentence
    states them. They are kept in (open call 3, coordinator decision 2026-12-05a) and flagged so
    a live-instance differential (doc section 7) can overturn them."""
    assert row.flag == 'REASONED'
    _check_row(confluence, backend, row)


def test_confluence_row_counts():
    """53 rows (TK-323: 41 - C31/C32 + 14), 5 REASONED, none excluded: a silently shrunk table is a vacuous gate."""
    assert len(CONFLUENCE_ROWS) == 53 and len(C_ROWS) == 53
    assert sorted(r.id for r in CONFLUENCE_ROWS if r.flag == 'REASONED') == ['C24', 'C25', 'C3', 'C41', 'C48']
    assert sum(r.expected for r in C_ROWS) > 0 and sum(not r.expected for r in C_ROWS) > 0


def test_confluence_compiles_for_the_graph_as_a_recursive_scc():
    """POSITIVE pin (never an xfail), flipped by TK-312: the graph index used to refuse the
    recursive Confluence shape with ``CyclicDerivedDependency``; it now compiles it, with
    ``page.can_view`` as the one recursive SCC, and the ``GRAPH_REFUSED`` registry is empty."""
    rs = parse_openfga_schema(C_SCHEMA)
    assert rs.compiled is not None and rs.compiled.sccs == ((('page', 'can_view'),),)
    assert rs.compiled.plans[('page', 'can_view')].scc == 0
    assert ('page', 'can_view') in rs.schema_info.derived_families
    assert 'confluence.fga' not in GRAPH_REFUSED


def test_confluence_parity_engine_runs_four_way_on_a_world_prefix():
    """The ParityEngine loads a PREFIX of the world op by op (unanimity, I12, paranoia with I9
    and the SCC least-fixpoint audit, and capped full-grid oracle parity after every op) WITH a
    graph side (TK-312; it was three-way before, ``graph_drop_reason`` naming the refusal), then
    answers every row's query unanimously (``check`` raises on a disagreement; the TABLE is
    compared on the whole world by ``test_confluence_doc_rows[graph-*]``).

    A PREFIX, not the whole world: measured 2026-12-08 on a loaded machine, the whole world
    through a 4-way ``ParityEngine`` (paranoia on, ``grid_cap=40``) cost ~200 s for the first 45
    of its 123 tuples and 10 s per op and rising (every scheduled recursive-SCC key clears and
    re-derives its downstream region, plan section 9 call 2), so the full run did not finish in
    an hour. The Jira test above is a slice for the same reason."""
    world = CONFLUENCE_WORLD[:_PE_PREFIX]
    assert len(world) == _PE_PREFIX                  # the prefix must not silently shrink
    pe = ParityEngine(C_SCHEMA, grid_cap=40)
    try:
        assert pe.graph is not None and pe.graph_drop_reason is None
        for t in world:
            assert pe.add_tuple(*t), f'world tuple rejected: {t}'
        for row in C_ROWS:
            assert pe.check(*row.query) in (True, False)      # unanimous across all four
    finally:
        pe.close()


# --------------------------------------------------------------------------- Jira

@pytest.mark.parametrize('row', _split(J_ROWS, False), ids=_ids(_split(J_ROWS, False)))
@pytest.mark.parametrize('backend', _J_BACKENDS)
def test_jira_doc_rows(jira, backend, row):
    """Doc-derived rows (DOC provenance): oracle, both set engines AND the graph index."""
    _check_row(jira, backend, row)


@pytest.mark.parametrize('row', _split(J_ROWS, True), ids=_ids(_split(J_ROWS, True)))
@pytest.mark.parametrize('backend', _J_BACKENDS)
def test_jira_reasoned_rows(jira, backend, row):
    """REASONED rows (J7, J19, J25, J33, J43, J44): inferred from DOC rules, not quoted (doc 6.2). Kept
    in and flagged; J27 (bug behaviour) is excluded, see the module docstring."""
    assert row.flag == 'REASONED'
    _check_row(jira, backend, row)


def test_jira_row_counts():
    """45 rows of which J27 is BUG-DEPENDENT and excluded: 44 run, 6 REASONED (TK-323)."""
    assert len(JIRA_ROWS) == 45 and len(J_ROWS) == 44
    assert [r.id for r in JIRA_ROWS if r.flag == 'BUG'] == ['J27']
    assert sorted(r.id for r in JIRA_ROWS if r.flag == 'REASONED') == ['J19', 'J25', 'J33', 'J43', 'J44', 'J7']


def test_jira_compiles_for_the_graph_with_a_derived_family():
    """jira.fga is a graph-servable boolean schema (doc 4); confluence.fga joined it with TK-312."""
    rs = parse_openfga_schema(J_SCHEMA)
    assert rs.compiled is not None and rs.compiled.plans
    assert ('ticket', 'can_view') in rs.schema_info.derived_families


def test_jira_parity_engine_runs_four_way_on_a_slice():
    """4-way (graph joins, ``graph_drop_reason`` is None): per-op unanimity + I12 + full-grid
    oracle parity + paranoia + I9 on a slice of the world, then the slice's rows."""
    world = jira_slice()
    assert 10 <= len(world) <= 20, len(world)        # the slice must not silently empty
    rows = [r for r in J_ROWS if r.id in J_SLICE_ROWS]
    assert len(rows) == 4
    pe = ParityEngine(J_SCHEMA, grid_cap=40)
    try:
        assert pe.graph is not None and pe.graph_drop_reason is None
        for t in world:
            assert pe.add_tuple(*t), f'slice tuple rejected: {t}'
        assert not mismatches(rows, lambda q: pe.check(*q))
    finally:
        pe.close()


# --------------------------------------------------------------------------- the fragment

def _failing_fields(schema, world):
    rep = w4_fragment_report(schema, world)
    return rep.in_fragment, sorted(name for name, ok in rep.fields if not ok)


def test_w4_fragment_report_for_both_fixtures():
    """RECORDED, not asserted-by-hope (measured 2026-12-05c, schema half plus the store of the
    whole world; the store fields are True for both worlds): neither fixture is in
    ``W4Fragment``. TK-323 (DC) moved confluence.fga from failing ``computedOrDirect`` +
    ``computedOnlyOperands`` to ALSO failing ``twoStrata`` (measured 2026-12-06, probe by the
    planner): ``page.can_add_restrictions`` / ``can_remove_restrictions`` read ``can_edit``, a
    third stratum above ``can_view``; that arm is the sourced DC rule (page-restrictions-139414:
    edit access plus Restrict or Admin). jira.fga fails all three, unchanged. A change to
    the proven fragment, or to a fixture, moves these and is a deliberate edit."""
    assert _failing_fields(C_SCHEMA, CONFLUENCE_WORLD) == (
        False, ['computedOnlyOperands', 'computedOrDirect', 'twoStrata'])
    assert _failing_fields(J_SCHEMA, JIRA_WORLD) == (
        False, ['computedOnlyOperands', 'computedOrDirect', 'twoStrata'])
    assert _failing_fields(C_SCHEMA, ()) == _failing_fields(C_SCHEMA, CONFLUENCE_WORLD)


# --------------------------------------------------------------------------- the instrument

def test_row_comparison_reports_a_flipped_expectation(confluence):
    """Permanent sabotage control (docs/sabotage-procedure.md): drop one expected grant (flip C1
    from ALLOW to DENY) in a COPY of the table and ``mismatches`` must name exactly C1 against the
    oracle, and report nothing on the true table. Without this, a ``mismatches`` that always
    returned ``[]`` would leave the ``mismatches``-based ParityEngine row assertions green. (The
    per-row ``_check_row`` tests are separately shown to catch a flip by the J14 sabotage.)"""
    answer = confluence.by_name['oracle']
    assert mismatches(C_ROWS, answer) == []
    sabotaged = [Row(r.id, r.query, (not r.expected) if r.id == 'C1' else r.expected, r.flag)
                 for r in C_ROWS]
    got = mismatches(sabotaged, answer)
    assert len(got) == 1 and got[0].startswith('C1 '), got
    assert 'table says False, backend says True' in got[0]


def test_graph_refused_registry_is_exactly_the_refused_fixtures():
    """The registry is a PARTITION of the corpus, derived by compiling every fixture: a fixture
    in it must still be refused, a fixture outside it must compile. Without this, a fixture added
    to the glob consumers' registry by hand could go stale in either direction."""
    refused = {}
    for p in sorted(FIXTURE_DIR.glob('*.fga')):
        try:
            parse_openfga_schema(p.read_text(encoding='utf-8'))
        except CyclicDerivedDependency as e:
            refused[p.name] = type(e)
        except Exception:
            # other fixtures need object_wildcard_shapes etc.; they are not the registry's concern
            # unless the failure IS the registered refusal, so only a registered name matters
            if p.name in GRAPH_REFUSED:
                raise
    assert refused == GRAPH_REFUSED == {}      # TK-312 lifted the one refusal, confluence.fga
