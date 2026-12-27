""""What can X see" of one object type and/or relation (``Store.lookup`` with filters) gives
exactly the unfiltered answer filtered, and reads no more than that: random worlds on pairs
stored as rows and as sets, on SQLite and (``ZANZIBAR_TEST_DSN``) PostgreSQL, against
``filter_result(lookup())`` (the reads it replaces) and the oracle. And ``result_keys``, which
turns the answer into names, loads no ``Node`` object.

Row: TK-386. Sabotage runs are in the docstrings of the tests that went red.
"""
from __future__ import annotations

from collections import Counter

import pytest
from sqlalchemy import event, text
from sqlmodel import Session

import tests.test_tk369_pair_reads as t369
from tests.dbengine import _sqlite_file_engine, rdbms_dsn, rdbms_required, shared_engine
from tests.test_bulk_build import _seed_source
from tests.test_tk381_see_all import WILD, WILD_FACTS, WILD_OWC, World, drawn_worlds
from zanzibar.graphindex import pairreads
from zanzibar.graphindex.wildcard import LookupResult
from zanzibar.schema.errors import UndeclaredTypeOrRelation
from zanzibar.store import StaleLookupIds, Store

pytestmark = pytest.mark.filterwarnings('ignore')

FORMS = pytest.mark.parametrize('name', ['rows', 'sets'])


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk386.db')
    yield e
    e.dispose()


def _named(w: World, form: str):
    side = w.rows if form == 'rows' else w.sets
    side.idx.sets_form = form == 'sets'
    return side


def _parts(res: LookupResult):
    return (res.node_ids, res.markers, res.excluded_node_ids, res.implicit_keys,
            res.implicit_excluded_keys)


def _kinds(w: World):
    """Both filters, the type alone, the relation alone; and one that matches nothing."""
    declared = sorted(w.ast)
    return ([*declared, *((t, None) for t in sorted({t for t, _ in declared})),
             *((None, r) for r in sorted({r for _, r in declared}))],
            declared)


def _compare(w: World, side, seen: Counter) -> None:
    kinds, declared = _kinds(w)
    subjects = [*w.subjects, ('member', 'group', 'ghost')]      # an entity nobody wrote
    for subject in subjects:
        sp, st, sn = subject
        if st not in {t for t, _ in w.ast} | {'user'}:
            continue
        whole = side.lookup(*subject)
        itself = side._reads_self_relation(sp, st, sn)
        for ot, rel in kinds:
            where = (subject, ot, rel)
            got = side._lookup_filtered(sp, st, sn, ot, rel)
            want = side.filter_result(whole, ot, rel)
            assert _parts(got) == _parts(want), where
            seen['ids'] += len(want.node_ids)
            seen['markers'] += len(want.markers)
            seen['implicit'] += len(want.implicit_keys)
            seen['self ids'] += itself * len(want.node_ids)
            seen[f'kind {(ot is None, rel is None)}'] += bool(want.node_ids)
        for ot, rel in declared:
            got = side._lookup_filtered(sp, st, sn, ot, rel)
            names = side._result_names(got)
            for name in sorted({n for _, t, n in w.objects if t == ot and n != '*'}):
                allowed = name in names or (ot, rel, 'all') in got.markers
                assert allowed is w.oc(sp, st, sn, rel, ot, name), (subject, ot, rel, name)
                seen['oracle allow' if allowed else 'oracle deny'] += 1


@pytest.mark.parametrize('seed', range(3))
def test_same_answers(engine, monkeypatch, seed):
    """By turns: rows of 8 object ids and statements of 3 ids; small rows; the real layout.

    Sabotage (2026-12-27), one change to the code at a time, ``test_same_answers[0]`` red for
    each as ``AssertionError`` naming ``(subject, type, relation)``, then restored:

    * ``_matching_rows`` lists leaf nodes -- ``(('...', 'user', 'u0'), 'doc', None)``
    * ``_matching_rows`` ignores the relation filter -- ``(..., 'doc', 'banned')``
    * ``reached_of`` drops ``w.type = :ot`` -- ``(..., 'folder', 'viewer')``
    * ``reached_of`` reads any family of a chunk -- ``(..., 'doc', 'can_view')``
    * ``_lookup_matching`` asks no residue -- ``(..., 'doc', 'can_view')``
    * ``_derived_of`` needs the type to be given -- ``(..., None, 'can_view')``
    * ``_matching_sets`` asks no wildcard node -- ``(..., 'group', 'plain')``
    * ``_matching_rows`` asks no subject wildcard node -- ``(..., 'doc', 'flagged')``
    * ``_self_lookup``'s derived loop skips every relation --
      ``(('member', 'group', 'g1'), 'doc', 'can_view', 'd3')``
    * ``_self_lookup``'s declared keys are not filtered --
      ``(('editor', 'doc', 'd4'), 'doc', 'banned')``"""
    if seed < 2:
        t369._small(monkeypatch, tiny=seed == 0)
    seen: Counter = Counter()
    with Session(engine) as s:
        for n, (_family, one) in enumerate(drawn_worlds(seed)):
            w = World(s, one, n, src=f'src{n}', rows=f'rows{n}', sets=f'sets{n}')
            for form in ('rows', 'sets'):
                _compare(w, _named(w, form), seen)
    for key, floor in FLOORS.items():
        assert seen[key] >= floor, (key, seen)


FLOORS = {'ids': 3000, 'markers': 20, 'implicit': 20, 'self ids': 100,
          'oracle allow': 300, 'oracle deny': 1000, 'kind (False, False)': 100,
          'kind (False, True)': 100, 'kind (True, False)': 100}


# --------------------------------------------------------------------------- #
# The public call
# --------------------------------------------------------------------------- #

SEEN = '''
type user
type group
  relations
    define member: [user]
type doc
  relations
    define viewer: [user, group#member]
    define banned: [user]
    define can_view: viewer but not banned
type wiki
  relations
    define reader: [user, group#member]
    define open: [user]
    define can_read: reader and open
'''
ME = ('...', 'user', 'al')


def _seen_facts(others: int):
    """al is in a group that sees 4 docs; ``others`` wikis, on which al has two other
    relations and a derived one, are none of the question's business."""
    facts = [('...', 'user', 'al', 'member', 'group', 'g')]
    for i in range(4):
        facts.append(('member', 'group', 'g', 'viewer', 'doc', f'd{i}'))
    facts.append(('...', 'user', 'al', 'banned', 'doc', 'd0'))
    for i in range(others):
        for rel in ('reader', 'open'):
            facts.append(('member', 'group', 'g', rel, 'wiki', f'w{i}') if rel == 'reader'
                         else ('...', 'user', 'al', rel, 'wiki', f'w{i}'))
    return SEEN, frozenset(), facts


@FORMS
def test_the_public_call_and_its_names(engine, monkeypatch, name):
    """``Store.lookup`` with filters, then the names, without one ``Node`` object loaded; the
    refusals are those from before.

    Sabotage (2026-12-27): ``result_keys`` also loads the nodes -- both forms red,
    ``Failed: a Node object was loaded``."""
    with Session(engine) as s:
        store = _store(s, name, 30)
        want = {('doc', f'd{i}', 'can_view') for i in (1, 2, 3)}
        monkeypatch.setattr(type(store.widx.idx), '_load_nodes',
                            lambda *a: pytest.fail('a Node object was loaded'))
        got = store.lookup('user:al', object_type='doc', relation='can_view')
        assert store.result_keys(got) == want and store.excluded_keys(got) == set()
        assert {k[0] for k in store.result_keys(store.lookup('user:al', object_type='doc'))} == {
            'doc'}
        assert len(store.result_keys(store.lookup('user:al', relation='can_read'))) == 30
        for bad in (dict(object_type='nope'), dict(relation='nope'),
                    dict(object_type='doc', relation='reader')):
            with pytest.raises(UndeclaredTypeOrRelation):
                store.lookup('user:al', **bad)
        with pytest.raises(TypeError, match='must be a str or None'):
            store.lookup('user:al', object_type=1)


def _store(session, form: str, others: int, app: str = 'app') -> Store:
    """A ``Store`` on ``_seen_facts(others)``, its index in the given form."""
    text_, owc, facts = _seen_facts(others)
    _seed_source(session, app, text_, owc, facts)
    t369._build(session, app, app, sets=form == 'sets')
    store = Store(session, app)
    store.widx.idx.sets_form = form == 'sets'
    return store


@FORMS
def test_a_dead_id_is_still_refused(engine, monkeypatch, name):
    """``result_keys`` refuses exactly the ids with no node, this store's or nobody's.

    Sabotage (2026-12-27): ``_node_keys`` drops the count test, or the store test -- both
    forms red, ``Failed: DID NOT RAISE StaleLookupIds``."""
    monkeypatch.setattr('zanzibar.store._store.IDS_PER_STATEMENT', 3)
    with Session(engine) as s:
        store = _store(s, name, 3)
        got = store.lookup('user:al', object_type='doc')
        ids = set(got.node_ids)
        assert len(ids) > 3 and len(store.result_keys(got)) == len(ids)
        foreign = next(iter(_store(s, name, 3, app='other').lookup(
            'user:al', object_type='doc').node_ids))
        assert foreign not in ids
        for dead in (10 ** 9, foreign):
            for field, result in (('node_ids', LookupResult(node_ids=ids | {dead})),
                                  ('excluded_node_ids',
                                   LookupResult(excluded_node_ids=ids | {dead}))):
                read = store.result_keys if field == 'node_ids' else store.excluded_keys
                with pytest.raises(StaleLookupIds, match=str(dead)):
                    read(result)


# --------------------------------------------------------------------------- #
# It reads what it answers
# --------------------------------------------------------------------------- #

def _rows_read(engine, session, ask):
    """``ask()``, and the rows its SELECTs return: each one is run again and counted."""
    heard: list = []

    def note(conn, cursor, statement, parameters, context, executemany):
        heard.append((statement, parameters))
    event.listen(engine, 'before_cursor_execute', note)
    try:
        answer = ask()
    finally:
        event.remove(engine, 'before_cursor_execute', note)
    total = 0
    for statement, parameters in heard:
        if statement.lstrip().lower().startswith('select'):
            total += session.connection().exec_driver_sql(
                f'select count(*) from ({statement}) as counted', parameters).scalar_one()
    return answer, total, [q for q, _ in heard]


@FORMS
def test_unrelated_rows_are_not_read(engine, monkeypatch, name):
    """al sees 3 docs through a group and 200 wikis three ways. A question about docs returns a
    handful of rows, and so do the names; the pairs are read by ONE statement. The unfiltered
    lookup, the control, returns hundreds. Chunks of 8 ids, so that the sets form cannot hide
    the wikis inside the docs' rows.

    Sabotage (2026-12-27): ``Store.lookup`` calls ``filter_result(lookup())`` again -- both
    forms red, ``assert 1625 < 20`` (rows) and ``assert 995 < 20`` (sets);
    ``_matching_rows`` filters neither type nor relation -- rows red, ``assert 609 == 3``;
    ``reached_of`` drops ``kind`` from ``reach_where`` -- sets red, ``assert 609 == 3``."""
    t369._small(monkeypatch, tiny=False)
    with Session(engine) as s:
        store = _store(s, name, 200)
        res, rows, statements = _rows_read(
            engine, s, lambda: store.lookup('user:al', object_type='doc', relation='can_view'))
        assert len(res.node_ids) == 3
        assert rows < 20, rows
        assert len(t369._on_pairs(statements)) == 1, statements
        keys, rows, _ = _rows_read(engine, s, lambda: store.result_keys(res))
        assert len(keys) == 3 and rows == 3, rows
        _, rows, _ = _rows_read(engine, s, lambda: store.lookup('user:al'))
        assert rows > (200 if name == 'rows' else 100), rows        # the control


@FORMS
def test_a_group_reads_and_checks_only_the_kind_asked(engine, monkeypatch, name):
    """A userset subject decides objects by ``check``: those of other types are neither checked
    nor loaded, and the reach of its nodes is still read once, not by every check.

    Sabotage (2026-12-27): ``_self_lookup``'s derived loop takes every relation -- red,
    ``assert 417 < 40``; ``_keep_reach`` does nothing -- red on rows and sets,
    ``assert 6 <= 4``."""
    with Session(engine) as s:
        side = _store(s, name, 200).widx
        me = ('member', 'group', 'g')
        assert side._reads_self_relation(*me)
        res, _, narrow = _rows_read(
            engine, s, lambda: side._lookup_filtered(*me, 'doc', 'can_view'))
        assert len(res.node_ids) == 4
        assert len(narrow) < 40, len(narrow)
        _, _, whole = _rows_read(engine, s, lambda: side.lookup(*me))
        assert len(whole) > 200                                     # the control: every wiki
        assert len(t369._on_pairs(narrow)) <= 4, t369._on_pairs(narrow)


@FORMS
def test_inside_a_write_it_reads_what_lookup_reads(engine, monkeypatch, name):
    """While a write call holds staged rows, the filtered read is ``lookup``'s, which sees them.

    Sabotage (2026-12-27): the ``opened`` test dropped -- both forms red,
    ``assert [] == [1]``."""
    with Session(engine) as s:
        w = World(s, _seen_facts(3))
        side = _named(w, name)
        asked = []
        real = side.lookup
        monkeypatch.setattr('zanzibar.graphindex.wildcard.opened', lambda *a: object())
        monkeypatch.setattr('zanzibar.graphindex.core.opened', lambda *a: None)
        monkeypatch.setattr(side, 'lookup', lambda *a: asked.append(1) or real(*a))
        monkeypatch.setattr(side, 'filter_result', lambda res, *a: res)
        monkeypatch.setattr(side, '_collect_reachable', lambda *a: None)
        monkeypatch.setattr(side, '_collect_residue_memberships', lambda *a: None)
        side._lookup_filtered(*ME, 'doc', 'can_view')
        assert asked == [1]


def test_markers_past_one_statement_of_wildcard_shapes(engine, monkeypatch):
    """More wildcard shapes of the kind than one statement asks for: the later ones are read.

    Sabotage (2026-12-27): ``pairreads.reached_of`` stops after its first statement -- red,
    ``assert {('doc', 'extra', 'all')} == {..., ('doc', 'owner', 'all')}``."""
    two = WILD.replace('    define banned: [user]\n',
                       '    define banned: [user]\n    define extra: [user]\n')
    facts = [*WILD_FACTS, ('...', 'user', 'al', 'extra', 'doc', '*')]
    monkeypatch.setattr(pairreads, 'KEYS_PER_STATEMENT', 1)
    with Session(engine) as s:
        w = World(s, (two, WILD_OWC | {('doc', 'extra')}, facts))
        side = _named(w, 'sets')
        got = side._lookup_filtered(*ME, 'doc', None)
        assert got.markers == {('doc', 'owner', 'all'), ('doc', 'extra', 'all')}, got.markers


# --------------------------------------------------------------------------- #
# Gaps found by the independent check of TK-386: weakenings that no test above noticed
# --------------------------------------------------------------------------- #

@FORMS
def test_an_index_that_remembers_the_other_form_reads_again(engine, name):
    """Another process rebuilt the store in the other form: a filtered lookup that still takes
    it for the old one must notice, not answer from tables that are now empty.

    Sabotage (2026-12-27): ``_matching_rows`` ignores the guard's row -- red,
    ``assert set() == {('doc', 'd1', 'can_view'), ...}``."""
    with Session(engine) as s:
        store = _store(s, name, 3)
        for kind in (dict(object_type='doc', relation='can_view'), dict(relation='can_view')):
            store.widx.idx.sets_form = name != 'sets'
            got = store.lookup('user:al', **kind)
            assert store.result_keys(got) == {('doc', f'd{i}', 'can_view') for i in (1, 2, 3)}
            assert store.widx.idx.sets_form is (name == 'sets')


def test_names_keep_the_keys_without_a_node(engine):
    """Answers that have no node are names already, and both translations keep them.

    Sabotage (2026-12-27): ``result_keys`` / ``excluded_keys`` leaves them out -- red,
    ``assert set() == {('doc', 'x', 'viewer')}``."""
    with Session(engine) as s:
        store = _store(s, 'rows', 1)
        key = ('doc', 'x', 'viewer')
        assert store.result_keys(LookupResult(implicit_keys={key})) == {key}
        assert store.excluded_keys(LookupResult(implicit_excluded_keys={key})) == {key}


LEADS = '''
type user
type group
  relations
    define lead: [user]
    define member: [user] or lead
type doc
  relations
    define viewer: [group#member, group:*#member]
'''


@FORMS
def test_a_group_has_what_its_wider_relations_were_given(engine, name):
    """The leads of a group are its members: a document given to the members, or to the members
    of every group, is the leads' too, though their own node reaches neither.

    Sabotage (2026-12-27): ``_self_lookup`` collects nothing from the other nodes -- both forms
    red, ``assert set() == {'d1', 'd2'}``; ``_collect_matching_node`` gives a wildcard node no
    star -- both red, and another group's document is listed:
    ``assert {'d1', 'd2', 'd3'} == {'d1', 'd2'}``."""
    facts = [('...', 'user', 'al', 'lead', 'group', 'g'),
             ('member', 'group', 'g', 'viewer', 'doc', 'd1'),
             ('member', 'group', '*', 'viewer', 'doc', 'd2'),
             ('member', 'group', 'other', 'viewer', 'doc', 'd3')]
    with Session(engine) as s:
        side = _named(World(s, (LEADS, frozenset(), facts)), name)
        for kind in (('doc', 'viewer'), ('doc', None), (None, 'viewer')):
            got = side._lookup_filtered('lead', 'group', 'g', *kind)
            assert side._result_names(got) == {'d1', 'd2'}, kind


# --------------------------------------------------------------------------- #
# Plans
# --------------------------------------------------------------------------- #

def _plans(engine, session, store):
    """The plan of every SELECT of a filtered lookup (a person's and a group's, each filter)
    and of the names."""
    heard: list = []

    def note(conn, cursor, statement, parameters, context, executemany):
        heard.append((statement, parameters))
    event.listen(engine, 'before_cursor_execute', note)
    try:
        for kind in (dict(object_type='doc', relation='can_view'), dict(object_type='doc'),
                     dict(relation='can_view')):
            store.result_keys(store.lookup('user:al', **kind))
            store.widx._lookup_filtered('member', 'group', 'g', kind.get('object_type'),
                                        kind.get('relation'))
    finally:
        event.remove(engine, 'before_cursor_execute', note)
    explain = 'explain query plan ' if engine.dialect.name == 'sqlite' else 'explain '
    plans = {}
    for statement, parameters in heard:
        if statement.lstrip().lower().startswith('select'):
            plans[statement] = [str(r[-1]) for r in session.connection().exec_driver_sql(
                explain + statement, parameters)]
    return plans


def _names_plan(plans):
    found = [p for q, p in plans.items()
             if q.lstrip().lower().startswith('select zanzibar_node.type, zanzibar_node.name')]
    assert found, list(plans)
    return found


@FORMS
def test_every_statement_takes_an_index(tmp_path, name):
    """SQLite with no statistics: nothing scans a table, and the names are found by primary
    key, not by reading the store's index.

    Sabotage (2026-12-27): ``_node_keys`` asks ``store_id = :store`` -- red, the plan is
    ``SEARCH zanzibar_node USING COVERING INDEX sqlite_autoindex_zanzibar_node_1
    (store_id=?)`` (on full Jira the names did not finish in ten minutes)."""
    e = _sqlite_file_engine(tmp_path / 'plan.db')
    with Session(e) as s:
        store = _store(s, name, 5)
        assert not s.execute(text(
            "select name from sqlite_master where name = 'sqlite_stat1'")).all()
        plans = _plans(e, s, store)
    e.dispose()
    scans = {q: p for q, p in plans.items() if any(
        line.startswith(('SCAN zanzibar_', 'SCAN n', 'SCAN r', 'SCAN w', 'SCAN o'))
        for line in p)}
    assert not scans, scans
    for plan in _names_plan(plans):
        assert plan == ['SEARCH zanzibar_node USING INTEGER PRIMARY KEY (rowid=?)'], plan


@FORMS
def test_postgres_uses_indexes(engine, name):
    """With sequential scans priced out, none is left in any plan: every statement has an index
    to take. The names go by the primary key."""
    if engine.dialect.name != 'postgresql':
        pytest.fail('a server test')
    with Session(engine) as s:
        store = _store(s, name, 5)
        s.execute(text('set local enable_seqscan = off'))
        plans = _plans(engine, s, store)
    scans = {q: p for q, p in plans.items() if any('Seq Scan on zanzibar' in line for line in p)}
    assert not scans, scans
    for plan in _names_plan(plans):
        assert any('zanzibar_node_pkey' in line for line in plan), plan


if rdbms_dsn() is None and not rdbms_required():
    del test_postgres_uses_indexes
