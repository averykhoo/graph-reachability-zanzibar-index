"""TK-353: the edge table's keys to the node table are (store_id, id) pairs that an index serves.
The tables of 0.1.x with their one-column keys are left as they are (TK-372).

When a node is deleted the database looks for rows that still name it. PostgreSQL makes no index for
a foreign key, so on ``subject_id`` alone that look-up read all of ``zanzibar_edge`` per deleted node.
Plan and measurements: docs/tk353-edge-foreign-keys-2026-12-25.md. The tests that need a real
PostgreSQL (no scan) are in tests/test_postgres_ha.py, section TK-353.
"""
from __future__ import annotations

import pytest
from sqlalchemy import ForeignKeyConstraint, event, inspect
from sqlmodel import Session, SQLModel, UniqueConstraint

import zanzibar.graphindex.models as gi_models
from tests.dbengine import shared_engine


def edge_keys(bind) -> set[tuple[str, ...]]:
    """The columns of each foreign key from the edge table to the node table, as the database has them."""
    return {tuple(fk['constrained_columns']) for fk in inspect(bind).get_foreign_keys('zanzibar_edge_v2')
            if fk['referred_table'] == 'zanzibar_node_v2'}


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
            if isinstance(fk, ForeignKeyConstraint) and fk.referred_table.name == 'zanzibar_node_v2':
                seen += 1
                cols = [c.name for c in fk.columns]
                if not any(sorted(ix[:len(cols)]) == sorted(cols) for ix in led):
                    bare.append((t.name, cols))
    assert seen >= 3, seen          # two of the edge table, one of the residue table
    assert not bare, f'no index serves {sorted(bare)}'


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
