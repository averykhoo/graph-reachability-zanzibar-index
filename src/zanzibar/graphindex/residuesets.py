"""The reverse index over the residues of a store that keeps its pairs as compressed sets, in
two tables that stand in for ``zanzibar_residue_ref_v2``.

``zanzibar_residue_by_subject_v2`` says which objects record a subject in ``neg`` and in ``upos``,
``zanzibar_residue_star_v2`` which objects have a subject shape among their ``stars``. Both hold
object ids as bits of a chunk, as ``zanzibar_reach_out_v2`` does, so "what can X see" is set
algebra: ``(reach | upos | (star - neg)) & family``. The invariant: in every committed state they
say exactly what the store's ``zanzibar_residue_v2`` rows say (``pairaudit.py`` checks it). Whoever
writes a residue row of such a store writes them in the same transaction, under the store lock.
"""
# TK-382 (part 2 of TK-379): docs/tk382-ref-sets-2026-12-27.md.
from __future__ import annotations

import functools
import itertools
import operator
from collections.abc import Collection, Iterable, Iterator, Sequence
from typing import Any

from pyroaring import BitMap
from sqlalchemy import select as sa_select
from sqlmodel import Session

from . import core, pairsets        # modules, not names: ``core.py`` imports this one on its way
from .invariants import InvariantViolation
from .models import Node, ResidueBySubject, ResidueStar

_NODE: Any = Node.__table__                       # type: ignore[attr-defined]
BY_SUBJECT: Any = ResidueBySubject.__table__      # type: ignore[attr-defined]
STAR: Any = ResidueStar.__table__                 # type: ignore[attr-defined]

_SUBJECT_KEY = ('subject_id', 'type', 'predicate', 'chunk')
_STAR_KEY = ('store_id', 'star_type', 'star_predicate', 'type', 'predicate', 'chunk')

#: What a residue records: ``(stars, neg, upos)``, ``stars`` as ``(type, predicate)`` shapes.
Residual = tuple[Collection[tuple[str, str]], Collection[int], Collection[int]]
NOTHING: Residual = ((), (), ())
#: Rows of a set table that a write changed: key -> (bits to change, the bodies held before).
Written = dict[tuple, tuple[int, tuple[bytes, ...]]]


def masks(ids: Iterable[int]) -> Iterator[tuple[int, int]]:
    """``(chunk, bits)`` of a set of object ids, by chunk."""
    bits = pairsets.LAYOUT.out_bits
    low = (1 << bits) - 1
    for chunk, part in itertools.groupby(sorted(ids), lambda i: i >> bits):
        buf = bytearray((low >> 3) + 1)
        for i in part:
            buf[(i & low) >> 3] |= 1 << (i & 7)
        yield chunk, int.from_bytes(buf, 'little')


def _encode(mask: int) -> bytes:
    return pairsets.encode_bits(mask, pairsets.LAYOUT)     # not the default: tests change it


def decode(body: bytes) -> int:
    return pairsets.decode_bits(body, pairsets.LAYOUT)


def ids_of(chunk: int, mask: int) -> Iterator[int]:
    base = chunk << pairsets.LAYOUT.out_bits
    return (base + i for i in pairsets.bits_of(mask))


class Collected:
    """The sets of many residues, held as sets of object ids: what a build writes and what the
    audit compares. Memory goes with the recordings, not with a Python object for each."""

    def __init__(self) -> None:
        #: ``(subject, type, predicate)`` -> (objects with it in ``neg``, ... in ``upos``)
        self.subjects: dict[tuple[int, str, str], tuple[BitMap, BitMap]] = {}
        #: ``(star type, star predicate, type, predicate)`` -> objects
        self.stars: dict[tuple[str, str, str, str], BitMap] = {}

    def of_subject(self, subject_id: int, type: str, predicate: str) -> tuple[BitMap, BitMap]:
        found = self.subjects.get((subject_id, type, predicate))
        if found is None:
            found = self.subjects[subject_id, type, predicate] = (BitMap(), BitMap())
        return found

    def add(self, object_id: int, type: str, predicate: str, residue: Residual) -> None:
        stars, neg, upos = residue
        for s_type, s_predicate in stars:
            self.stars.setdefault((s_type, s_predicate, type, predicate),
                                  BitMap()).add(object_id)
        for side, ids in enumerate((neg, upos)):
            for s in ids:
                self.of_subject(s, type, predicate)[side].add(object_id)

    def subject_rows(self) -> Iterator[tuple]:
        """Rows of ``BY_SUBJECT``, in the order of its key."""
        for key in sorted(self.subjects):
            neg, upos = (dict(masks(x)) for x in self.subjects[key])
            for chunk in sorted(neg.keys() | upos.keys()):
                yield (*key, chunk, _encode(neg.get(chunk, 0)), _encode(upos.get(chunk, 0)))

    def star_rows(self, store_id: str) -> Iterator[tuple]:
        for key in sorted(self.stars):
            for chunk, mask in masks(self.stars[key]):
                yield (store_id, *key, chunk, _encode(mask))

    def write(self, session: Session, store_id: str) -> None:
        """Into the two tables, which hold nothing of this store yet."""
        core.load_rows(session, BY_SUBJECT, (*_SUBJECT_KEY, 'neg', 'upos'), self.subject_rows())
        core.load_rows(session, STAR, (*_STAR_KEY, 'body'), self.star_rows(store_id))


def apply(session: Session, store_id: str,
          changes: Iterable[tuple[int, str, str, Residual, Residual]]
          ) -> tuple[Written, Written]:
    """Change the sets for residues that changed: ``(object id, type, predicate, what the
    database held, what it is to hold)``. Only the rows of a subject or a shape that a residue
    gained or lost are read and written. Under the store lock. Returns, for each row of the two
    tables that it wrote, the bits it was to change and what the row held before, so that
    ``residuecheck.py`` can check those bits and that no other bit moved."""
    # key of a row -> [neg bits to set, neg to clear, upos to set, upos to clear]
    subjects: dict[tuple, list[int]] = {}
    stars: dict[tuple, list[int]] = {}
    layout = pairsets.LAYOUT
    for object_id, type_, predicate, old, new in changes:
        chunk, bit = object_id >> layout.out_bits, 1 << (object_id & (1 << layout.out_bits) - 1)
        for side, at in ((1, 0), (2, 2)):
            was, now = set(old[side]), set(new[side])
            for s in was ^ now:
                row = subjects.setdefault((s, type_, predicate, chunk), [0, 0, 0, 0])
                row[at + (s not in now)] |= bit
        was_stars, now_stars = set(old[0]), set(new[0])
        for shape in was_stars ^ now_stars:
            row = stars.setdefault((store_id, *shape, type_, predicate, chunk), [0, 0])
            row[shape not in now_stars] |= bit
    held = (_change(session, BY_SUBJECT, _SUBJECT_KEY, ('neg', 'upos'), subjects),
            _change(session, STAR, _STAR_KEY, ('body',), stars))
    return tuple({k: (functools.reduce(operator.or_, v), was.get(k, ())) for k, v in rows.items()}
                 for rows, was in zip((subjects, stars), held, strict=True))    # type: ignore[return-value]


def _change(session: Session, table: Any, names: Sequence[str], bodies: Sequence[str],
            changes: dict[tuple, list[int]]) -> dict[tuple, tuple[bytes, ...]]:
    """Returns the bodies that the rows held before; a row that was not there is left out."""
    before: dict[tuple, tuple[bytes, ...]] = {}
    key = tuple(table.c[n] for n in names)
    for batch in itertools.batched(sorted(changes), pairsets.ROWS_PER_BATCH, strict=False):
        old = {tuple(row[:len(names)]): row[len(names):] for row in core.rows_by_key(
            session, (*key, *(table.c[n] for n in bodies)), key, batch)}
        before.update((k, tuple(bytes(b) for b in bodies_)) for k, bodies_ in old.items())
        kept, gone = [], []
        for k in batch:
            was = ([decode(b) for b in old[k]] if k in old
                   else [0] * len(bodies))
            bits = changes[k]
            now = [was[i] & ~bits[2 * i + 1] | bits[2 * i] for i in range(len(bodies))]
            if any(now):
                kept.append((*k, *(_encode(m) for m in now)))
            else:
                gone.append(k)
        core.upsert_rows(session, table, (*names, *bodies), names, kept)
        core.delete_by_key(session, table, names, gone)
    return before


# --------------------------------------------------------------------------- #
# What the write path asks before it lets go of a node
# --------------------------------------------------------------------------- #

def _not_foreign(session: Session, store_id: str, ids: Iterable[int]) -> list[int]:
    """The ids that are not another store's nodes. An id whose node is GONE stays: the cascade
    asks who names a dead subject (TK-382)."""
    ids = set(ids)
    return sorted(ids - {i for i, store in core.rows_by_id(
        session, (_NODE.c.id, _NODE.c.store_id), _NODE.c.id, sorted(ids)) if store != store_id})


def _existing(session: Session, ids: Iterable[int]) -> set[int]:
    return {i for i, in core.rows_by_id(session, (_NODE.c.id,), _NODE.c.id, sorted(ids))}


def objects_naming(session: Session, store_id: str, subject_ids: Iterable[int]
                   ) -> dict[int, BitMap]:
    """``{subject: ids of the objects whose residue names it}``, of the subjects named at all.
    Subjects and objects may be gone. The rows by subject say no store; a node id is never used
    again in a database, so the rows of a gone id are those its own store left, and the caller
    keeps the objects of its store."""
    out: dict[int, BitMap] = {}
    for s, chunk, neg, upos in core.rows_by_id(
            session, (BY_SUBJECT.c.subject_id, BY_SUBJECT.c.chunk, BY_SUBJECT.c.neg,
                      BY_SUBJECT.c.upos), BY_SUBJECT.c.subject_id,
            _not_foreign(session, store_id, subject_ids)):
        mask = decode(neg) | decode(upos)
        out.setdefault(s, BitMap()).update(ids_of(chunk, mask))
    return out


def _first_named(session: Session, store_id: str, ids: Sequence[int]) -> dict[int, int]:
    """``{subject: one object that names it}``, by one row of each subject: a group can have
    hundreds of rows, and one is nearly always enough."""
    def first(column: Any) -> Any:
        return (sa_select(column).where(BY_SUBJECT.c.subject_id == _NODE.c.id)
                .order_by(BY_SUBJECT.c.type, BY_SUBJECT.c.predicate, BY_SUBJECT.c.chunk)
                .limit(1).correlate(_NODE).scalar_subquery())
    out = {}
    for i, store, chunk, neg, upos in core.rows_by_id(
            session, (_NODE.c.id, _NODE.c.store_id, first(BY_SUBJECT.c.chunk),
                      first(BY_SUBJECT.c.neg), first(BY_SUBJECT.c.upos)), _NODE.c.id, ids):
        if store == store_id and chunk is not None:
            mask = decode(neg) | decode(upos)
            if not mask:
                raise InvariantViolation(f'an empty row of zanzibar_residue_by_subject_v2 for {i}')
            out[i] = next(ids_of(chunk, mask))
    return out


def recorders(session: Session, store_id: str, ids: Sequence[int], except_on: Sequence[int]
              ) -> Iterator[tuple[int, int | None, int | None]]:
    """``core.recorders`` of a set store: ``(node id, one object whose residue names it, one
    such object that still exists)``, leaving out the objects ``except_on``. A row for every
    id, as the caller keeps the answers."""
    left_out = BitMap(except_on)
    first = _first_named(session, store_id, sorted(ids))
    alive = _existing(session, {o for o in first.values() if o not in left_out})
    found: dict[int, tuple[int, int | None]] = {
        i: (o, o) for i, o in first.items() if o in alive}
    again = [i for i in first if i not in found]
    if again:                               # its first is left out or gone: read all it has
        for i, named in objects_naming(session, store_id, again).items():
            named -= left_out
            if not named:
                continue
            here = None
            for part in itertools.batched(named, core.IDS_PER_STATEMENT, strict=False):
                there = _existing(session, part)
                if there:
                    here = min(there)
                    break
            found[i] = (named.min(), here)
    for i in ids:
        yield (i, *found.get(i, (None, None)))
