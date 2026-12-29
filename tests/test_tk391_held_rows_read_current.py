"""TK-391: a row the session already holds is read again, with what is stored now.

A session keeps an ORM row for as long as something refers to it; a plain SELECT then leaves
its values as first loaded. Here the test holds the rows (in a writer the library's own
finished write calls do, until the garbage collector runs), a second session commits, and the
first one must see the new values. ``docs/tk391-held-rows-2026-12-28.md``.

Sabotage (each index-row ``populate_existing`` removed alone, on PostgreSQL; each time ``1
failed, 3 passed`` of the four index-row tests):

* ``invariants._load``: ``I13: reference_count 3 != direct-edge degree 6`` in
  ``test_a_commit_check_counts_current_node_rows``;
* ``invariants._check_derived_invariants``: ``I6: residue_ref index disagrees with neg|upos``
  in ``test_a_commit_check_reads_current_residue_rows``;
* ``wildcard._entity_nodes``: ``assert False`` in ``test_a_lookup_counts_current_node_rows``;
* ``wildcard._residue_state``: ``assert set() == {('user', 'u', '...')}`` in
  ``test_a_reverse_lookup_reads_the_current_residue``.

The last two ask a lookup and not a ``check``, which reads no held row since TK-380
(re-aimed and run again 2026-12-28, SQLite).

The two ``RelationTuple`` sites read columns since TK-400, which are read as stored. Each put
back to a read of objects without ``populate_existing``, alone on SQLite, each time ``1 failed,
5 passed``, in ``test_a_removed_tuple_does_not_come_back_from_a_held_row``:

* ``SetEngine.rebuild``: ``assert not True`` in ``[False]``;
* ``build._materialise``: ``assert not True`` in ``[True]``.
"""
from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from tests.dbengine import rdbms_dsn, rdbms_required, shared_engine
from zanzibar.graphindex.models import Node, Residue
from zanzibar.schema import UnprovenExtensionWarning
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import Store, rebuild_index

SCHEMA = '''
model
  schema 1.1
type user
type doc
  relations
    define viewer: [user, user:*]
    define banned: [user]
    define can: viewer but not banned
'''


def _engine(tmp_path):
    """The server when one is given. Else SQLite as ``create_engine`` opens it: its reads start
    no transaction, so a second session can commit between a read and a write. (The shared
    SQLite test engine begins one at the first read, and then nothing stale can be seen.)"""
    if rdbms_dsn() is not None or rdbms_required():
        return shared_engine(tmp_path, 'tk391.db')
    engine = create_engine(f'sqlite:///{tmp_path / "tk391.db"}')
    SQLModel.metadata.create_all(engine)
    return engine


def _held(session: Session, model) -> list:
    """Every row of ``model``, kept by the caller, so the session keeps the same objects."""
    return list(session.exec(select(model)).all())


def _two_stores(tmp_path, schema: str = SCHEMA, **kwargs):
    engine = _engine(tmp_path)
    first, second = Session(engine), Session(engine)
    a = Store(first, 'p', schema=schema, paranoia='full', **kwargs)
    b = Store(second, 'p', paranoia='full')
    return first, second, a, b


def test_a_commit_check_counts_current_node_rows(tmp_path):
    """Without the fix: ``InvariantViolation: I13: reference_count 1 != direct-edge degree 2``."""
    first, second, a, b = _two_stores(tmp_path)
    with first, second:
        a.add_tuple('user:u', 'viewer', 'doc:1')
        held = _held(first, Node)
        b.add_tuple('user:u', 'viewer', 'doc:2')          # moves the count of user:u
        a.add_tuple('user:v', 'viewer', 'doc:3')          # does not touch user:u
        assert held
        assert a.check('user:u', 'can', 'doc:2')


def test_a_commit_check_reads_current_residue_rows(tmp_path):
    """Without the fix: ``InvariantViolation: I6: residue reference index out of sync``."""
    first, second, a, b = _two_stores(tmp_path)
    with first, second:
        a.add_tuple('user:*', 'viewer', 'doc:1')
        a.add_tuple('user:u', 'banned', 'doc:1')
        held = _held(first, Residue)
        b.add_tuple('user:v', 'banned', 'doc:1')          # a second name in the residue
        a.add_tuple('user:w', 'viewer', 'doc:2')
        assert held


def test_a_reverse_lookup_reads_the_current_residue(tmp_path):
    """Without the fix the last ``lookup_reverse`` does not exclude the banned user. (A
    ``check`` outside a write reads no rows the session holds: TK-380.)"""
    first, second, a, b = _two_stores(tmp_path)
    with first, second:
        a.add_tuple('user:*', 'viewer', 'doc:1')
        held = _held(first, Residue)
        def excluded():
            return a.excluded_keys(a.lookup_reverse('can', 'doc', '1'))
        assert held and not excluded()
        b.add_tuple('user:u', 'banned', 'doc:1')
        assert excluded() == {('user', 'u', '...')}


# ``folder#viewer`` is bridged in (the ``[folder:*]`` tupleset of ``doc``) and out (object
# wildcard), so every folder with any node also has a ``viewer`` node, which by itself does not
# make the folder exist. ``folder:*#seer`` asks whether the folder exists.
CROSSING = '''
model
  schema 1.1
type user
type folder
  relations
    define member: [user]
    define memo: [user]
    define seer: [user] or member
    define viewer: [user]
type doc
  relations
    define parent: [folder, folder:*]
    define viewer: [user] or viewer from parent
    define reader: [folder:*#seer]
'''


def test_a_lookup_counts_current_node_rows(tmp_path):
    """Without the fix the last ``lookup`` of ``a`` leaves ``doc:1`` out: the held ``viewer``
    node of ``folder:f`` still counts only its two bridges, so no node seems to make
    ``folder:f`` exist."""
    def reads(store):
        found = store.lookup('member', 'folder', 'f', object_type='doc', relation='reader')
        return ('doc', '1', 'reader') in store.result_keys(found)
    with pytest.warns(UnprovenExtensionWarning):
        first, second, a, b = _two_stores(
            tmp_path, CROSSING, object_wildcard_shapes=frozenset({('folder', 'viewer')}))
    with first, second:
        a.add_tuple('folder:*#seer', 'reader', 'doc:1')
        a.add_tuple('user:u', 'memo', 'folder:f')
        held = _held(first, Node)
        assert held and reads(a)
        b.add_tuple('user:v', 'viewer', 'folder:f')       # the held node gets a third edge
        b.remove_tuple('user:u', 'memo', 'folder:f')      # the other node of folder:f goes
        assert reads(b)
        assert reads(a)


@pytest.mark.parametrize('rebuild', [False, True])
def test_a_removed_tuple_does_not_come_back_from_a_held_row(tmp_path, rebuild):
    """SQLite can give the id of a removed tuple to the next one, so a held ``RelationTuple`` can
    stand for another tuple (PostgreSQL does not, so there this cannot fail). Without the fix the removed grant is back: in the set engine a
    ``Store`` opens on that session, or stored in the index ``rebuild_index(bulk=False)`` makes."""
    first, second, a, b = _two_stores(tmp_path)
    with first, second:
        a.add_tuple('user:old', 'viewer', 'doc:1')
        held = _held(first, RelationTuple)
        b.remove_tuple('user:old', 'viewer', 'doc:1')
        b.add_tuple('user:new', 'viewer', 'doc:1')
        if rebuild:
            rebuild_index(first, 'p', bulk=False)
            answers = b.widx
        else:
            answers = Store(first, 'p').source
        assert held
        assert not answers.check('...', 'user', 'old', 'viewer', 'doc', '1')
        assert answers.check('...', 'user', 'new', 'viewer', 'doc', '1')
