"""The canary of the suite's change log setting: in a module that says nothing about it the
log is on (``tests/conftest.py``, ``tests/changelog.py``). If that fixture stops working,
the tests that read the log's rows would still run, and this one says why they fail.
``tests/test_tk404_change_log.py`` is the other side: the shipped default.

Sabotage, seen red: the fixture leaving the log off, ``assert False where False =
has_table('zanzibar_delta_outbox_v2')``.
"""
# TK-404 step 3 (DEC-49: the log is on in our tests).

from sqlalchemy import inspect, select
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex import IndexStore
from zanzibar.graphindex.outbox import drain_deltas
from zanzibar.store import Store


def test_the_suite_runs_with_the_change_log_on():
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    assert inspect(engine).has_table('zanzibar_delta_outbox_v2')
    with Session(engine) as session:
        store = Store(session, 's', schema='''
model
  schema 1.1
type user
type doc
  relations
    define viewer: [user]
''')
        table = IndexStore.__table__                      # type: ignore[attr-defined]
        assert session.connection().execute(select(table.c.change_log)).scalar() is True
        session.commit()
        store.add_tuple('user:a', 'viewer', 'doc:d')
        assert [d.action for d in drain_deltas(session, 's')] == ['ADDED']
    engine.dispose()
