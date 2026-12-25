"""row 353: the edge table's keys to the node table are (store_id, id) pairs that an index serves,
and a database made with the keys of 0.1.0 to 0.1.3 keeps working as it is.

When a node is deleted the database looks for rows that still name it. PostgreSQL makes no index for
a foreign key, so on ``subject_id`` alone that look-up read all of ``zanzibar_edge`` per deleted node.
Plan and measurements: docs/tk353-edge-foreign-keys-2026-12-25.md. The tests that need a real
PostgreSQL (no scan, the upgrade SQL, row locks) are in tests/test_postgres_ha.py, section row 353.
"""
from __future__ import annotations

import warnings

import pytest
from sqlalchemy import ForeignKeyConstraint, event, inspect, text
from sqlmodel import Session, SQLModel, UniqueConstraint

import zanzibar.graphindex.models as gi_models
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex.core import is_sqlite
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.store import Store

SCHEMA = """
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define blocked: [user]
    define viewer: [user, user:*, group#member] but not blocked
"""

#: What the 0.1.0 and 0.1.3 wheels from PyPI emit for the two tables (their CreateTable and CreateIndex
#: were run on 2026-12-25 and are byte-identical), but for ``{id}``, which differs per database.
TABLES_0_1 = (
    "CREATE TABLE zanzibar_node (id {id}, store_id VARCHAR NOT NULL, predicate VARCHAR NOT NULL, "
    "type VARCHAR NOT NULL, name VARCHAR NOT NULL, wildcard VARCHAR NOT NULL, implicit BOOLEAN NOT NULL, "
    "reference_count INTEGER NOT NULL, "
    "CONSTRAINT zanzibar_node_unique_constraint UNIQUE (store_id, predicate, type, name, wildcard), "
    "FOREIGN KEY(store_id) REFERENCES zanzibar_store (id))",
    "CREATE INDEX ix_zanzibar_node_store_id ON zanzibar_node (store_id)",
    "CREATE TABLE zanzibar_edge (id {id}, store_id VARCHAR NOT NULL, subject_id INTEGER NOT NULL, "
    "object_id INTEGER NOT NULL, direct_edge_count INTEGER NOT NULL, indirect_edge_count INTEGER NOT NULL, "
    "derived BOOLEAN NOT NULL, "
    "CONSTRAINT zanzibar_edge_unique_constraint UNIQUE (store_id, subject_id, object_id), "
    "FOREIGN KEY(store_id) REFERENCES zanzibar_store (id), FOREIGN KEY(subject_id) REFERENCES zanzibar_node (id), "
    "FOREIGN KEY(object_id) REFERENCES zanzibar_node (id))",
    "CREATE INDEX ix_zanzibar_edge_store_object ON zanzibar_edge (store_id, object_id)",
)


def make_0_1_tables(engine) -> None:
    """Put the 0.1.0 to 0.1.3 form of the two tables in place of the (empty) current ones."""
    lite = engine.dialect.name == 'sqlite'
    pk = 'INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT' if lite else 'SERIAL PRIMARY KEY'
    with engine.begin() as c:
        c.execute(text('DROP TABLE zanzibar_edge'))
        # zanzibar_residue names the node table too, on (object_node_id): the same in both forms
        c.execute(text('DROP TABLE zanzibar_residue'))
        c.execute(text('DROP TABLE zanzibar_node'))
        for ddl in TABLES_0_1:
            c.execute(text(ddl.format(id=pk)))
    SQLModel.metadata.create_all(engine)        # what a user runs on an old database


def edge_keys(bind) -> set[tuple[str, ...]]:
    """The columns of each foreign key from the edge table to the node table, as the database has them."""
    return {tuple(fk['constrained_columns']) for fk in inspect(bind).get_foreign_keys('zanzibar_edge')
            if fk['referred_table'] == 'zanzibar_node'}


OLD_KEYS = {('subject_id',), ('object_id',)}
NEW_KEYS = {('store_id', 'subject_id'), ('store_id', 'object_id')}


def test_every_key_to_the_node_table_is_served_by_an_index():
    """For each foreign key to ``zanzibar_node`` some index of the referring table starts with exactly
    its columns, so no deletion of a node can cost a scan. Derived from the models: a new table that
    names nodes is covered by itself.

    Sabotage (2026-12-25), ``Index('ix_zanzibar_edge_store_object', ...)`` removed from ``Edge``:
    ``AssertionError: no index serves [('zanzibar_edge', ['store_id', 'object_id'])]``. The two old keys
    put back in place of the pairs: ``AssertionError: no index serves [('zanzibar_edge', ['object_id']),
    ('zanzibar_edge', ['subject_id'])]``."""
    seen, bare = 0, []
    for t in SQLModel.metadata.tables.values():
        led = [[c.name for c in ix.columns] for ix in t.indexes]
        led += [[c.name for c in u.columns] for u in t.constraints if isinstance(u, UniqueConstraint)]
        for fk in t.constraints:
            if isinstance(fk, ForeignKeyConstraint) and fk.referred_table.name == 'zanzibar_node':
                seen += 1
                cols = [c.name for c in fk.columns]
                if not any(sorted(ix[:len(cols)]) == sorted(cols) for ix in led):
                    bare.append((t.name, cols))
    assert seen >= 3, seen          # two of the edge table, one of the residue table
    assert not bare, f'no index serves {sorted(bare)}'


GRID = [(u, rel, d) for u in ('u0', 'u1', 'u2', 'ghost', '*') for rel in ('viewer', 'blocked') for d in ('d0', 'd1')]


def history(session) -> tuple[object, list[bool]]:
    """Writes that make and delete nodes on every path (user edges, derived edges, residues); then the
    index rows and the answers, the answers checked against the oracle."""
    held: set[tuple[str, str, str]] = set()
    store = Store(session, 'g', schema=SCHEMA)
    for op, s, r, o in (
            ('add', 'user:u0', 'member', 'group:a'), ('add', 'group:a#member', 'member', 'group:b'),
            ('add', 'group:b#member', 'viewer', 'doc:d0'), ('add', 'user:*', 'viewer', 'doc:d1'),
            ('add', 'user:u1', 'blocked', 'doc:d1'), ('add', 'user:u2', 'viewer', 'doc:d0'),
            ('add', 'user:u0', 'blocked', 'doc:d0'), ('remove', 'user:u2', 'viewer', 'doc:d0'),
            ('remove', 'group:a#member', 'member', 'group:b'), ('remove', 'user:u1', 'blocked', 'doc:d1'),
            ('add', 'user:u2', 'member', 'group:b'), ('remove', 'user:u0', 'member', 'group:a'),
            ('add', 'user:u2', 'blocked', 'doc:d1')):
        (store.add_tuple if op == 'add' else store.remove_tuple)(s, r, o)
        (held.add if op == 'add' else held.discard)((s, r, o))
    session.close()
    store = Store(session, 'g')                 # reopened, as after an upgrade of the library
    answers = [store.check(f'user:{u}', rel, f'doc:{d}') for u, rel, d in GRID]
    ts = []
    for s, r, o in sorted(held):
        who, _, pred = s.partition('#')
        ts.append(OracleTuple(pred or '...', *who.split(':'), r, *o.split(':')))
    ref = Oracle(SCHEMA, ts)
    assert answers == [ref.check('...', 'user', u, rel, 'doc', d) for u, rel, d in GRID]
    return snapshot_rows(session, 'g'), answers


def test_a_database_with_the_0_1_keys_keeps_working_without_the_upgrade(tmp_path):
    """The same history on the tables of 0.1.0 to 0.1.3 and on today's: nothing refuses the old ones, and
    the index rows and the answers are equal. SQLite runs with ``foreign_keys`` ON (its default is
    off), so both forms of the key are really enforced there too.

    Sabotage (2026-12-25), ``src/zanzibar/store/schema_io.py::refuse_reusable_node_ids`` also asking for
    the new index: ``zanzibar.store.schema_io.TablesOutdated: table 'zanzibar_node' in this SQLite
    database has no AUTOINCREMENT ...``. Control, the call of ``make_0_1_tables`` removed:
    ``AssertionError: assert {('store_id',...'subject_id')} == {('object_id'...subject_id',)}``."""
    got = {}
    for form, keys in (('old', OLD_KEYS), ('new', NEW_KEYS)):
        engine = shared_engine(tmp_path, f'{form}.sqlite')
        if form == 'old':
            make_0_1_tables(engine)
        if engine.dialect.name == 'sqlite':
            event.listen(engine, 'connect', lambda raw, _rec: raw.execute('PRAGMA foreign_keys=ON'))
            engine.dispose()
        assert edge_keys(engine) == keys
        with Session(engine) as s, warnings.catch_warnings():
            warnings.simplefilter('ignore')
            if is_sqlite(s):
                assert s.connection().exec_driver_sql('PRAGMA foreign_keys').scalar() == 1
                s.rollback()
            got[form] = history(s)
        assert edge_keys(engine) == keys        # and opening it did not alter it
        engine.dispose()
    assert got['old'] == got['new']


def test_a_loaded_edge_gives_its_nodes():
    """``Edge.subject`` and ``Edge.object`` join on the node's id alone, not on the pair of the key, so
    a node the session already holds comes without a statement.

    Sabotage (2026-12-25), ``Edge.store_id == Node.store_id`` added to the ``primaryjoin`` of
    ``Edge.subject``: ``AssertionError: subject``, ``assert False``, ``where False = <...>.use_get``."""
    mapper = inspect(gi_models.Edge)
    for name in ('subject', 'object'):
        assert mapper.relationships[name].strategy.use_get, name
        assert [c.name for c, _ in mapper.relationships[name].local_remote_pairs] == [f'{name}_id']


@pytest.mark.parametrize('pair', sorted(NEW_KEYS))
def test_an_edge_cannot_name_a_node_of_another_store(pair, tmp_path):
    """New with the pair keys: the database refuses it. (``PRAGMA foreign_keys`` ON for SQLite.)

    Sabotage (2026-12-25), the two old one-column keys put back in ``Edge``: ``2 failed``,
    ``Failed: DID NOT RAISE IntegrityError``."""
    from sqlalchemy.exc import IntegrityError
    engine = shared_engine(tmp_path, 'x.sqlite')
    if engine.dialect.name == 'sqlite':
        event.listen(engine, 'connect', lambda raw, _rec: raw.execute('PRAGMA foreign_keys=ON'))
        engine.dispose()
    with Session(engine) as s:
        for st in ('a', 'b'):
            s.add(gi_models.IndexStore(id=st))
        s.flush()
        n = {st: [gi_models.Node(store_id=st, predicate='p', type='t', name=str(i)) for i in range(2)] for st in 'ab'}
        s.add_all(n['a'] + n['b'])
        s.flush()
        s.add(gi_models.Edge(store_id='a', subject_id=n['a'][0].id, object_id=n['a'][1].id))
        s.flush()                               # control: within one store it is accepted
        ends = dict(subject_id=n['a'][1].id, object_id=n['a'][0].id) | {pair[1]: n['b'][0].id}
        s.add(gi_models.Edge(store_id='a', **ends))
        with pytest.raises(IntegrityError, match='(?i)foreign key'):
            s.flush()
        s.rollback()
