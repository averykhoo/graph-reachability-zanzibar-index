"""One lookup reads each row once: ``WildcardIndex._read_once``.

``lookup_reverse`` of an ``and`` / ``but not`` relation, and ``lookup`` of a userset, decide
some usersets or objects by a ``check`` each (since TK-356 only those the stored answer can be
wrong about). Those checks run on a private copy of the index that keeps what it read, for one
lookup. Pinned here: the statement counts, that nothing is
kept or shared, and that a write is seen, also one that lands in the middle of a lookup.

With ``ZANZIBAR_TEST_DSN`` set every world lives on that server.

SABOTAGES, run once each, 2026-12-25, on SQLite and on PostgreSQL; the literal output is in
``docs/tk349-lookup-parents-2026-12-25.md`` section 5.
"""
import gc
from contextlib import closing, contextmanager

import pytest
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine, select

from tests.cascade_world import World, bare, engine_for
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex, core, wildcard
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.wildcard import LookupResult
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.store import Store, rebuild_index

SCHEMA = '''
type user
type group
  relations
    define member: [user]
type page
  relations
    define parent: [page]
    define reader: [user, group#member]
    define blocked: [user, group#member]
    define view: (reader or view from parent) but not blocked
'''
DEPTH = 4                                   # p0 <- p1 <- p2 <- p3, the last one is asked about
LAST = f'page:p{DEPTH - 1}'


def grant(group, rel, page):
    return ('member', 'group', group, rel, 'page', page)


def tree(groups):
    """A chain of pages, ``groups`` groups that read the top one, one of them blocked."""
    ops = [('add', bare(f'p{i - 1}', 'parent', f'page:p{i}', 'page')) for i in range(1, DEPTH)]
    ops += [('add', grant(f'g{i}', 'reader', 'p0')) for i in range(groups)]
    ops += [('add', bare(f'u{i}', 'member', f'group:g{i}')) for i in range(groups)]
    return ops + [('add', grant('g0', 'blocked', f'p{DEPTH - 1}'))]


def world(engine, *ops, schema=SCHEMA, store_id='g', rows=False):
    w = World(engine, schema, store_id, rows=rows)
    if ops:
        w.run(*ops)
    return w


def listed(w, res):
    """``(members, excluded)`` of a lookup result, as ``type:name#predicate``."""
    nodes = w.widx.idx._load_nodes(res.node_ids | res.excluded_node_ids)

    def names(ids, keys):
        got = {(nodes[i].type, nodes[i].name, nodes[i].predicate) for i in ids} | keys
        return {f'{t}:{n}#{p}' for t, n, p in got}
    return (names(res.node_ids, res.implicit_keys),
            names(res.excluded_node_ids, res.implicit_excluded_keys))


def who(w, name=f'p{DEPTH - 1}', rel='view', kind='page'):
    return listed(w, w.widx.lookup_reverse(rel, kind, name))[0]


def what(w, group):
    return listed(w, w.widx.lookup('member', 'group', group))[0]


def expected_who(w, page=f'p{DEPTH - 1}'):
    """The groups and pages the oracle says have ``view``, and ``page`` itself."""
    oracle = Oracle(w.schema, [OracleTuple(*t) for t in w.stored])
    names = {(t, n) for raw in w.stored for t, n in ((raw[1], raw[2]), (raw[4], raw[5]))}
    rels = {'group': ('member',), 'page': ('parent', 'reader', 'blocked', 'view'), 'user': ('...',)}
    return {f'{t}:{n}#{p}' for t, n in names for p in rels[t]
            if oracle.check(p, t, n, 'view', 'page', page)}


@contextmanager
def statements(engine, on_each=None):
    seen = []

    def before(_conn, _cur, sql, *_rest):
        seen.append(sql)
        if on_each is not None:
            on_each(len(seen))
    event.listen(engine, 'before_cursor_execute', before)
    try:
        yield seen
    finally:
        event.remove(engine, 'before_cursor_execute', before)


def held(widx):
    """What the shared objects keep: must be nothing outside a write."""
    return (widx.idx._node_cache, widx._reach,
            widx._read_processor()._stored_cache, set(widx._derived_read_active))


NOTHING = (None, None, None, set())


# --------------------------------------------------------------------------- #
# The counts
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('groups', [2, 30])
@pytest.mark.parametrize('rows, counts', [(False, (21, 5)), (True, (19, 5))],
                         ids=['sets', 'rows'])
def test_the_count_does_not_grow_with_the_candidates(tmp_path, groups, rows, counts):
    """2 or 30 groups in the answer: the same statements. Before ``_read_once``: 196 and 728
    for the first question, 48 for the second; before TK-356 (stored answers): 24 and 24. A store
    of sets takes two more for the first question than a store of rows (measured 2026-12-29)."""
    engine = engine_for(tmp_path)
    with closing(world(engine, *tree(groups), rows=rows)) as w:
        with statements(engine) as reverse:
            res = w.widx.lookup_reverse('view', 'page', f'p{DEPTH - 1}')
        with statements(engine) as forward:
            w.widx.lookup('member', 'group', 'g1')
        assert (len(reverse), len(forward)) == counts
        assert listed(w, res)[0] == expected_who(w)
        assert what(w, 'g1') == {f'page:p{i}#view' for i in range(DEPTH)} | {
            'page:p0#reader', 'group:g1#member'}


# --------------------------------------------------------------------------- #
# No candidate and no row is lost
# --------------------------------------------------------------------------- #

# ``ban from parent`` has a plain target on ``folder`` and an ``and`` target on ``area``
TWO_PARENT_TYPES = '''
type user
type group
  relations
    define member: [user]
type folder
  relations
    define late: [user, group#member]
    define ban: [user, group#member] or late
type area
  relations
    define ok: [user, group#member]
    define ban: [user, group#member] and ok
type doc
  relations
    define parent: [folder, area]
    define reader: [user, group#member]
    define view: reader but not ban from parent
    define seen: ban from parent
'''


def groups_of(w, rel):
    """The groups the lookup lists for ``rel`` on ``doc:d``, and the ones the oracle allows."""
    oracle = Oracle(TWO_PARENT_TYPES, [OracleTuple(*t) for t in w.stored])
    got = {k.removeprefix('group:').removesuffix('#member')
           for k in who(w, 'd', rel, 'doc') if k.startswith('group:')}
    return got, {g for g in {raw[2] for raw in w.stored if raw[1] == 'group'}
                 if oracle.check('member', 'group', g, rel, 'doc', 'd')}


def test_every_chunk_of_the_operands_is_read(tmp_path, monkeypatch):
    """Nine folder parents, id lists cut to four (900 in the shipped code): a group banned on
    the first, a middle and the last folder is found on each. Since TK-356 the answer is read
    from the stored residue, so this is an end-to-end pin and no longer one of one statement."""
    with closing(world(engine_for(tmp_path), *[
            ('add', bare(f'f{i}', 'parent', 'doc:d', 'folder')) for i in range(9)],
            schema=TWO_PARENT_TYPES)) as w:
        w.run(*[('add', ('member', 'group', g, 'reader', 'doc', 'd'))
                for g in ('first', 'middle', 'last', 'free')],
              *[('add', ('member', 'group', g, 'ban', 'folder', f))
                for g, f in (('first', 'f0'), ('middle', 'f5'), ('last', 'f8'))])
        monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 4)
        banned = {'first', 'middle', 'last'}
        assert [groups_of(w, rel) for rel in ('seen', 'view')] == [
            (banned, banned), ({'free'}, {'free'})]


def test_a_plain_target_beside_a_boolean_one_gives_its_candidates(tmp_path):
    """``doc:d`` has a parent of each type. ``folder:f#late`` is banned, because ``ban`` includes
    ``late``, and no stored tuple names it: since TK-356 it comes from the stored residue of
    ``doc:d``.

    SABOTAGE, 2026-12-27, ``wildcard.py::_derived_reverse`` drops the residue's ``upos``; SQLite:
    ``Extra items in the right set:`` ``'area:a#ban'``, ``'folder:f#ban'`` and more."""
    with closing(world(engine_for(tmp_path),
                       ('add', bare('f', 'parent', 'doc:d', 'folder')),
                       ('add', bare('a', 'parent', 'doc:d', 'area')),
                       schema=TWO_PARENT_TYPES)) as w:
        oracle = Oracle(TWO_PARENT_TYPES, [OracleTuple(*t) for t in w.stored])
        members = {f'{t}:{n}#{p}' for t, n, rels in (
            ('folder', 'f', ('late', 'ban')), ('area', 'a', ('ok', 'ban')),
            ('doc', 'd', ('reader', 'view', 'seen')))
            for p in rels if oracle.check(p, t, n, 'seen', 'doc', 'd')}
        assert 'folder:f#late' in members
        assert who(w, 'd', 'seen', 'doc') == members


# --------------------------------------------------------------------------- #
# A write is seen
# --------------------------------------------------------------------------- #

def another(w):
    """The same store through a session and an index of its own, as another process has it."""
    other = World.__new__(World)
    other.__dict__.update(w.__dict__)
    other.session = Session(w.engine)
    other.widx = WildcardIndex(ReachabilityIndex(other.session, store_id=w.store_id),
                               w.rs.schema_info)
    other.proc = DeltaProcessor(other.widx, w.rs.compiled)
    return other


def file_engine(tmp_path):
    """The server, or a SQLite file whose every SELECT sees its own moment, as at
    READ COMMITTED (``tests/dbengine.py``'s file engine holds one snapshot instead)."""
    def make(path):
        engine = create_engine(f'sqlite:///{path}')
        SQLModel.metadata.create_all(engine)
        return engine
    return shared_engine(tmp_path, 'once.db', sqlite_factory=make)


CUT = ('remove', bare('p0', 'parent', 'page:p1', 'page'))


@pytest.mark.parametrize('by_another', [False, True])
def test_a_write_between_two_lookups_is_seen(tmp_path, by_another):
    """The parent every group's access goes through is removed, then put back."""
    with closing(world(file_engine(tmp_path), *tree(3))) as w:
        writer = another(w) if by_another else w
        full = {'group:g1#member', 'group:g2#member'}
        assert full <= who(w) and f'{LAST}#view' in what(w, 'g1')
        w.session.rollback()
        writer.run(CUT)
        w.stored = writer.stored
        assert who(w) == expected_who(w) and not full & who(w)
        assert what(w, 'g1') == {'group:g1#member', 'page:p0#reader', 'page:p0#view'}
        w.session.rollback()
        writer.run(('add', CUT[1]))
        w.stored = writer.stored
        assert who(w) == expected_who(w) and full <= who(w)
        assert f'{LAST}#view' in what(w, 'g1')
        w.session.rollback()
        writer.session.close()


LATE = grant('late', 'reader', 'p0')


@pytest.mark.parametrize('ask, never, first, then', [
    (lambda w: w.widx.lookup_reverse('view', 'page', f'p{DEPTH - 1}'), 'group:late#member',
     CUT, ('add', LATE)),
    (lambda w: w.widx.lookup('member', 'group', 'late'), f'{LAST}#view',
     ('remove', LATE), ('add', CUT[1]))], ids=['who', 'what'])
def test_a_write_in_the_middle_never_mixes_two_moments(tmp_path, ask, never, first, then):
    """Two commits land before statement ``at`` of the lookup, for every ``at``. ``who``: the
    chain is cut above the page, THEN the group ``late`` is let in at the top. ``what``: it is
    let in there, but the chain is cut; it is put out, THEN the chain is joined. It never had
    access to the page. The parents of one moment with the grants of the other say it has."""
    engine = file_engine(tmp_path)
    at, reached, stale, mixed = 0, True, [], []
    while reached:
        at += 1
        ops = [op for op in tree(2) if op != then]
        ops += [('add', bare('u9', 'member', 'group:late'))]
        ops += [('add', LATE)] if first[1] == LATE else []
        with closing(world(engine, *ops, store_id=f's{at}')) as w, closing(another(w)) as writer:
            names = {}

            def named(res, w=w, names=names):
                names.update(w.session.execute(select(
                    Node.id, Node.type + ':' + Node.name + '#' + Node.predicate).where(
                    Node.store_id == w.store_id)).all())
                w.session.rollback()
                return {names[i] for i in res.node_ids} | {
                    f'{t}:{n}#{p}' for t, n, p in res.implicit_keys}
            before = named(ask(w))
            reached = False

            def strike(n, at=at, writer=writer):
                nonlocal reached
                if n == at and not reached:
                    reached = True              # the writer's own statements are counted too
                    writer.run(first)
                    writer.run(then)
            with statements(engine, strike):
                res = ask(w)
            got, after = named(res), named(ask(w))
            assert (before != after) == reached and never not in before | after
            if never in got:
                stale.append(at)
            if got not in (before, after):
                mixed.append(at)
    assert (stale, mixed) == ([], []), 'struck at: (stale ALLOW, answer of no moment)'
    assert at > 4, 'the strikes did not reach into the lookup'


@contextmanager
def cannot_hold(_session, _store_id):
    yield 'held off by this test'


def test_an_index_that_never_stands_still_is_refused(tmp_path, monkeypatch):
    """A commit during every attempt, and writers that cannot be held off: each keeps rows on
    its own copy, and after ``LOOKUP_TRIES`` the lookup refuses; none is returned unverified
    (TK-380, TK-387)."""
    with closing(world(engine_for(tmp_path), *tree(3))) as w:
        moves, readers = iter(range(999)), []

        def spied(real):
            def spy(self, *args):
                readers.append((self is w.widx, self._reach is None))
                return real(self, *args)
            return spy
        for name in ('_derived_reverse', '_lookup'):
            monkeypatch.setattr(WildcardIndex, name, spied(getattr(WildcardIndex, name)))
        monkeypatch.setattr(WildcardIndex, '_position', lambda _self: next(moves))
        monkeypatch.setattr(wildcard, 'one_state', cannot_hold)
        for ask in (lambda: who(w), lambda: what(w, 'g1')):
            del readers[:]
            with pytest.raises(StaleLookupIds, match='attempts'):
                ask()
            assert readers == [(False, False)] * wildcard.LOOKUP_TRIES


def test_a_rebuild_to_an_empty_index_moves_the_position(tmp_path):
    """Every tuple is gone from the log and the index is rebuilt from nothing. Both halves of the
    position show it: the rebuild's outbox row and the new generation."""
    with closing(Session(engine_for(tmp_path))) as session:
        store = Store(session, 's', schema=SCHEMA, sync=False)
        raw = bare('u1', 'reader', 'page:p0')
        store.add_tuple(*raw)
        store.catch_up()
        session.commit()
        newest, generation, _applied = store.widx._position()
        store.remove_tuple(*raw)
        session.commit()
        rebuild_index(session, 's')
        session.commit()
        after = store.widx._position()
        assert after[0] > newest > 0 and after[1] != generation


# --------------------------------------------------------------------------- #
# Nothing is kept, nothing is shared
# --------------------------------------------------------------------------- #

class _Stop(BaseException):
    """Like ``KeyboardInterrupt``: no ``except Exception`` catches it."""


@pytest.mark.parametrize('ask', [who, lambda w: what(w, 'g1')], ids=['who', 'what'])
def test_a_lookup_that_is_cut_off_keeps_nothing(tmp_path, ask):
    """Cut off at every statement. Then the parent is removed and the next lookup is right."""
    engine = file_engine(tmp_path)
    with closing(world(engine, *tree(2))) as w:
        with statements(engine) as seen:
            full = ask(w)
        total = len(seen)
        gc.collect()
        gc.disable()
        try:
            for at in range(1, total + 1):
                def stop(n, at=at):
                    if n == at:
                        raise _Stop
                with statements(engine, stop), pytest.raises(_Stop):
                    ask(w)
                w.session.rollback()
                assert held(w.widx) == NOTHING, at
                # the copies may wait for the garbage collector, but they are empty
                left = [k for k in gc.get_objects() if type(k) is wildcard._Kept and k]
                assert left == [], at
        finally:
            gc.enable()
        w.run(CUT)
        assert ask(w) != full
        assert who(w) == expected_who(w)


def test_a_lookup_shares_nothing_while_it_runs(tmp_path):
    """At every statement of a lookup the index itself holds nothing: whoever else uses it (a
    write, a check of another thread) reads the database."""
    engine = engine_for(tmp_path)
    with closing(world(engine, *tree(2))) as w, closing(
            world(engine, *tree(2)[:-1], store_id='other')) as other:
        found = []

        def look(_n):
            found.append((held(w.widx), held(other.widx)))
        with statements(engine, look):
            who(w)
            what(w, 'g1')
        assert len(found) > 25 and all(f == (NOTHING, NOTHING) for f in found)
        assert 'group:g0#member' in who(other) and 'group:g0#member' not in who(w)


def test_what_is_kept_is_bounded(tmp_path, monkeypatch):
    """With room for two rows of a kind the answers are the same."""
    engine = engine_for(tmp_path)
    with closing(world(engine, *tree(5))) as w:
        reverse, forward = who(w), what(w, 'g1')
        monkeypatch.setattr(wildcard, 'ROWS_KEPT', 2)
        sizes = []
        real = wildcard._Kept.__setitem__

        def spy(self, key, value):
            real(self, key, value)
            sizes.append(len(self))
        monkeypatch.setattr(wildcard._Kept, '__setitem__', spy)
        assert (who(w), what(w, 'g1')) == (reverse, forward)
        assert max(sizes) == 2


def test_a_bare_name_is_read_from_the_database_beside_a_kept_closure(tmp_path):
    """What a lookup keeps is who the SUBJECT's nodes reach. A check of anyone else on the same
    object must ask the database, also while something is kept."""
    engine = engine_for(tmp_path)
    with closing(world(engine, *tree(2), ('add', bare('u5', 'reader', 'page:p0')))) as w:
        plan = w.rs.compiled.plans['page', 'view']
        leaf = next(spec.predicate for spec in plan.leaves if spec.kind == 'closure')
        asked = []

        def ask(widx):
            res = LookupResult()
            widx._collect_reachable(widx._get_concrete('member', 'group', 'g1'), res)
            asked.append(len(widx._reach))
            asked.append(widx._check_internal('...', 'user', 'u5', leaf, 'page', 'p0'))
            return res
        w.widx._read_once(ask)
        assert asked == [1, True]


def test_a_bare_name_is_never_answered_from_the_usersets(tmp_path):
    """What is kept of "who reaches this node" leaves bare names out, so a check of one must
    ask the database: answered from there it would be refused, and under ``but not`` allowed."""
    engine = engine_for(tmp_path)
    with closing(world(engine, *tree(2), ('add', bare('u5', 'reader', 'page:p0')))) as w:
        plan = w.rs.compiled.plans['page', 'view']
        leaf = next(spec.predicate for spec in plan.leaves if spec.kind == 'closure')
        asked = []

        def ask(widx):
            res = LookupResult()
            widx._userset_candidates('view', 'page', 'p0')
            node = widx.idx.cached_concrete_node(leaf, 'page', 'p0')
            asked.append(('to', node.id) in widx._reach)
            asked.append(widx._check_internal('...', 'user', 'u5', leaf, 'page', 'p0'))
            return res
        w.widx._read_once(ask)
        assert asked == [True, True]
