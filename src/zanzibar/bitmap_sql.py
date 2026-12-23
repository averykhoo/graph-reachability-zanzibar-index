"""A ``BitmapLookup`` as a SQL condition, for SQLite and PostgreSQL. Nothing to install.

``join_allowed(name_column, result, dialect)`` is the main form. Your rows carry the STRING name
the tuples use, the result carries library ordinals, and the library's own map table connects
the two::

    allowed = join_allowed(Ticket.key, result, session.get_bind())
    session.exec(select(Ticket).where(allowed).order_by(Ticket.created.desc()).limit(50))

``allowed_ids_clause(column, result, dialect)`` is the form for an INTEGER column and a result
that holds your own ids (``BitmapIds``).

Both handle ``covers_all`` and ``excluded``, which a hand-written condition tends to forget. The
ids travel as one bound parameter, so no parameter limit applies and nothing from a tuple is
ever part of the SQL text. A row whose column is NULL is never allowed.

Speed on SQLite. The planner cannot know how many ids a parameter holds, so ``join_allowed``
picks the plan. Up to 20,000 ids it starts from the ids: the cost is that of the ids, whatever
the query (about 5 microseconds each). Above that it walks your rows in the query's own order
and tests each one, so "the newest 50" stops early. ``start_from`` overrides the choice.

Speed on PostgreSQL. It picks the plan by itself, also when you combine the condition with
others (``or_(allowed, Ticket.is_public)``). For a large answer it looks each row up in a hash
table, which it can do only if the ids are sent in the type the column has. That type is read
from your model: a ``bigint`` column must be declared ``BigInteger``, a ``smallint`` one
``SmallInteger``. Declared otherwise the rows are the same, but a large answer is then searched
id by id for every row. PostgreSQL 14 does that for ``excluded`` ids in ``allowed_ids_clause``
too; 15 and later do not.

Run ``ANALYZE`` on a table you have just loaded in bulk. Until PostgreSQL has counted the rows,
it takes the table for a small one, and "the newest 50" can take seconds instead of
milliseconds. ``build_index`` and ``rebuild_index`` run it on the library's own map table.
"""
# Provenance: TK-318, TK-332 (E-plan D12), TK-335 (I-plan 3.6); stage S1 of
# docs/roaring-build-plan-2026-12-23.md.
#
# Why there is NO registered callback (RUN 2026-12-23, SQLite 3.55.0, Python 3.13, file database,
# 1,000,000 string keys, shuffled ordinals, the forms interleaved in random order, one-minute
# load 0.9 to 1.7 (WAL) and 2.0 to 2.4 (DELETE journal) on a shared 4-core machine). Milliseconds,
# min..max: 3 repeats in WAL; 2 in DELETE, which gave the same order throughout.
#   "ids" = from json_each to the map to a name list; "rows" = per row, map then json_each set;
#   "callback" = per row, map then a Python function; "bits" = per row, map then a bound bit string.
#   query (WAL)                             ids in answer  ids         rows        callback    bits
#   newest 50, answer spread evenly         1,000          7..10       31..49      34..58      34..55
#                                           24,000         110..132    9..10       2..2        5..6
#                                           240,000        880..1275   43..74      0..0        18..31
#   newest 50 of a 100-row app filter       1,000          4..7        1..2        0..1        1..1
#                                           24,000         87..98      7..9        0..1        3..4
#                                           240,000        824..1131   44..74      1..1        18..33
#   newest 50, answer is the oldest rows    1,000          4..6        856..1228   1129..1366  846..1321
#                                           24,000         57..80      1108..1236  1261..1344  1219..1276
#                                           240,000        983..1144   1268..1565  912..1067   788..1099
#   count every allowed row                 1,000          5..9        558..861    905..1035   614..978
#                                           24,000         101..113    945..978    1015..1060  982..992
#                                           240,000        1085..1239  1226..1587  717..1065   764..1110
# The callback's gain in the plan's first look came from walking the rows, not from being a
# callback: for the two "newest 50" queries over a spread answer, plain SQL that walks the rows
# takes at most 75 ms where "ids" takes about a second. There the callback saves those 75 ms. On
# long walks it is within a third of plain SQL, and "ids" is as fast as either. It works only on
# the connection that registered it. The bit string saves about 30 ms, for dense ordinals only.
# So: two json_each forms, no callback, no bit string. A second run through the shipped functions,
# with and without ANALYZE and with the same lists as ``excluded``, kept this order.
#
# Why PostgreSQL gets ``= ANY(array)`` and not a join to ``unnest`` (RUN 2026-12-23, PostgreSQL 16,
# default work_mem, 300,000 rows on each side, 240,000 ids, one run each on a busy shared machine,
# load about 4, so orders of magnitude only). Seconds to count ``allowed OR pub``:
#   ordinal column   unnest   = ANY(bigint[])   = ANY(integer[])
#   integer          > 15     > 15              2.7
#   bigint           > 15     2.7               > 15
# OR stops the planner from joining, so it runs the EXISTS once per row, and ``unnest`` is then
# read in full each time. ``= ANY`` of a constant array is hashed, but only when both sides have
# one type: hence ``_array``. Without the OR all forms took 0.7 to 2.5. The integer-column clause
# over ``unnest`` was fine at 240,000 ids and over 15 at 1,000,000, where ``= ANY`` took 1.8.

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import (ARRAY, BigInteger, ColumnElement, Integer, SmallInteger, String, Text,
                        TextClause, TypeCoerce, and_, any_, bindparam, cast, exists, func, not_,
                        select)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import QueryableAttribute
from sqlalchemy.sql.elements import ColumnClause
from sqlalchemy.sql.visitors import iterate
from sqlalchemy.types import TypeDecorator

from zanzibar.bitmap_lookup import BitmapLookup

#: Up to this many ids, SQLite starts from the ids (about 0.1 s at most).
IDS_FIRST_MAX = 20_000

_MAX_SMALLINT = 2**15 - 1       # of a 2-byte column
_MAX_INTEGER = 2**31 - 1        # of a 4-byte column


def join_allowed(name_column: Any, result: BitmapLookup, dialect: Any, *,
                 start_from: str | None = None) -> ColumnElement[bool]:
    """The condition "this row's name is allowed by ``result``", for a string column.

    ``name_column`` is a column of your table that holds names as they appear in tuples
    (``T-1`` for ``ticket:T-1``), compared exactly, case included. For names built from another
    type, pass ``cast(Ticket.id, String)``. ``result`` holds library ordinals (the default id
    source). ``dialect`` is an engine, connection, dialect or the name ``"sqlite"`` /
    ``"postgresql"``. The map table must be in the database the query runs on.

    The condition is false for every row when the map's generation is no longer the result's:
    the ordinals then mean other names. Look up again.

    ``start_from`` (SQLite only) is ``"ids"`` or ``"rows"``; see the module's note on speed.
    """
    if result.scope is None:
        raise ValueError(f'join_allowed needs library ordinals, but this result holds ids of '
                         f'space {result.space!r}: use allowed_ids_clause, or look up again '
                         'without ids=')
    if start_from not in (None, 'ids', 'rows'):
        raise ValueError(f'start_from must be "ids", "rows" or None, not {start_from!r}')
    name = _own_column(name_column, String, 'name_column', 'cast it: cast(column, String)')
    backend = _dialect_name(dialect)
    scope = result.scope
    guard = scope.id_map.generations.alias()
    current = exists().where(guard.c.store_id == scope.store_id,
                             guard.c.generation == _big(scope.generation))
    listed = result.excluded_bitmap() if result.covers_all else result.bitmap()
    entity = scope.id_map.entities.alias()
    of_type = and_(entity.c.store_id == scope.store_id, entity.c.type == scope.entity_type)
    # An explicit collation: on a NOCASE column (SQLite), or one with a nondeterministic collation
    # (PostgreSQL), 't-1' would match the grant on 'T-1'. These two compare bytes, and the
    # ordinary indexes on the caller's column and on the map have them.
    key = name.collate('BINARY' if backend == 'sqlite' else 'default')
    if backend == 'sqlite':
        in_list = entity.c.ordinal.in_(_listed(listed))
        if start_from is None:
            start_from = 'ids' if len(listed) <= IDS_FIRST_MAX else 'rows'
        if start_from == 'ids':
            member: ColumnElement[bool] = key.in_(select(entity.c.name).where(of_type, in_list))
        else:
            member = exists().where(of_type, entity.c.name == key, in_list)
    else:
        member = exists().where(of_type, entity.c.name == key,
                                entity.c.ordinal == any_(_array(listed, entity.c.ordinal)))
    return _allowed(name, member, result.covers_all, current)


def allowed_ids_clause(column: Any, result: BitmapLookup, dialect: Any) -> ColumnElement[bool]:
    """The condition "this row's id is allowed by ``result``", for an integer column.

    ``column`` holds the ids your ``BitmapIds`` resolver returned. A result of library ordinals
    is refused: they change when the store is rebuilt, and this condition could not notice (use
    ``join_allowed``). ``dialect`` is an engine, connection, dialect or the name ``"sqlite"`` /
    ``"postgresql"``.
    """
    if result.space is None:
        raise ValueError('allowed_ids_clause needs your own ids (ids=BitmapIds(...)), but this '
                         'result holds library ordinals: use join_allowed on a name column')
    own = _own_column(column, Integer, 'column', 'use the column that holds your BitmapIds ids')
    backend = _dialect_name(dialect)
    listed = result.excluded_bitmap() if result.covers_all else result.bitmap()
    member = own.in_(_listed(listed)) if backend == 'sqlite' else own == any_(_array(listed, own))
    return _allowed(own, member, result.covers_all)


def _allowed(own: ColumnElement[Any], member: ColumnElement[bool], covers_all: bool,
             *extra: ColumnElement[bool]) -> ColumnElement[bool]:
    """``member`` tests the allowed list, or under ``covers_all`` the excluded one.

    A name the map does not know has no ordinal. ``NOT EXISTS`` over the excluded list lets it
    through, as ``covers_all`` demands; a ``NOT IN`` on an outer-joined ordinal would be NULL
    and lose the row. ``IS NOT NULL`` keeps a NULL key out. It also puts the caller's table in
    the outer FROM, so that the ``EXISTS`` always correlates to it: were it missing there,
    SQLAlchemy would list it inside the ``EXISTS``, which then holds for every row."""
    return and_(own.is_not(None), not_(member) if covers_all else member, *extra)


def _dialect_name(target: Any) -> str:
    """``sqlite`` or ``postgresql`` from a name, a dialect, an engine or a connection."""
    name = target if isinstance(target, str) else getattr(
        getattr(target, 'dialect', target), 'name', None)
    if name not in ('sqlite', 'postgresql'):
        raise ValueError(f'dialect must be "sqlite", "postgresql", or an engine, connection or '
                         f'dialect of one of them, not {target!r}')
    return name


def _big(value: int) -> Any:
    return bindparam('generation', value, type_=BigInteger, unique=True)


def _listed(ids: Any) -> Any:
    """SQLite: a query for the ids, one bound parameter in all."""
    param = bindparam('ids', json.dumps(list(ids)), type_=Text, unique=True)
    return select(func.json_each(param).table_valued('value').c.value)


def _array(ids: Any, own: ColumnElement[Any]) -> Any:
    """PostgreSQL: the ids as one array parameter, in the type of the column it is compared with.

    Ids that do not fit that type are never dropped: the array is then of the next type they do
    fit, which is slower and right even if the column is wider than its declaration says."""
    values = list(ids)
    kind = _plain_type(own.type.dialect_impl(postgresql.dialect()))
    largest = max(values, default=0)
    element: Any = BigInteger
    if isinstance(kind, SmallInteger) and largest <= _MAX_SMALLINT:
        element = SmallInteger
    elif not isinstance(kind, BigInteger) and largest <= _MAX_INTEGER:
        element = Integer
    array: Any = ARRAY(element)
    return cast(bindparam('ids', values, type_=array, unique=True), array)


def _plain_type(kind: Any) -> Any:
    while isinstance(kind, TypeDecorator):
        kind = kind.impl_instance
    return kind


def _own_column(own: Any, wanted: type, what: str, remedy: str) -> ColumnElement[Any]:
    """The caller's column, or a refusal.

    The type matters: SQLite compares an INTEGER column with the text '007' as numbers, so row 7
    would get the grant on name '007'. The table matters too: an unqualified ``name`` inside our
    ``EXISTS`` would mean the map's own column, and every row would be allowed."""
    if isinstance(own, QueryableAttribute):
        own = own.__clause_element__()
    if not isinstance(own, ColumnElement):
        raise TypeError(f'{what} must be a SQLAlchemy column, such as Ticket.key, not {own!r}')
    if not isinstance(_plain_type(own.type), wanted):
        raise TypeError(f'{what} must have a {wanted.__name__} type, not {own.type!r}; {remedy}')
    for part in iterate(own):
        # ``type_coerce`` changes the type in Python only; the database compares as before.
        if isinstance(part, TypeCoerce) and not isinstance(_plain_type(part.clause.type), wanted):
            raise TypeError(f'{what}: type_coerce does not convert {part.clause.type!r} in the '
                            f'database; {remedy}')
        if isinstance(part, TextClause) or (isinstance(part, ColumnClause)
                                            and part.table is None):
            raise ValueError(f'{what} must name its table: use Ticket.key or table.c.key, not '
                             f'the bare {str(part)!r}')
    return own
