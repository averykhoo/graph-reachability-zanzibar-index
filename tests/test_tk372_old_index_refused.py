"""TK-372 step S6: a store whose index only 0.1.x built is refused until it is built.

The database is the 0.1.3 one of tests/test_tk372_old_tables_stay.py. Runs on SQLite, and on
PostgreSQL with a DSN.

Sabotage (2026-12-28, SQLite, each alone, then restored; failed of 8):

* ``_refuse_unbuilt_index`` returns at once: 4, ``Failed: DID NOT RAISE IndexNotBuilt``.
* ``Store`` asks after ``ensure_cursor``: 5, ``DID NOT RAISE`` (the cursor just made says the
  store was judged already, so the index would answer empty and ``build_index`` be refused).
* only the old cursor is evidence, not the old nodes: 1 (``raw``), ``DID NOT RAISE``.
* this version's cursor not asked for: 7, ``IndexNotBuilt: store 'a' has a graph index ...``
  from ``build_index`` itself and from stores already built.
* asked at every ``Store`` open: 1, ``assert not ['PRAGMA main.table_info("zanzibar_index_cursor")
  ()', "select 1 from zanzibar_index_cursor where index_store_id = ? limit 1 ('a',)"]``.

Step S7, the bitmap test alone (2026-12-28): the old cursor not asked,
``Failed: DID NOT RAISE GraphIndexOwnsWrites``; asked without the store id, ``GraphIndexOwnsWrites:
store 'src' has a graph index ('a') ...``.

Step S8, the two consumer tests on SQLite and PostgreSQL 16 (2026-12-28): the marker written
without ``past``, or only where it was before, both fail on both databases; ``setval`` not run
fails on PostgreSQL only; SQLite's explicit id dropped fails on SQLite only. Each ``Failed: DID
NOT RAISE SnapshotRequired``.

The how-to's statements (2026-12-28, SQLite): the old cursor's ``DELETE`` dropped from tables.md,
``assert 8 == 9``; with that count loosened too, ``GraphIndexOwnsWrites: store 'a' has ...``.
"""
from __future__ import annotations

import pathlib
import re
import sqlite3

import pytest
from sqlalchemy import create_engine, event, text
from sqlmodel import Session, SQLModel

from tests.dbengine import rdbms_dsn, rdbms_required
from tests.test_tk372_old_tables_stay import (DUMPS, OLD_INDEX, SCHEMA, TUPLES, answers,
                                              old_database, old_index_as_stored, old_names)
from zanzibar import GraphIndexOwnsWrites, IndexNotBuilt, SnapshotRequired, TablesNotCreated
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark
from zanzibar.store import Store, build_index, rebuild_index
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store.schema_io import open_graph_index


def everything(engine) -> dict:
    """Every row of every table of this version."""
    with engine.connect() as c:
        return {t.name: sorted(map(repr, c.execute(t.select()).all()))
                for t in SQLModel.metadata.sorted_tables}


#: The ways to open a store that has an index.
OPENS = {
    'sync': lambda s, name: Store(s, name),
    'async': lambda s, name: Store(s, name, sync=False),
    'with the schema': lambda s, name: Store(s, name, schema=SCHEMA),
    'the index itself': lambda s, name: open_graph_index(s, name),
    'the index, no store row': lambda s, name: open_graph_index(s, name, create_store_row=False),
}


@pytest.mark.parametrize('name', ['a', 'b', 'raw'])
def test_an_unbuilt_old_index_is_refused_and_nothing_is_written(tmp_path, name):
    """``a`` and ``b`` have a cursor of 0.1.3; ``raw`` has only its nodes."""
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    before, old = everything(engine), old_index_as_stored(engine)
    for way, opened in OPENS.items():
        with Session(engine) as s:
            with pytest.raises(IndexNotBuilt, match=rf"zanzibar\.store\.build_index\(session, '{name}'\)") as got:
                opened(s, name)
            assert got.value.store_id == name, way
            assert not s.in_transaction() or way.startswith('the index'), way
    assert everything(engine) == before
    assert old_index_as_stored(engine) == old
    with Session(engine) as s:
        build_index(s, name)                    # the way out
    for opened in OPENS.values():
        with Session(engine) as s:
            opened(s, name)
    with Session(engine) as s:
        answers_of = Store(s, name)
        if name == 'raw':
            assert not answers_of.check('user:dan', 'member', 'group:raw')     # no stored tuple
        else:
            answers(answers_of, set(TUPLES))
    engine.dispose()


def test_each_store_is_judged_on_its_own(tmp_path):
    """Beside a built store the others stay refused; a store id the old database never had, and
    a store with tuples and no index, open as they did."""
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        build_index(s, 'a')
    with Session(engine) as s:
        with pytest.raises(IndexNotBuilt):
            Store(s, 'b')
        answers(Store(s, 'a'), set(TUPLES))
        answers(Store(s, 'src'), set(TUPLES))
        fresh = Store(s, 'new', schema=SCHEMA)
        fresh.add_tuple('user:alice', 'viewer', 'doc:1')
        assert fresh.check('user:alice', 'viewer', 'doc:1')
    engine.dispose()


def test_adopt_builds_an_old_index(tmp_path):
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        store, _ = Store.adopt(s, 'b')
        answers(store, set(TUPLES))
    engine.dispose()


def bare_database(tmp_path):
    """The 0.1.3 database on which ``create_all`` of this version never ran."""
    if rdbms_dsn() is not None or rdbms_required():
        return old_database(tmp_path)       # the server's one loads the dump and no more
    path = tmp_path / 'bare.db'
    db = sqlite3.connect(path)
    db.executescript((DUMPS / 'sqlite.sql').read_text(encoding='utf-8'))
    db.close()
    return create_engine(f'sqlite:///{path}')


def test_without_create_all_the_missing_tables_are_named_first(tmp_path):
    engine = bare_database(tmp_path)
    with Session(engine) as s, pytest.raises(TablesNotCreated):
        Store(s, 'a')
    engine.dispose()


def test_a_built_store_opens_without_looking_at_the_old_tables(tmp_path):
    """The ordinary open asks nothing about them: no statement, parameters included, names one."""
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        build_index(s, 'a')
    said: list[str] = []
    event.listen(engine, 'before_cursor_execute',
                 lambda conn, cursor, statement, parameters, *rest: said.append(
                     f'{statement} {parameters}'))
    with Session(engine) as s:
        Store(s, 'a')
    assert said
    # the parameters too: on PostgreSQL a catalog question names its table there
    looked = [q for q in said
              if any(re.search(rf'(?<![a-z0-9_]){n}(?![a-z0-9_])', q) for n in old_names())]
    assert not looked, looked
    engine.dispose()


def test_the_drop_statements_of_the_changelog(tmp_path):
    """Run by hand once satisfied: the statements as printed, and the built store goes on."""
    changelog = (DUMPS.parents[2] / 'CHANGELOG.md').read_text(encoding='utf-8')
    block = re.search(r'```sql\n(-- the tables of 0\.1\.x.*?)```', changelog, re.S)
    assert block
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    for name in ('a', 'b', 'raw'):
        with Session(engine) as s:
            build_index(s, name)
    with engine.begin() as c:
        for statement in block[1].split(';'):
            lines = [x for x in statement.splitlines() if x.strip() and not x.startswith('--')]
            if lines:
                c.execute(text('\n'.join(lines)))
    with engine.connect() as c:
        left = {n for n in old_names() if c.dialect.has_table(c, n)}
    assert not left, left
    for name in ('a', 'b'):
        with Session(engine) as s:
            answers(Store(s, name), set(TUPLES))
    engine.dispose()


def test_a_bitmap_store_refuses_beside_an_old_index(tmp_path):
    """Step S7: a 0.1.x process could still serve that index, and would not see the write."""
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    for name in ('a', 'src'):
        with Session(engine) as s:
            build_bitmap_view(s, name)
    with Session(engine) as s:
        before = everything(engine)
        with pytest.raises(GraphIndexOwnsWrites) as got:
            BitmapStore(s, 'a').add_tuple('user:zed', 'member', 'group:eng')
        assert (got.value.store_id, got.value.index_store_id) == ('a', 'a')
    assert everything(engine) == before
    with Session(engine) as s:
        BitmapStore(s, 'src').add_tuple('user:zed', 'member', 'group:eng')    # no index
    engine.dispose()


@pytest.mark.parametrize('bulk', [True, False])
def test_a_consumer_of_the_old_outbox_is_told_to_take_a_snapshot(tmp_path, bulk):
    """Step S8: a position taken from the 0.1.x outbox never reads as "nothing changed"."""
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    with engine.connect() as c:
        heads = dict(c.execute(text(
            'select store_id, max(id) from zanzibar_delta_outbox group by store_id')).all())
    old_head = max(heads.values())
    assert set(heads) >= {'a', 'b'} and old_head > 10, heads
    for name in ('a', 'b'):
        with Session(engine) as s:
            build_index(s, name, bulk=bulk)
        with Session(engine) as s:
            for position in (heads[name], old_head):
                with pytest.raises(SnapshotRequired):
                    outbox_rows(s, name, position)
    with Session(engine) as s:
        at = outbox_watermark(s, 'a')
        Store(s, 'a').add_tuple('user:zed', 'member', 'group:eng')
        rows = outbox_rows(s, 'a', at)
        assert rows and min(r.id for r in rows) > at > old_head
    with Session(engine) as s:
        rebuild_index(s, 'a', bulk=bulk)        # ids go on from where they are
        assert outbox_watermark(s, 'a') > rows[-1].id
    engine.dispose()


def test_the_refusal_of_a_separate_index_id_names_its_source(tmp_path):
    """Followed as printed for the index id alone, the advice would build an empty index."""
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    with engine.begin() as c:
        c.execute(text("update zanzibar_index_cursor set source_store_id = 'src', "
                       "index_store_id = 'idx' where index_store_id = 'a'"))
    with Session(engine) as s:
        with pytest.raises(IndexNotBuilt, match=r"build_index\(session, 'src', index_store_id='idx'\)") as got:
            Store(s, 'idx', schema=SCHEMA)
        assert (got.value.store_id, got.value.source_store_id) == ('idx', 'src')
    engine.dispose()


def test_the_give_up_statements_of_the_bitmap_how_to(tmp_path):
    """The two statements of the how-to and the graph-index block of "Deleting a store" without
    ``_v2`` let a ``BitmapStore`` write and leave 0.1.x nothing that its ``build_index`` would
    refuse.

    SABOTAGE, 2026-12-29, the how-to's edge statement naming no table: ``AssertionError: zanzibar_edge``,
    ``assert 9 == 0``."""
    tables = (DUMPS.parents[2] / 'userdocs/reference/tables.md').read_text(encoding='utf-8')
    block = tables.split('-- the graph index')[1].split('-- the next four')[0]
    statements = [x.strip() for x in block.replace('_v2', '').split(';') if x.strip()]
    how_to = (DUMPS.parents[2] / 'userdocs/how-to/bitmap-store.md').read_text(encoding='utf-8')
    first = how_to.split('for tables that only 0.1.x has')[1].split('```sql')[1].split('```')[0]
    statements = [x.strip() for x in first.split(';') if x.strip()] + statements
    # six of the block are for the tables of sets, which no 0.1.x database has: skipped below
    assert len(statements) == 2 + 13, statements
    engine = old_database(tmp_path)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        build_bitmap_view(s, 'a')
    with engine.begin() as c:
        for statement in statements:
            if c.dialect.has_table(c, statement.split()[2]):
                c.execute(text(statement), {'id': 'a'})
    with Session(engine) as s:
        BitmapStore(s, 'a').add_tuple('user:zed', 'member', 'group:eng')
    with engine.connect() as c:
        for table, column in (('zanzibar_node', 'store_id'), ('zanzibar_edge', 'store_id'),
                              ('zanzibar_index_cursor', 'index_store_id')):
            count = f'select count(*) from {table} where {column} = :s'
            assert c.execute(text(count), {'s': 'a'}).scalar() == 0, table
            assert c.execute(text(count), {'s': 'b'}).scalar() > 0, table
    engine.dispose()


def test_the_delete_statements_for_a_0_1_x_store(tmp_path):
    """userdocs/reference/tables.md, "Deleting a store": its statements for the tables of 0.1.x
    run in the order printed with foreign keys enforced, and remove that store's rows only (TK-372).

    Sabotage (2026-12-29, SQLite and PostgreSQL 16, each alone): the `zanzibar_edge` statement
    dropped, or moved after the node one, `IntegrityError ... FOREIGN KEY constraint failed` and
    `ForeignKeyViolation`; the `zanzibar_residue_ref` one dropped, `assert not True` (2 rows left).
    Either statement for a table of 0.1.4 dropped: `assert not True`, 1 row left.
    """
    doc = (pathlib.Path(__file__).parents[1] / 'userdocs' / 'reference' / 'tables.md').read_text(
        encoding='utf-8')
    block = doc.split('in tables without `_v2`', 1)[1].split('```sql', 1)[1].split('```', 1)[0]
    statements = [s.strip() for s in block.split(';') if s.strip()]
    tables = {t: 'store_id' for t in OLD_INDEX}
    tables.update(zanzibar_store='id', zanzibar_index_cursor='index_store_id')
    engine = old_database(tmp_path)
    with engine.begin() as c:               # the dump is of 0.1.3: these two came with 0.1.4
        for added in ('zanzibar_index_entity', 'zanzibar_index_generation'):
            c.execute(text(f'create table {added} (store_id varchar not null)'))
            c.execute(text(f"insert into {added} values ('a'), ('b')"))
            tables[added] = 'store_id'
    if engine.dialect.name == 'sqlite':
        event.listen(engine, 'connect', lambda dbapi, _: dbapi.execute('PRAGMA foreign_keys=ON'))
        engine.dispose()                        # so that every connection from here on has it

    def rows(c, store):
        return {t: c.execute(text(f'select count(*) from {t} where {column} = :s'),
                             {'s': store}).scalar() for t, column in tables.items()}

    with engine.begin() as c:
        if engine.dialect.name == 'sqlite':
            assert c.exec_driver_sql('PRAGMA foreign_keys').scalar() == 1
        before, other = rows(c, 'a'), rows(c, 'b')
        assert all(before.values()) and all(other.values()), (before, other)
        for statement in statements:
            c.execute(text(statement), {'id': 'a'})
        assert not any(rows(c, 'a').values()), rows(c, 'a')
        assert rows(c, 'b') == other
    engine.dispose()
