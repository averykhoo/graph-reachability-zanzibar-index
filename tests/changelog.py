"""The change log setting of the test suite.

The library ships with the log off. The tests run with it on (DEC-49): inside
``change_log_on()`` every new store row has the setting on and every ``create_all`` of
``SQLModel.metadata`` makes the log table. ``tests/conftest.py`` enters it for each module;
a module that sets ``CHANGE_LOG = False`` sees what a user sees. A child process always
does: it loads no conftest.
"""
from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import DefaultClause, event, inspect, true
from sqlmodel import SQLModel, create_engine

from zanzibar.graphindex import IndexStore, change_log_metadata

_column = IndexStore.__table__.c.change_log          # type: ignore[attr-defined]
_SHIPPED = _column.server_default


def _create(_target, connection, **_kw) -> None:
    change_log_metadata.create_all(connection)


def _drop(_target, connection, **_kw) -> None:
    change_log_metadata.drop_all(connection)


_LISTENERS = (('after_create', _create), ('after_drop', _drop))


def _set(on: bool) -> None:
    _column.server_default = DefaultClause(true()) if on else _SHIPPED
    for name, fn in _LISTENERS:
        if event.contains(SQLModel.metadata, name, fn) != on:
            (event.listen if on else event.remove)(SQLModel.metadata, name, fn)


def is_on() -> bool:
    return _column.server_default is not _SHIPPED


@contextmanager
def change_log(on: bool):
    """New databases and stores have the log on, or as shipped, until the block ends."""
    before = is_on()
    _set(on)
    try:
        yield
    finally:
        _set(before)


def fresh_database_has_log() -> bool:
    """Whether ``create_all`` makes the log table now."""
    engine = create_engine('sqlite://')
    try:
        SQLModel.metadata.create_all(engine)
        return inspect(engine).has_table('zanzibar_delta_outbox_v2')
    finally:
        engine.dispose()
