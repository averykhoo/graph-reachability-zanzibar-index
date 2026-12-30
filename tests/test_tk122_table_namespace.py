"""TK122 (2026-10-07): the library's tables live in a `zanzibar_` namespace, and a clash
with a consumer's own table is LOUD.

Before TK122 the ten tables had generic names (`store`, `node`, `edge`, ...) on SQLModel's
default metadata, and every one set `extend_existing=True`. Observed 2026-10-07 against an
installed wheel: an application that declared its own `node` table and THEN imported
`zanzibar.graphindex` got no error, and its table silently gained our columns
(`['id', 'label', 'store_id', 'predicate', 'type', 'name', 'wildcard', 'implicit',
'reference_count']`). Map: `docs/pypi-readiness-2026-10-07.md` sec 2 B2.

The clash tests run in a SUBPROCESS: SQLModel's metadata is process-global, so declaring a
colliding table in this process would poison every later test in the tile.

Sabotage evidence (2026-10-07, TK122), each mutation applied alone and the bytes restored:

    S1 re-add {'extend_existing': True} on Node only -> 1 failed, 5 passed
       (test_a_consumer_table_declared_first_makes_our_import_fail_loudly[zanzibar_node])
    S2 un-prefix relation_tuple's __tablename__       -> 2 failed, 4 passed
       (test_the_library_declares_exactly_fourteen_tables, then named ..._ten_tables,
        test_every_table_and_named_constraint_is_prefixed)
    S3 un-prefix one explicit Index name (tuple_log)  -> 1 failed, 5 passed
       (test_every_table_and_named_constraint_is_prefixed)

10 -> 14 on 2026-12-23 (TK-332, deliberate): the bitmap engine prototype adds four
`zanzibar_bm_*` tables. They exist only for a process that imports `zanzibar.bitmapengine`:
the ten a `Store` user gets are pinned apart, in a fresh interpreter. Observed:

    S4 `import zanzibar.bitmapengine.models` added to store/models.py -> 1 failed, 6 passed
       (test_a_store_user_still_gets_exactly_ten_tables: "14 [...")
    S5 un-prefix BmStore's __tablename__              -> 2 failed, 5 passed
       (test_the_library_declares_exactly_fourteen_tables,
        test_every_table_and_named_constraint_is_prefixed)

14 -> 16, and ten -> twelve for a `Store` user, on 2026-12-23 (TK-318, deliberate): the graph
index numbers its names in `zanzibar_index_entity`, under `zanzibar_index_generation`. Observed:

    S6 un-prefix IndexGeneration's __tablename__     -> 2 failed, 5 passed
       (test_the_library_declares_exactly_sixteen_tables,
        test_every_table_and_named_constraint_is_prefixed: "AssertionError: index_generation")

2026-12-25 (TK-353): the edge table's two keys to the node table are the first NAMED foreign keys. Observed:

    S7 un-prefix 'zanzibar_edge_store_subject_fkey'  -> test_every_table_and_named_constraint_is_prefixed:
       "AssertionError: ('zanzibar_edge', 'edge_store_subject_fkey')"

16 -> 20, and twelve -> sixteen for a `Store` user, on 2026-12-26 (TK-364, deliberate): the graph
index's pair sets add four `zanzibar_reach_*` tables (not wired in yet).

20 -> 22, and sixteen -> eighteen for a `Store` user, on 2026-12-27 (TK-382, deliberate): the
reverse index of a set store adds `zanzibar_residue_by_subject_v2` and `zanzibar_residue_star_v2`.

2026-12-30 (TK-404): the change log's table is in its own metadata, `change_log_metadata`, so
`create_all` of `SQLModel.metadata` makes fifteen for a `Store` user; the library still
declares twenty.

22 -> 20, and eighteen -> sixteen for a `Store` user, on 2026-12-29 (TK-372, deliberate): the
row tables `zanzibar_edge_v2` and `zanzibar_residue_ref_v2` are deleted. The named keys of S7 went
with the edge table; no foreign key of the library is named now.
"""
import inspect
import os
import subprocess
import sys
import textwrap

import pytest
from sqlalchemy import ForeignKeyConstraint
from sqlmodel import SQLModel, UniqueConstraint

import zanzibar.bitmapengine.models as bm_models
import zanzibar.store.models as cs_models
import zanzibar.graphindex.models as gi_models
from zanzibar.graphindex import change_log_metadata
import zanzibar.setengine.models as se_models

PREFIX = "zanzibar_"
MODULES = (gi_models, se_models, cs_models, bm_models)


def _library_tables():
    out = []
    for mod in MODULES:
        for _, obj in inspect.getmembers(mod, inspect.isclass):
            if (obj.__module__ == mod.__name__ and issubclass(obj, SQLModel)
                    and hasattr(obj, "__table__")):
                out.append(obj.__table__)
    return out


def test_the_library_declares_exactly_twenty_tables():
    """A count pin, so a new model cannot slip past the namespace checks below by
    living in a module this file does not walk."""
    names = sorted(t.name for t in _library_tables())
    assert len(names) == 20, names
    registered = {n for n in SQLModel.metadata.tables if n.startswith(PREFIX)}
    assert list(change_log_metadata.tables) == ['zanzibar_delta_outbox_v2']
    assert registered.isdisjoint(change_log_metadata.tables)
    assert registered | set(change_log_metadata.tables) == set(names)


def test_every_table_and_named_constraint_is_prefixed():
    for t in _library_tables():
        assert t.name.startswith(PREFIX), t.name
        # A PK, and a FK of one column, is unnamed (the database names it). A UniqueConstraint
        # always has a name, global per schema on PostgreSQL; a FK is checked when it has one.
        for c in t.constraints:
            if isinstance(c, UniqueConstraint) or (isinstance(c, ForeignKeyConstraint) and c.name):
                assert str(c.name).startswith(PREFIX), (t.name, c.name)
        for ix in t.indexes:
            assert ix.name.startswith("ix_" + PREFIX), (t.name, ix.name)
        for fk in t.foreign_keys:
            assert fk.target_fullname.startswith(PREFIX), (t.name, fk.target_fullname)


def _run(code: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", textwrap.dedent(code)],
                          capture_output=True, text=True, env=os.environ.copy(),
                          timeout=120)


def test_a_store_user_still_gets_exactly_fifteen_tables():
    """The bitmap engine is opt-in: only `zanzibar.store.bitmap` imports it, and nothing imports
    that, so `create_all` in an application that never does makes no `zanzibar_bm_*` table."""
    r = _run("""
        from sqlmodel import SQLModel
        import zanzibar, zanzibar.graphindex, zanzibar.setengine, zanzibar.store
        names = sorted(SQLModel.metadata.tables)
        print(len(names), names)
        """)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("15 ") and "zanzibar_bm_" not in r.stdout, r.stdout


@pytest.mark.parametrize("table", ["zanzibar_node_v2", "zanzibar_store_v2", "zanzibar_tuple_log"])
def test_a_consumer_table_declared_first_makes_our_import_fail_loudly(table):
    """The direction that USED to merge silently: consumer first, library second.
    Without `extend_existing` SQLAlchemy refuses the second declaration."""
    r = _run(f"""
        from sqlmodel import SQLModel, Field
        class Mine(SQLModel, table=True):
            __tablename__ = {table!r}
            id: int | None = Field(default=None, primary_key=True)
            label: str
        try:
            import zanzibar.graphindex, zanzibar.store
        except Exception as e:
            print("RAISED", type(e).__name__)
        else:
            print("MERGED", [c.name for c in SQLModel.metadata.tables[{table!r}].columns])
        """)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "RAISED InvalidRequestError", r.stdout + r.stderr


def test_a_consumer_table_with_a_generic_name_is_left_alone():
    """The common case: the consumer has a `node` table. It must keep exactly its own
    columns, and both tables must coexist."""
    r = _run("""
        from sqlmodel import SQLModel, Field
        class Node(SQLModel, table=True):
            __tablename__ = "node"
            id: int | None = Field(default=None, primary_key=True)
            label: str
        import zanzibar.graphindex
        print(sorted(c.name for c in SQLModel.metadata.tables["node"].columns))
        print("zanzibar_node_v2" in SQLModel.metadata.tables)
        """)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split("\n")[:2] == ["['id', 'label']", "True"], r.stdout
