"""SQLAlchemy sees the join of ``core.py::reached_names``: no cartesian-product warning on
PostgreSQL, where a user of the library would see it (TK-349).

Its check looks for a condition between every two tables of a ``SELECT``. Inside a ``LATERAL``
subquery it files the comparisons under the enclosing statement, so a join written in ``where``
is missed; a join written as ``a.join(b, ...)`` is seen. The first test needs no server: it
compiles the PostgreSQL form of the statement. The second runs the call on the test's database,
which warns only when that is PostgreSQL (``ZANZIBAR_TEST_DSN``).

SABOTAGE 2026-12-26, the join of ``reached_names`` written in ``where`` again; on PostgreSQL both
red, on SQLite the first:

    ..._has_no_unjoined_table: AssertionError: Left contains one more item: 'SELECT statement
        has a cartesian product between FROM element(s) "zanzibar_edge" and FROM element
        "zanzibar_node".  Apply join condition(s) between each element to resolve.'
    ..._gives_the_rows (PostgreSQL): sqlalchemy.exc.SAWarning, the same text
"""

import warnings

from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SAWarning
from sqlalchemy.sql import compiler

from tests.cascade_world import World, bare, engine_for
from zanzibar.graphindex import core

PAGES = '''model
  schema 1.1
type user
type page
  relations
    define view: [user]
'''


class _Compiled(Exception):
    """Carries the statement out of ``rows_by_id``."""


def test_the_postgresql_form_of_reached_names_has_no_unjoined_table(monkeypatch):
    class Server:
        def connection(self):
            return self

        def execute(self, statement):
            raise _Compiled(statement)
    monkeypatch.setattr(core, 'is_sqlite', lambda session: False)
    try:
        core.reached_names(Server(), 'g', [1], 'page', 'view')
    except _Compiled as got:
        statement = got.args[0]
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter('always')
        sql = str(statement.compile(dialect=postgresql.dialect(), linting=compiler.WARN_LINTING
                                    | compiler.COLLECT_CARTESIAN_PRODUCTS))
    assert 'LATERAL' in sql and 'zanzibar_node_v2' in sql, sql     # the form that warned
    assert [str(w.message) for w in seen] == []


def test_reached_names_runs_without_a_warning_and_gives_the_rows(tmp_path):
    w = World(engine_for(tmp_path), PAGES, rows=True)      # it reads edge rows
    try:
        w.run(('add', bare('a', 'view', 'page:p0')), ('add', bare('a', 'view', 'page:p1')),
              ('add', bare('b', 'view', 'page:p2')))
        a = w.widx.idx.node('...', 'user', 'a', create_if_missing=False).id
        with warnings.catch_warnings():
            warnings.simplefilter('error', SAWarning)
            rows = core.reached_names(w.session, w.store_id, [a], 'page', 'view')
        assert sorted((source, name) for source, _, name in rows) == [(a, 'p0'), (a, 'p1')]
    finally:
        w.close()
