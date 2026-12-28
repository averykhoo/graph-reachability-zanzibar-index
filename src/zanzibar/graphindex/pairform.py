"""Which form a graph index store's pairs are in, and how a read and a write know it.

A store whose pairs are compressed sets (``pairsets.py``) carries ``SETS_FORM`` in the
description of its ``zanzibar_store_v2`` row; any other store keeps a row for each pair. A reader
only GUESSES the form: every statement on pairs looks at that row in the same statement and
raises ``_OtherForm`` when the guess is wrong, so no answer is read from the other form's empty
tables. A write goes by the mark it read with the store lock (``pairwrites.py``).
"""
# TK-369 (row G5 of docs/tk334-breakdown-2026-12-26.md); why the mark is where it is:
# docs/tk369-pair-reads-2026-12-26.md. All of this goes when the set form is the only one
# (row G9): the mark, the guess and the refusal.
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
#: Key of ``Session.info`` that moves when this session changes a store's form.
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


def rows_guard(store_id: Any, *columns: Any) -> Any:
    """A branch for a statement on rows: one row of ``columns`` when the store is in the set
    form, none otherwise."""
    return select(*columns).select_from(_STORE).where(*marked(store_id))


def minus_one() -> Any:
    """What ``rows_guard`` puts where a statement has an id: no node has it."""
    return literal_column('-1')


def set_form(session: Session, store_id: str, *, sets: bool) -> None:
    """Record the form of a store's pairs on its row, which must exist."""
    query = update(_STORE).values(description=SETS_FORM if sets else '')
    query = query.where(*((_STORE.c.id == store_id,) if sets else marked(store_id)))
    if cast(CursorResult, session.execute(query)).rowcount != 1:
        raise InvariantViolation(f'store {store_id!r} has no row to record the pair form on')
    session.info[FORM_EPOCH] = session.info.get(FORM_EPOCH, 0) + 1


def forget_old_form(session: Session, store_id: str) -> None:
    """Take the mark ``OLD_SETS_FORM`` off a store that is about to be emptied and rebuilt."""
    query = update(_STORE).values(description='').where(
        _STORE.c.id == store_id, _STORE.c.description == OLD_SETS_FORM)
    if cast(CursorResult, session.execute(query)).rowcount:
        session.info[FORM_EPOCH] = session.info.get(FORM_EPOCH, 0) + 1


def start_in_set_form(session: Session, store_id: str) -> None:
    """Mark a store that holds no node as keeping its pairs as compressed sets, in the
    caller's transaction. For the tests and the benchmarks; no public call does it."""
    set_form(session, store_id, sets=True)        # first: it takes the row's write lock
    nodes = select(Node.__table__.c.id).where(      # type: ignore[attr-defined]
        Node.__table__.c.store_id == store_id).limit(1)   # type: ignore[attr-defined]
    if session.execute(nodes).first() is not None:
        set_form(session, store_id, sets=False)
        raise InvariantViolation(
            f'store {store_id!r} has nodes: only an empty index can start in the set form')
