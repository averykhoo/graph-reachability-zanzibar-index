"""TK-391: an index row the session already holds is read again, with what is stored now.

A session keeps an ORM row for as long as something refers to it; a plain SELECT then leaves
its values as first loaded. Here the test holds the rows (in a writer the library's own
finished write calls do, until the garbage collector runs), a second session commits, and the
first one must see the new values. ``docs/tk391-held-rows-2026-12-28.md``.

Sabotage (each ``populate_existing`` removed alone, on PostgreSQL; each time ``1 failed, 3
passed``):

* ``invariants._load``: ``I13: reference_count 3 != direct-edge degree 6`` in
  ``test_a_commit_check_counts_current_node_rows``;
* ``invariants._check_derived_invariants``: ``I6: residue_ref index disagrees with neg|upos``
  in ``test_a_commit_check_reads_current_residue_rows``;
* ``wildcard._entity_nodes``: ``assert False`` in ``test_a_check_counts_current_node_rows``;
* ``wildcard._residue_state``: ``assert not True`` in ``test_a_check_reads_the_current_residue``.
"""
from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from tests.dbengine import rdbms_dsn, rdbms_required, shared_engine
from zanzibar.graphindex.models import Node, Residue
from zanzibar.schema import UnprovenExtensionWarning
from zanzibar.store import Store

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


def test_a_check_reads_the_current_residue(tmp_path):
    """Without the fix the last ``check`` still ALLOWS the banned user."""
    first, second, a, b = _two_stores(tmp_path)
    with first, second:
        a.add_tuple('user:*', 'viewer', 'doc:1')
        held = _held(first, Residue)
        assert held and a.check('user:u', 'can', 'doc:1')
        b.add_tuple('user:u', 'banned', 'doc:1')
        assert not a.check('user:u', 'can', 'doc:1')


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


def test_a_check_counts_current_node_rows(tmp_path):
    """Without the fix the last ``check`` of ``a`` DENIES: the held ``viewer`` node of
    ``folder:f`` still counts only its two bridges, so no node seems to make ``folder:f``
    exist."""
    query = ('folder:f#member', 'reader', 'doc:1')
    with pytest.warns(UnprovenExtensionWarning):
        first, second, a, b = _two_stores(
            tmp_path, CROSSING, object_wildcard_shapes=frozenset({('folder', 'viewer')}))
    with first, second:
        a.add_tuple('folder:*#seer', 'reader', 'doc:1')
        a.add_tuple('user:u', 'memo', 'folder:f')
        held = _held(first, Node)
        assert held and a.check(*query)
        b.add_tuple('user:v', 'viewer', 'folder:f')       # the held node gets a third edge
        b.remove_tuple('user:u', 'memo', 'folder:f')      # the other node of folder:f goes
        assert b.check(*query)
        assert a.check(*query)
