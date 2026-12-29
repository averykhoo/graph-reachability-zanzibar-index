"""A read of the graph index answers from one moment, or refuses: a rebuild, a write, or a write
and a rebuild are committed between every two statements of each read, on edge rows and on
pair sets. Also the statement counts that keep it so. Runs on SQLite, and on PostgreSQL with
``ZANZIBAR_TEST_DSN``.

Rows: TK-380, TK-387. Design: docs/tk380-rebuild-span-2026-12-27.md.

RED on the code before the change (b16f0f8, SQLite, 2026-12-27): ``38 failed, 6 passed``.
``check user:al can_view doc:1``, rebuild before the 2nd statement: ``'neither state', True,
False, False`` (a banned person allowed). ``check user:zed can_view doc:2``, the write that
grants everyone and bans zed, no rebuild: ``'neither state', True, False, False``. Checks, per
strike: ``34 wrong``, ``27 wrong``, ``21 wrong``, ``3 wrong``. ``lookup user:al`` answered short
with no error (``[('doc', '1', 'viewer')]``). The statement counts were 2 for a plain check.

Sabotage (2026-12-27, SQLite; each in ``wildcard.py`` unless said):

* ``_reads_in_one_statement`` False: checks ``30 wrong``, ``('check user:al can_view doc:1'``...
* ``_at_one_moment`` returns without comparing: lookups ``10 wrong``, ``'lookup group:g#member'``
  ``StaleLookupIds``;
* after the last attempt, one more read returned unverified: ``DID NOT RAISE StaleLookupIds``;
* names numbered by any build (no ``_of_one_build``): ``3 wrong``, ``ValueError: excluded name
  'al' has no id``;
* a person's ``lookup`` back to ``_lookup``: ``14 wrong`` (``lookup user:al``, short answers);
* ``_forward_ordinals`` takes any generation: ``DID NOT RAISE StaleLookupIds``;
* ``_position`` without the newest outbox id and cursor: ``2 wrong``,
  ``'lookup_reverse can_view doc:2'``, ``'neither state'``;
* a seed ``w_any`` counts unwitnessed: not seen here; ``test_tk138_userset_self_relation.py::
  test_seed_shape_wildcard_unwitnessed_entity_is_denied``, ``graph=True oracle=False``;
* ``_position`` without ``_also_moves``: ``assert (26, ...) != (26, ...)`` in the write with no
  outbox row;
* without the name list in ``_node_ids_where`` / ``pairreads._ids_where``: the plan has
  ``(store_id=? AND predicate=? AND type=?)``;
* the check of a moved userset not compared: ``allowed at no moment, struck before statement
  [2]``; a userset bitmap, or reverse bitmap, not compared: ``StaleLookupIds`` over one rebuild
  in the caller's ids reads;
* never the locked attempt: ``_KeptMoving`` in ``test_after_three_discards``;
* ``checkreads.py::derived`` ignores the form marker: not seen here; ``test_tk369_pair_reads.py::
  test_a_wrong_guess_of_the_form_is_corrected``.
"""
from __future__ import annotations

import warnings
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, event
from sqlmodel import Session

from tests.dbengine import another_engine, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_tk369_pair_reads import _build
from zanzibar.bitmap_lookup import BitmapIds
from zanzibar.graphindex import id_map, wildcard as wildcard_module
from zanzibar.graphindex.models import IndexEntity
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.store import Store, rebuild_index

pytestmark = pytest.mark.filterwarnings('ignore')

SCHEMA = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, user:*, group#member]
    define banned: [user, group#member]
    define can_view: viewer but not banned
'''


def t(subject, relation, obj):
    """``('user:al' | 'group:g#member' | 'user:*', relation, 'doc:1')`` as a raw 6-tuple."""
    head, _, predicate = subject.partition('#')
    return (predicate or '...', *head.split(':'), relation, *obj.split(':'))


#: The first state. al and group h are banned under a grant to everyone on doc 1 and doc 2.
A = [t('user:*', 'viewer', 'doc:1'), t('user:al', 'banned', 'doc:1'),
     t('user:bo', 'viewer', 'doc:2'), t('user:al', 'viewer', 'doc:3'),
     t('user:cy', 'member', 'group:g'), t('group:g#member', 'viewer', 'doc:3'),
     t('group:g#member', 'viewer', 'doc:4'), t('user:di', 'member', 'group:h'),
     t('group:h#member', 'banned', 'doc:1')]
#: One commit of the index each. The first grants everyone and bans, at once, two who have no node yet:
#: no moment lets them in. The others move and take away grants.
CHANGES = {
    'ban the newcomers': ([t('user:*', 'viewer', 'doc:2'), t('user:zed', 'banned', 'doc:2'),
                           t('group:new#member', 'banned', 'doc:2')], []),
    'move al': ([t('user:*', 'viewer', 'doc:3')], [t('user:al', 'viewer', 'doc:3'),
                                                   t('user:al', 'banned', 'doc:1')]),
    'revoke': ([t('user:cy', 'banned', 'doc:4')], [t('group:g#member', 'viewer', 'doc:3'),
                                                   t('user:bo', 'viewer', 'doc:2')]),
}


def _check(q):
    return lambda st: st.widx.check(*q)


def _reachable(q):
    return lambda st: st.widx.idx.check_reachable(*q)


def _checks():
    for s in ('user:al', 'user:bo', 'user:cy', 'user:zed', 'user:*', 'group:g#member',
              'group:h#member', 'group:new#member'):
        for rel in ('viewer', 'can_view'):
            for doc in ('doc:1', 'doc:2', 'doc:3', 'doc:4'):
                yield f'check {s} {rel} {doc}', _check(t(s, rel, doc))
    for s, obj in (('user:cy', 'group:g'), ('group:g#member', 'doc:3')):
        rel = 'member' if obj.startswith('group') else 'viewer'
        yield f'check_reachable {s} {rel} {obj}', _reachable(t(s, rel, obj))


def _named(store, result):
    return (sorted(store.result_keys(result)), sorted(result.markers),
            sorted(store.excluded_keys(result)))


def _bitmap(found):
    return (sorted(found.bitmap()), found.covers_all, sorted(found.unmapped))


def _ids_named(store, found, type_):
    """A bitmap by name: a rebuild numbers the names afresh."""
    table = IndexEntity.__table__
    names = dict(store.session.connection().execute(table.select().with_only_columns(
        table.c.ordinal, table.c.name).where(
        table.c.store_id == store.store_id, table.c.type == type_)).all())
    return (sorted(names[i] for i in found.bitmap()), found.covers_all, sorted(found.unmapped))


#: The caller's own numbering, which no rebuild moves.
_CALLER = ['1', '2', '3', '4', 'al', 'bo', 'cy', 'di', 'g', 'h', 'new', 'zed']
CALLER_IDS = BitmapIds('tk380', lambda names: {n: _CALLER.index(n) for n in names})


def _callers(_store, found):
    return (sorted(_CALLER[i] for i in found.bitmap()), found.covers_all,
            sorted(found.unmapped),
            sorted(_CALLER[i] for i in found.excluded_bitmap()))


def _lookups():
    """``name -> (read, say)``: ``read`` is struck, ``say`` then names its answer."""
    out = {}
    for s in ('user:al', 'user:bo', 'user:cy', 'user:zed', 'group:g#member', 'group:h#member'):
        q = t(s, 'x', 'x:x')[:3]
        out[f'lookup {s}'] = (lambda st, q=q: st.lookup(*q), _named)
        out[f'filtered lookup {s}'] = (
            lambda st, q=q: st.lookup(*q, object_type='doc', relation='can_view'), _named)
        # one type over several relations: a userset takes a statement for each
        out[f'type lookup {s}'] = (lambda st, q=q: st.lookup(*q, object_type='doc'), _named)
        out[f'lookup_bitmap {s}'] = (
            lambda st, q=q: st.lookup_bitmap(*q, object_type='doc', relation='can_view'),
            lambda st, r: _ids_named(st, r, 'doc'))
    # a userset's ids are read and then named: compared as one read, whoever numbers them
    out["caller's ids lookup_bitmap group:g#member"] = (
        lambda st: st.lookup_bitmap('member', 'group', 'g', object_type='doc',
                                    relation='can_view', ids=CALLER_IDS), _callers)
    for doc in ('1', '2', '3'):
        out[f"caller's ids lookup_reverse_bitmap doc:{doc}"] = (
            lambda st, d=doc: st.lookup_reverse_bitmap(
                'can_view', 'doc', d, subject_type='group', subject_predicate='member',
                ids=CALLER_IDS), _callers)
        for rel in ('viewer', 'can_view'):
            out[f'lookup_reverse {rel} doc:{doc}'] = (
                lambda st, r=rel, d=doc: st.lookup_reverse(r, 'doc', d), _named)
            for type_, predicate in (('user', '...'), ('group', 'member')):
                out[f'lookup_reverse_bitmap {rel} doc:{doc} {type_}'] = (
                    lambda st, r=rel, d=doc, ty=type_, p=predicate: st.lookup_reverse_bitmap(
                        r, 'doc', d, subject_type=ty, subject_predicate=p),
                    lambda st, res, ty=type_: (*_ids_named(st, res, ty), _excluded(st, res, ty)))
    return out


def _excluded(store, found, type_):
    table = IndexEntity.__table__
    names = dict(store.session.connection().execute(table.select().with_only_columns(
        table.c.ordinal, table.c.name).where(
        table.c.store_id == store.store_id, table.c.type == type_)).all())
    return sorted(names[i] for i in found.excluded_bitmap())


@contextmanager
def _struck(engine, at, strike):
    """``strike()`` runs before the ``at``-th statement of ``engine``; ``hit`` says it did."""
    hit, count = [], [0]

    def before(*_):
        count[0] += 1
        if count[0] == at:
            hit.append(True)
            strike()
    event.listen(engine, 'before_cursor_execute', before)
    try:
        yield hit
    finally:
        event.remove(engine, 'before_cursor_execute', before)


class World:
    """One store in one form, a reader whose statements each see the latest commit, and a
    writer of its own."""

    def __init__(self, tmp_path, sets):
        self.sets = sets
        self.shared = shared_engine(tmp_path, 'tk380.db')
        with Session(self.shared) as s:
            store = Store(s, 'src', schema=SCHEMA)
            for raw in A:
                store.add_tuple(*raw)
            s.commit()
            self._rebuild(s)        # into the form this world is of
        # SQLite as a caller gets it: no transaction around the reads.
        self.engine = (create_engine(self.shared.url)
                       if self.shared.dialect.name == 'sqlite' else self.shared)
        self.other = another_engine(self.shared)
        self.session = Session(self.engine)
        self.store = Store(self.session, 'src')

    def _rebuild(self, session):
        _build(session, 'src', 'src', sets=self.sets, how=rebuild_index)

    def change(self, adds, removes, *, rebuild):
        """The writes are logged and committed, then applied to the index by ONE commit, so no
        state of the index has a part of them; ``rebuild``: then it is built again."""
        with warnings.catch_warnings(), Session(self.other) as s:
            warnings.simplefilter('ignore')
            store = Store(s, 'src')
            for raw in adds:
                store.source.add(*raw)
            for raw in removes:
                store.source.remove(*raw)
            s.commit()
            store.catch_up()
            if rebuild:
                self._rebuild(s)

    def strikes(self):
        """``name -> (strike, undo, whether the state changes)``."""
        def rebuild():
            with Session(self.other) as s:
                self._rebuild(s)
        out = {'rebuild': (rebuild, lambda: None, False)}
        for name, (adds, removes) in CHANGES.items():
            for rebuilt in (False, True):
                out[f'{name}{" and rebuild" * rebuilt}'] = (
                    lambda a=adds, r=removes, b=rebuilt: self.change(a, r, rebuild=b),
                    lambda a=adds, r=removes: self.change(r, a, rebuild=False), True)
        return out

    def ask(self, read, say):
        self.session.rollback()         # the guess of the form and the cursor row survive
        return say(self.store, read(self.store))

    def close(self):
        self.session.close()
        self.other.dispose()
        if self.engine is not self.shared:
            self.engine.dispose()
        self.shared.dispose()


@pytest.fixture(params=[False, True], ids=['rows', 'sets'])
def w(tmp_path, request):
    world = World(tmp_path, request.param)
    yield world
    world.close()


def _strike_everywhere(w, reads, strike_name):
    """Every read, struck before each of its statements in turn: ``(what was wrong, the
    number of strikes that landed)``."""
    strike, undo, changes = w.strikes()[strike_name]
    before = {name: w.ask(*reads[name]) for name in reads}
    after = dict(before)
    if changes:
        strike()
        after = {name: w.ask(*reads[name]) for name in reads}
        undo()
        assert {name: w.ask(*reads[name]) for name in reads} == before
    wrong, landed = [], 0
    for name, (read, say) in reads.items():
        at = 0
        while True:
            at += 1
            w.session.rollback()
            try:
                with _struck(w.engine, at, strike) as hit:
                    result = read(w.store)
                if not hit:
                    break
                landed += 1
                got = say(w.store, result)
                if got not in (before[name], after[name]):
                    wrong.append((name, at, 'neither state', got, before[name], after[name]))
            except Exception as exc:                    # noqa: BLE001 - one commit: none is due
                wrong.append((name, at, type(exc).__name__, str(exc)[:120]))
                if not hit:
                    break
            undo()
    return wrong, landed


def _plain(read):
    return read, lambda _store, answer: answer


def _brief(wrong):
    return f'{len(wrong)} wrong, first: ' + repr(wrong[:3])


STRIKES = ['rebuild'] + [f'{n}{s}' for n in CHANGES for s in ('', ' and rebuild')]


@pytest.mark.parametrize('strike', STRIKES)
def test_checks_span_a_commit(w, strike):
    """No check answers what neither the state before nor the state after it says."""
    reads = {name: _plain(read) for name, read in _checks()}
    wrong, landed = _strike_everywhere(w, reads, strike)
    assert not wrong, _brief(wrong)
    assert landed >= len(reads) - 8      # the self hit reads nothing


@pytest.mark.parametrize('strike', STRIKES)
def test_lookups_span_a_commit(w, strike):
    """No lookup, reverse lookup or bitmap holds an answer of neither state, or refuses over a
    single commit."""
    reads = _lookups()
    wrong, landed = _strike_everywhere(w, reads, strike)
    assert not wrong, _brief(wrong)
    assert landed > len(reads)          # some of them take several statements


def test_the_answers_are_right(w):
    """The states the strikes compare against are the oracle's."""
    oracle = Oracle(SCHEMA, [OracleTuple(*raw) for raw in A])
    for name, read in _checks():
        if name.startswith('check '):
            _, s, rel, obj = name.split()
            assert w.ask(*_plain(read)) is oracle.check(*t(s, rel, obj)), name


@contextmanager
def _cannot_hold(_session, _store_id):
    yield 'held off by this test'


READS_OF_SEVERAL = pytest.mark.parametrize('read', [
    lambda st: st.lookup_reverse('can_view', 'doc', '1'),
    lambda st: st.lookup('member', 'group', 'g'),
    lambda st: st.lookup('member', 'group', 'g', object_type='doc', relation='can_view'),
    lambda st: st.lookup_bitmap('member', 'group', 'g', object_type='doc', relation='can_view'),
    lambda st: st.lookup_reverse_bitmap('can_view', 'doc', '1', subject_type='group',
                                        subject_predicate='member'),
], ids=['reverse', 'userset', 'userset filtered', 'userset bitmap', 'userset reverse bitmap'])


@READS_OF_SEVERAL
def test_an_index_that_keeps_moving_is_refused(w, monkeypatch, read):
    """A commit during every attempt, and writers that cannot be held off: refused after
    ``LOOKUP_TRIES``, never the last answer."""
    moves = iter(range(10_000))
    monkeypatch.setattr(wildcard_module.WildcardIndex, '_position', lambda _self: next(moves))
    monkeypatch.setattr(wildcard_module, 'one_state', _cannot_hold)
    with pytest.raises(StaleLookupIds, match='attempts.*held off by this test'):
        read(w.store)
    assert next(moves) == 2 * wildcard_module.LOOKUP_TRIES


@READS_OF_SEVERAL
def test_after_three_discards_one_read_that_cannot_be_torn(w, monkeypatch, read):
    """The same index where the writers can be held off: ``TRIES_BEFORE_LOCK`` attempts are
    discarded and the next answer is returned."""
    quiet = repr(read(w.store))
    w.session.rollback()
    moves = iter(range(10_000))
    monkeypatch.setattr(wildcard_module.WildcardIndex, '_position', lambda _self: next(moves))
    assert repr(read(w.store)) == quiet
    assert next(moves) == 2 * wildcard_module.TRIES_BEFORE_LOCK


def test_a_bitmap_is_numbered_by_the_build_its_ids_are_of(w):
    """A rebuild during every attempt: refused, not answered short."""
    with Session(w.other) as s:
        def rebuild(_conn, _cursor, statement, *_):
            if 'case when e.ordinal is null' in statement:
                w._rebuild(s)
        event.listen(w.engine, 'before_cursor_execute', rebuild)
        try:
            with pytest.raises(StaleLookupIds):
                w.store.lookup_bitmap('...', 'user', 'al', object_type='doc', relation='viewer')
        finally:
            event.remove(w.engine, 'before_cursor_execute', rebuild)


def _statements(w, read):
    said = []

    def hear(_conn, _cursor, statement, *_):
        said.append(statement)
    w.session.rollback()
    assert w.store.cursor.applied_log_id > 0    # loaded now, so not counted below
    event.listen(w.engine, 'before_cursor_execute', hear)
    try:
        read(w.store)
    finally:
        event.remove(w.engine, 'before_cursor_execute', hear)
    return len(said)


def test_statement_counts(w):
    """One statement for every check of a stored answer, both forms, and for a person's
    lookups; a bitmap adds the generation and the numbering. The checks ask ``widx``; a
    ``Store`` lookup first asks whether the index is at the log head (TK-390), one more."""
    one = {name: read for name, read in _checks()
           if not name.startswith(('check user:*', 'check group:'))}
    counts = {name: _statements(w, read) for name, read in one.items()}
    assert set(counts.values()) == {1}, counts
    for name, read in _checks():
        assert _statements(w, read) <= (1 if 'check_reachable' in name or 'user:' in name
                                        else 3), name
    reads = _lookups()
    got = {name: _statements(w, reads[name][0]) for name in (
        'lookup user:al', 'filtered lookup user:al', 'lookup_bitmap user:al',
        'lookup_reverse_bitmap can_view doc:1 user')}
    assert got == {'lookup user:al': 2, 'filtered lookup user:al': 2,
                   'lookup_bitmap user:al': 4,      # and the generation, the pairs, the numbers
                   # sets name the ids by a statement of their own
                   'lookup_reverse_bitmap can_view doc:1 user': 5 if w.sets else 4}, got


def test_ordinals_of_another_build_are_refused(w, monkeypatch):
    """The numbering comes back under another generation with no id missing: refused. No
    ``Store`` database reuses ids, so only a patched numbering can say this."""
    real = id_map.numbers_of

    def of_another_build(*args):
        generation, *rest = real(*args)
        return (generation + 1, *rest)
    monkeypatch.setattr(id_map, 'numbers_of', of_another_build)
    with pytest.raises(StaleLookupIds):
        w.store.lookup_bitmap('...', 'user', 'al', object_type='doc', relation='viewer')


# --------------------------------------------------------------------------- #
# A check that evaluates its plan: a userset the self-relation can move
# --------------------------------------------------------------------------- #

MOVED = '''
type user
type folder
  relations
    define base: [user]
    define viewer: base
type page
  relations
    define parent: [folder]
    define a: [folder#viewer, user:*] and viewer from parent
'''
#: No state allows ``folder:f#base a page:p``: the grant and the parent are never there together.
GRANT, PARENT = t('folder:f#viewer', 'a', 'page:p'), t('folder:f', 'parent', 'page:p')


def test_a_check_of_several_statements_spans_a_commit(tmp_path):
    """The grant is exchanged for the parent before every statement in turn.

    RED with ``_derived_read_eval`` called without ``_at_one_moment`` in
    ``wildcard.py::WildcardIndex._check_derived`` (2026-12-28, SQLite): ``allowed at no
    moment, struck before statement [2]``. No other test of this file noticed."""
    before, after = GRANT, PARENT
    shared = shared_engine(tmp_path, 'tk380moved.db')
    with Session(shared) as s:
        Store(s, 'src', schema=MOVED).add_tuple(*before)
    reads = (create_engine(shared.url) if shared.dialect.name == 'sqlite' else shared)
    other = another_engine(shared)
    question = t('folder:f#base', 'a', 'page:p')

    def exchange(gone, come):
        with Session(other) as s:
            store = Store(s, 'src')
            store.remove_tuple(*gone)
            store.add_tuple(*come)
    try:
        with Session(reads) as session:
            store = Store(session, 'src')
            assert not store.check(*question)
            struck, allowed, at = True, [], 0
            while struck:
                at, struck, seen = at + 1, False, 0
                session.rollback()
                assert store.cursor.applied_log_id > 0

                def strike(*_, at=at):
                    nonlocal seen, struck
                    seen += 1
                    if seen == at and not struck:
                        struck = True
                        exchange(before, after)
                event.listen(reads, 'before_cursor_execute', strike)
                try:
                    if store.widx.check(*question):
                        allowed.append(at)
                finally:
                    event.remove(reads, 'before_cursor_execute', strike)
                session.rollback()
                if struck:
                    exchange(after, before)
            assert not allowed, f'allowed at no moment, struck before statement {allowed}'
            assert at > 3, 'nothing was struck between two statements'
    finally:
        other.dispose()
        if reads is not shared:
            reads.dispose()
        shared.dispose()


def test_a_write_with_no_outbox_row_moves_a_stores_position(w):
    """A second way to a pair that already has one changes who reaches what nowhere, and writes
    no outbox row; the cursor moves. ``Store`` compares it, so that no argument about which
    writes leave a row is needed."""
    def outbox_and_position():
        w.session.rollback()
        return (w.session.connection().exec_driver_sql(
            'select max(id) from zanzibar_delta_outbox_v2').scalar(), w.store.widx._position())
    before = outbox_and_position()
    w.change([t('user:cy', 'viewer', 'doc:3')], [], rebuild=False)     # cy has it through g
    after = outbox_and_position()
    assert after[0] == before[0], 'the write left an outbox row: find another for this test'
    assert after[1] != before[1]


def test_the_subjects_nodes_are_found_by_name(w):
    """A lookup reads the subject's node and the shape's ``*`` node, not every node of the type
    (SQLite's plan)."""
    if w.shared.dialect.name != 'sqlite':
        return                                          # the planner there needs no help
    said = []

    def hear(_conn, _cursor, statement, parameters, *_):
        said.append((statement, parameters))
    w.session.rollback()
    event.listen(w.engine, 'before_cursor_execute', hear)
    try:
        for kind in ({}, {'object_type': 'doc', 'relation': 'viewer'}):
            w.store.lookup('...', 'user', 'al', **kind)
        w.store.lookup_bitmap('...', 'user', 'al', object_type='doc', relation='viewer')
    finally:
        event.remove(w.engine, 'before_cursor_execute', hear)
    lines = [row[-1] for statement, parameters in said if 'zanzibar_node_v2' in statement
             for row in w.session.connection().exec_driver_sql(
                 'explain query plan ' + statement, parameters)]
    walks = [line for line in lines if 'zanzibar_node_v2' in line and 'type=?' in line
             and 'name=?' not in line]
    assert lines and not walks, walks
