"""TK-353: every key to the node table is served by an index.

When a node is deleted the database looks for rows that still name it, and PostgreSQL makes no
index for a foreign key. Plan and measurements: docs/tk353-edge-foreign-keys-2026-12-25.md. The
tests that need a real PostgreSQL (no scan) are in tests/test_postgres_ha.py, section TK-353.
"""
from __future__ import annotations

from sqlalchemy import ForeignKeyConstraint
from sqlmodel import SQLModel, UniqueConstraint

import zanzibar.graphindex.models  # noqa: F401 - registers the tables


def test_every_key_to_the_node_table_is_served_by_an_index():
    """For each foreign key to ``zanzibar_node_v2`` some index of the referring table starts with
    exactly its columns, so no deletion of a node can cost a scan. Derived from the models: a new
    table that names nodes is covered by itself.

    Sabotage: ``index=True`` off
    ``Residue.object_node_id``: ``AssertionError: no index serves [('zanzibar_residue_v2',
    ['object_node_id'])]``, ``1 failed``."""
    seen, bare = 0, []
    for t in SQLModel.metadata.tables.values():
        led = [[c.name for c in ix.columns] for ix in t.indexes]
        led += [[c.name for c in u.columns] for u in t.constraints if isinstance(u, UniqueConstraint)]
        for fk in t.constraints:
            if isinstance(fk, ForeignKeyConstraint) and fk.referred_table.name == 'zanzibar_node_v2':
                seen += 1
                cols = [c.name for c in fk.columns]
                if not any(sorted(ix[:len(cols)]) == sorted(cols) for ix in led):
                    bare.append((t.name, cols))
    assert seen >= 1, seen          # the residue table
    assert not bare, f'no index serves {sorted(bare)}'
