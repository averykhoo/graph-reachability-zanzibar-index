"""Which form a graph index store's pairs are in, and how a read and a write know it.

A store whose pairs are compressed sets (``pairsets.py``) carries ``SETS_FORM`` in the
description of its ``zanzibar_store_v2`` row; any other store keeps a row for each pair. Every
store that holds no node gets the mark at its first write or build (``adopt_sets``), so a store
is never marked over rows it already holds. A reader
only GUESSES the form: every statement on pairs looks at that row in the same statement and
raises ``_OtherForm`` when the guess is wrong, so no answer is read from the other form's empty
tables. A write goes by the mark it read with the store lock (``pairwrites.py``).
"""
# TK-369 (row G5 of docs/tk334-breakdown-2026-12-26.md); why the mark is where it is:
# docs/tk369-pair-reads-2026-12-26.md. All of this goes when the set form is the only one
# (row G9): the mark, the guess and the refusal. Sets as the default: TK-372 step S9,
# docs/tk372-cut-over-plan-2026-12-27.md.
from __future__ import annotations

from typing import Any, cast

from sqlalchemy import CursorResult, literal_column, select, update
from sqlmodel import Session

from .invariants import InvariantViolation
from .models import IndexStore, Node

#: ``IndexStore.description`` of a store whose pairs are in the set form.
SETS_FORM = 'zanzibar:pairs=sets2'
#: The mark of the set form before the residues had sets of their own (TK-382): such a store has
#: ``zanzibar_residue_ref_v2`` rows and empty residue set tables. No release made one. A statement on
#: rows finds it (``marked``) and one on sets does not, so no read of either kind answers.
OLD_SETS_FORM = 'zanzibar:pairs=sets'
#: The mark that keeps a store on rows although sets are the default. Only tests and benchmarks
#: write it (``start_in_rows_form``), and it goes with the rows form.
ROWS_FORM = 'zanzibar:pairs=rows'
#: With a store id, the key of ``Session.info`` that moves when this session changes that
#: store's form. Per store: the first write of a new store must not disturb another's open call.
FORM_EPOCH = 'zanzibar.pair_form_epoch'
_STORE: Any = IndexStore.__table__        # type: ignore[attr-defined]


class _OtherForm(Exception):
    """The store is not in the form the statement was made for."""


def marked(store_id: Any) -> tuple:
    """The conditions on ``zanzibar_store_v2`` that find the row of a store in the set form, the
    old one included."""
    return (_STORE.c.id == store_id, _STORE.c.description.in_((SETS_FORM, OLD_SETS_FORM)))


def marked_sets(store_id: Any) -> tuple:
    """``marked`` for a statement that reads the sets: the old set form is not found, so such a
    statement does not answer for it."""
    return (_STORE.c.id == store_id, _STORE.c.description == SETS_FORM)


def is_sets(store_id: str, description: str | None) -> bool:
    """Whether the mark on a store's row says the set form; the old set form is refused."""
    if description == OLD_SETS_FORM:
        raise InvariantViolation(
            f'store {store_id!r} keeps its pairs as sets and its residues as rows, a form this '
            f'version does not read; rebuild_index rebuilds the index')
    return description == SETS_FORM


def form_epoch(session: Session, store_id: str) -> int:
    return session.info.get((FORM_EPOCH, store_id), 0)


def _moved(session: Session, store_id: str) -> None:
    session.info[FORM_EPOCH, store_id] = form_epoch(session, store_id) + 1


def rows_guard(store_id: Any, *columns: Any) -> Any:
    """A branch for a statement on rows: one row of ``columns`` when the store is in the set
    form, none otherwise."""
    return select(*columns).select_from(_STORE).where(*marked(store_id))


def minus_one() -> Any:
    """What ``rows_guard`` puts where a statement has an id: no node has it."""
    return literal_column('-1')


def set_form(session: Session, store_id: str, *, sets: bool) -> None:
    """Record the form of a store's pairs on its row, which must exist. Rows are recorded as
    ``ROWS_FORM``: an empty store without a mark would take sets again."""
    query = update(_STORE).values(description=SETS_FORM if sets else ROWS_FORM)
    query = query.where(_STORE.c.id == store_id)
    if cast(CursorResult, session.execute(query)).rowcount != 1:
        raise InvariantViolation(f'store {store_id!r} has no row to record the pair form on')
    _moved(session, store_id)


def _holds_a_node(session: Session, store_id: str) -> bool:
    nodes = select(Node.__table__.c.id).where(      # type: ignore[attr-defined]
        Node.__table__.c.store_id == store_id).limit(1)   # type: ignore[attr-defined]
    return session.execute(nodes).first() is not None


def adopt_sets(session: Session, store_id: str, description: str | None) -> bool:
    """Whether the store whose row says ``description`` keeps sets, after marking it so when it
    has no mark and holds no node. The caller holds the store's write lock (on SQLite, the
    database's). Without a row (``None``) nothing can be marked: ``False``."""
    if description is None or description == ROWS_FORM:
        return False
    if is_sets(store_id, description):
        return True
    if _holds_a_node(session, store_id):
        return False        # its rows are read as rows until ``rebuild_index``
    set_form(session, store_id, sets=True)
    return True


def forget_old_form(session: Session, store_id: str) -> None:
    """Take the mark ``OLD_SETS_FORM`` off a store that is about to be emptied and rebuilt."""
    query = update(_STORE).values(description='').where(
        _STORE.c.id == store_id, _STORE.c.description == OLD_SETS_FORM)
    if cast(CursorResult, session.execute(query)).rowcount:
        _moved(session, store_id)


def start_in_set_form(session: Session, store_id: str) -> None:
    """Mark a store that holds no node as keeping its pairs as compressed sets, in the
    caller's transaction. An empty store takes sets by itself; this is for the tests and the
    benchmarks, which want the form recorded before the first write."""
    _start(session, store_id, sets=True)


def start_in_rows_form(session: Session, store_id: str) -> None:
    """Mark a store that holds no node as keeping a row for each pair, in the caller's
    transaction. For the tests and the benchmarks; no public call does it."""
    _start(session, store_id, sets=False)


def _start(session: Session, store_id: str, *, sets: bool) -> None:
    was = session.execute(select(_STORE.c.description).where(_STORE.c.id == store_id)).scalar()
    set_form(session, store_id, sets=sets)        # first: it takes the row's write lock
    if _holds_a_node(session, store_id):
        session.execute(update(_STORE).values(description=was).where(_STORE.c.id == store_id))
        raise InvariantViolation(f'store {store_id!r} has nodes: only an empty index can '
                                 f'start in the {"set" if sets else "rows"} form')
