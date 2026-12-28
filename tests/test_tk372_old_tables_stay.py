"""TK-372: the graph index's tables have new names, and the tables of 0.1.x are left as they are.

``data/tk372_old_index/*.sql`` is a database as published zanzibar-index 0.1.3 leaves it, made by
``make_dumps.py`` beside it: stores ``a`` and ``b`` with an index each, ``src`` with tuples and no
index, ``raw`` with an index written directly (no cursor). Runs on SQLite, and on PostgreSQL with
a DSN. The plan: docs/tk372-cut-over-plan-2026-12-27.md, step S1.

Sabotage (2026-12-28, each alone, then restored):

* ``Node.__tablename__`` left ``zanzibar_node``: 3 failed on SQLite. ``IndexExists: index 'a'
  already exists (it already holds graph state)``; ``AssertionError: ['zanzibar_node',
  'zanzibar_node_unique_constraint']``; ``Extra items in the left set:
  ('src/zanzibar/graphindex/models.py', 'zanzibar_node')``. PostgreSQL does not even create
  the tables (``InvalidForeignKey ... referenced table "zanzibar_node"``).
* ``core.py::reserve_node_ids`` left drawing from ``zanzibar_node``'s sequence: SQLite 1 failed,
  ``('src/zanzibar/graphindex/core.py', 'zanzibar_node')``; PostgreSQL 2 failed, also
  ``AssertionError: zanzibar_node ... At index 1 diff: [(81, True)] != [(30, True)]``.
"""
from __future__ import annotations

import ast
import re
import sqlite3
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, SQLModel

from tests.dbengine import _sqlite_file_engine, rdbms_dsn, rdbms_required, server_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.store import Store, build_index, rebuild_index

ROOT = Path(__file__).resolve().parents[1]
DUMPS = Path(__file__).resolve().parent / 'data' / 'tk372_old_index'
SERVER = rdbms_dsn() is not None or rdbms_required()

#: As in ``make_dumps.py``.
SCHEMA = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define banned: [user]
    define viewer: [user, user:*, group#member] but not banned
'''
TUPLES = (('user:alice', 'member', 'group:eng'), ('group:eng#member', 'viewer', 'doc:1'),
          ('user:*', 'viewer', 'doc:2'), ('user:mallory', 'banned', 'doc:2'),
          ('user:bob', 'viewer', 'doc:3'))
GRID = tuple((u, 'viewer', d) for u in ('alice', 'bob', 'mallory', 'zed')
             for d in ('1', '2', '3'))

#: The tables of 0.1.x that hold the source of truth: the two versions share them.
SOURCE = ('zanzibar_relation_tuple', 'zanzibar_tuple_log', 'zanzibar_schema_record')
#: The tables of 0.1.x that hold its index: nothing of this version may write them.
OLD_INDEX = ('zanzibar_store', 'zanzibar_node', 'zanzibar_edge', 'zanzibar_residue',
             'zanzibar_residue_ref', 'zanzibar_delta_outbox', 'zanzibar_index_cursor')


#: What 0.1.4 added to the index; the dumps are of 0.1.3.
NEW_IN_014 = ('zanzibar_index_entity', 'zanzibar_index_entity_ordinal_unique',
              'zanzibar_index_generation', 'zanzibar_reach_out', 'zanzibar_reach_in',
              'zanzibar_reach_family', 'zanzibar_reach_where', 'zanzibar_residue_by_subject',
              'zanzibar_residue_star')


def old_database(tmp_path):
    """An engine on the 0.1.3 database, before anything of this version has touched it."""
    if SERVER:
        engine = server_engine(clean=True)
        with engine.begin() as c:
            c.exec_driver_sql('DROP SCHEMA public CASCADE')
            c.exec_driver_sql('CREATE SCHEMA public')
        raw = engine.raw_connection()
        try:
            with raw.cursor() as cur:
                cur.execute((DUMPS / 'postgresql.sql').read_text(encoding='utf-8'))
            raw.commit()
        finally:
            raw.close()
        return engine
    path = tmp_path / 'old.db'
    db = sqlite3.connect(path)
    db.executescript((DUMPS / 'sqlite.sql').read_text(encoding='utf-8'))
    db.close()
    return _sqlite_file_engine(path)        # its create_all adds this version's tables


def old_index_as_stored(engine) -> dict:
    """Every definition and every row of the 0.1.x index tables, and where their ids stand."""
    out = {}
    with engine.connect() as c:
        for table in OLD_INDEX:
            if engine.dialect.name == 'sqlite':
                shape = c.execute(text(
                    'select type, name, sql from sqlite_master where tbl_name = :t '
                    'order by type, name'), {'t': table}).all()
                counter = c.execute(text('select seq from sqlite_sequence where name = :t'),
                                    {'t': table}).all()
            else:
                shape = c.execute(text(
                    'select column_name, data_type, is_nullable, column_default '
                    'from information_schema.columns where table_schema = current_schema() '
                    'and table_name = :t order by ordinal_position'), {'t': table}).all()
                shape += c.execute(text(
                    'select conname, pg_get_constraintdef(oid), convalidated::text, null '
                    'from pg_constraint where conrelid = cast(:t as regclass) order by 1'),
                    {'t': table}).all()
                shape += c.execute(text(
                    'select indexname, indexdef, null, null from pg_indexes '
                    'where schemaname = current_schema() and tablename = :t order by 1'),
                    {'t': table}).all()
                seq = c.execute(text("select pg_get_serial_sequence(:t, 'id')"),
                                {'t': table}).scalar() if table != 'zanzibar_store' else None
                counter = c.execute(text(f'select last_value, is_called from {seq}')).all() \
                    if seq else []
            rows = c.execute(text(f'select * from {table} order by id')).all()
            assert shape, table
            out[table] = (shape, counter, rows)
    return out


def held(tuples) -> Oracle:
    facts = []
    for s, r, o in tuples:
        who, _, pred = s.partition('#')
        facts.append(OracleTuple(pred or '...', *who.split(':'), r, *o.split(':')))
    return Oracle(SCHEMA, facts)


def answers(store: Store, tuples) -> None:
    ref = held(tuples)
    want = [ref.check('...', 'user', u, r, 'doc', d) for u, r, d in GRID]
    assert [store.check(f'user:{u}', r, f'doc:{d}') for u, r, d in GRID] == want
    assert True in want and False in want


def work(engine) -> None:
    """What an upgrade does and then some: build every store, write, revoke, rebuild."""
    for name in ('a', 'b', 'src', 'raw'):
        with Session(engine) as s:
            build_index(s, name)
    with Session(engine) as s:
        for name in ('a', 'src'):
            store = Store(s, name)
            held_now = set(TUPLES)
            answers(store, held_now)
            for op, t in (('remove', TUPLES[0]), ('add', ('user:zed', 'viewer', 'doc:3')),
                          ('add', ('user:bob', 'banned', 'doc:2')),
                          ('remove', TUPLES[3]), ('remove', TUPLES[4])):
                (store.add_tuple if op == 'add' else store.remove_tuple)(*t)
                (held_now.add if op == 'add' else held_now.discard)(t)
                answers(store, held_now)
            assert store.lookup_reverse('viewer', 'doc:3').node_ids
            assert store.lookup_bitmap('user:alice', object_type='doc', relation='viewer') is not None
            store.catch_up()
    with Session(engine) as s:
        rebuild_index(s, 'a')
    with Session(engine) as s:
        Store(s, 'b').remove_tuple(*TUPLES[1])
        answers(Store(s, 'b'), set(TUPLES) - {TUPLES[1]})


def test_the_old_index_tables_stay_as_they_were(tmp_path):
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    before = old_index_as_stored(engine)
    assert all(rows for _, _, rows in before.values()), 'an empty old table proves little'
    work(engine)
    after = old_index_as_stored(engine)
    for table in OLD_INDEX:
        assert after[table] == before[table], table
    engine.dispose()


# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #

def old_names() -> set[str]:
    """Every table, constraint, index and sequence name 0.1.3 gave its index, from both dumps,
    and the names 0.1.4 added."""
    names = set(OLD_INDEX) | set(NEW_IN_014)
    for dump in ('sqlite.sql', 'postgresql.sql'):
        sql = (DUMPS / dump).read_text(encoding='utf-8')
        names |= set(re.findall(r'\b((?:ix_)?zanzibar_[a-z_]+)\b',
                                '\n'.join(x for x in sql.splitlines()
                                          if not x.startswith(('--', 'INSERT')))))
    shared = {n for n in names
              if any(n.removeprefix('ix_').startswith(t) for t in SOURCE)}
    return names - shared


def test_no_model_takes_a_name_of_the_old_index():
    old = old_names()
    assert {'zanzibar_node', 'zanzibar_node_unique_constraint', 'ix_zanzibar_edge_store_object',
            'zanzibar_edge_subject_id_fkey', 'zanzibar_index_cursor_id_seq'} <= old, sorted(old)
    new = set()
    for table in SQLModel.metadata.tables.values():
        new.add(table.name)
        new |= {c.name for c in table.constraints if isinstance(c.name, str)}
        new |= {i.name for i in table.indexes}
    assert not old & new, sorted(old & new)


#: ``(file, name)`` -> why this file may name that table of 0.1.x in a string.
MAY_NAME = {
    ('src/zanzibar/store/schema_io.py', 'zanzibar_index_cursor'):
        '_refuse_unbuilt_index reads it: an index 0.1.x made (TK-372 S6)',
    ('src/zanzibar/store/schema_io.py', 'zanzibar_node'):
        '_refuse_unbuilt_index reads it, and TablesOutdated, which 0.1.x raised for it',
    ('src/zanzibar/store/schema_io.py', 'zanzibar_delta_outbox'):
        '_old_outbox_head reads its highest id (TK-372 S8)',
}


def strings_naming(names, path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            found |= {n for n in names
                      if re.search(rf'(?<![A-Za-z0-9_]){n}(?![A-Za-z0-9_])', node.value)}
    return found


def test_no_source_string_names_an_old_index_table():
    """Raw SQL, a message or a docstring: a statement left on an old name would read or write
    another version's index."""
    old, found = old_names(), set()
    files = [p for d in ('src', 'scripts', 'benchmarks', 'formal') for p in (ROOT / d).rglob('*.py')
             if '.lake' not in p.parts]
    assert len(files) > 50, len(files)
    for path in files:
        found |= {(path.relative_to(ROOT).as_posix(), n) for n in strings_naming(old, path)}
    assert found - set(MAY_NAME) == set()
    assert set(MAY_NAME) - found == set(), 'a stale entry'
