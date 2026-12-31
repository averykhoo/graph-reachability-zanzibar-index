"""Guards of ``core.py::ReachabilityIndex._change_edges_from_unreached`` that no write through a
schema reaches today, pinned by calling the batch directly.

A person's pairs below a derived relation all count one path, so what the batch does with more
paths, or with a repeated edge, shows on a plain relation only. As in ``test_tk349_edge_batches.py`` the twin writes one edge at a time.

SABOTAGES, run 2026-12-25 on SQLite and PostgreSQL against this module (then on the row form too);
literal output, the same on both:

  one path a target, whatever the count     2 failed  assert ('ok', (Count...  == ('ok', (Count...
  the limit not asked of the edge itself    1 failed  assert ('ok', ... == ('PathCountEx...
  the limit asked of removals too           1 failed  assert ('PathCountEx... == ('ok', ...
  only the first piece asked who is reached 1 failed  assert not True
  only the first dead subject asked for     1 failed  {('folder', '...'): 'missing'} == {...: None}
"""

from contextlib import closing
from types import SimpleNamespace

import pytest

from tests.changes import SEEN
from tests.cascade_world import World, bare, engine_for
from tests.test_tk349_edge_batches import KEPT, _corrupt, _people, _run, _sent
from tests.test_tk349_named_scopes import GRANT, SCHEMA, adds, sees_f
from zanzibar.graphindex import core
from zanzibar.schema import PathCountExceeded

pytestmark = pytest.mark.usefixtures('changes')

PLAIN = """model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define hidden: [user]
    define viewer: [user] but not hidden
"""


def _in(inner, outer):
    return ('member', 'group', inner, 'member', 'group', outer)


# two ways from top to end, so whoever joins top reaches end on two paths
DIAMOND = [_in('top', 'left'), _in('top', 'right'), _in('left', 'end'), _in('right', 'end')]
HERE = [bare(x, 'viewer', 'doc:z') for x in 'abc']                    # the people have nodes


def _write(w, together, names, group, add):
    """One edge from each person to ``group``, the refusal or 'ok'; committed or rolled back."""
    people = _people(w, names)
    try:
        if together:
            assert w.widx._write_people(people, 'member', 'group', group, add)
        else:
            for n in people:
                (w.widx.add_tuple if add else w.widx.remove_tuple)(
                    '...', 'user', n.name, 'member', 'group', group)
        w.proc.run_cascade()
        w.session.commit()
        return 'ok'
    except ValueError as e:
        w.session.rollback()
        return f'{type(e).__name__}: {e}'.replace(repr(w.store_id), 'STORE')


def _pair(tmp_path, *before):
    engine = engine_for(tmp_path)
    worlds = [World(engine, PLAIN, store_id=i, paranoia='full') for i in ('new', 'old')]
    for w in worlds:
        assert _run(w, *adds(*DIAMOND, *HERE, *before)) == 'ok'
    return worlds


def _both(worlds, *write):
    """The same write in both worlds: equal refusals, rows and reported changes."""
    got = []
    for w, together in zip(worlds, (True, False), strict=True):
        last = SEEN.mark()
        verdict = _write(w, together, *write)
        # a refused write is rolled back: what it had already told the cascade is nothing
        got.append((verdict, w.rows(), _sent(w, last) if verdict == 'ok' else []))
    assert got[0] == got[1]
    return got[0][0]


def _paths(w, name, group):
    return {(e[0][2], e[1][2]): e[2:4] for e in w.rows()[1]}[name, group]


def test_every_path_below_the_object_counts(tmp_path):
    new, old = worlds = _pair(tmp_path)
    with closing(new), closing(old):
        assert _both(worlds, 'abc', 'top', True) == 'ok'
        assert _paths(new, 'a', 'end') == (0, 2)
        assert _both(worlds, 'ab', 'left', True) == 'ok'       # rows that stand and grow
        assert _paths(new, 'a', 'end') == (0, 3) and _paths(new, 'c', 'end') == (0, 2)
        assert _both(worlds, 'abc', 'top', False) == 'ok'      # and shrink
        assert _paths(new, 'a', 'end') == (0, 1)


def test_the_path_limit_covers_the_edge_itself(tmp_path, monkeypatch):
    """``end`` reaches nothing, so the only row that can pass the limit is the edge's own: b
    reaches ``end`` on two paths already."""
    new, old = worlds = _pair(tmp_path, bare('b', 'member', 'group:top'))
    with closing(new), closing(old):
        rows = new.rows()
        monkeypatch.setattr(core, 'MAX_PATH_COUNT', 2)
        assert _both(worlds, 'ab', 'end', True).startswith(
            'PathCountExceeded: path count bound exceeded: this edge would give closure row '
            'user:b -> group:end#member 3 distinct')
        assert new.rows() == rows


def test_a_removal_is_never_refused_by_the_path_limit(tmp_path, monkeypatch):
    """Rows over the limit, from before it was lowered, must still be able to shrink."""
    new, old = worlds = _pair(tmp_path)
    with closing(new), closing(old):
        for group in ('top', 'left', 'end'):
            assert _both(worlds, 'abc', group, True) == 'ok'
        assert _paths(new, 'a', 'end') == (1, 4)
        monkeypatch.setattr(core, 'MAX_PATH_COUNT', 1)
        assert _both(worlds, 'abc', 'end', False) == 'ok'
        assert _both(worlds, 'abc', 'left', False) == 'ok'
        assert _paths(new, 'a', 'end') == (0, 2)
        with pytest.raises(PathCountExceeded):                 # the limit is really on
            new.widx._write_people(_people(new, 'abc'), 'member', 'group', 'left', True)


def test_a_reached_person_in_a_later_piece_is_seen(tmp_path, monkeypatch):
    """Two ids a statement; b, the third, is the one something reaches."""
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, *KEPT))
        people = _people(w, 'acb')
        _corrupt(w)
        monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 2)
        assert not w.widx._write_people(people, 'viewer.0', 'folder', 'f', True)
        w.session.rollback()


def test_the_records_of_every_dead_subject_are_asked_for(tmp_path):
    """Two subjects of one round are gone: the objects that recorded either are scheduled."""
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, *sees_f('a')))
        w.proc._keys_referencing = lambda *ids: [('folder', 'viewer', f'of-{i}') for i in ids]
        dead = [SimpleNamespace(
            subject_node_id=10**6 + i, subject_predicate='...', subject_type='user',
            subject_name=f'gone{i}', object_type='org', object_name='o', object_predicate='none')
            for i in range(2)]
        with w.widx.idx._write_call():
            keys = w.proc._map_deltas_to_keys(dead)
        assert {k: keys.get(k, 'missing') for i in range(2)
                for k in [('folder', 'viewer', f'of-{10**6 + i}')]} == {
            ('folder', 'viewer', f'of-{10**6 + i}'): None for i in range(2)}
