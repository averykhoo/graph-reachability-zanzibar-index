"""The ``residue`` paranoia tier's check at commit: ``check_residue_hygiene``'s clauses over what
one transaction wrote and deleted (``invariants.py::Touched``). It reads; it writes nothing."""
# TK-389; what it does not see: docs/tk389-scoped-residue-check-2026-12-27.md.
from __future__ import annotations

import json
from collections.abc import Iterator
from typing import TYPE_CHECKING

from sqlalchemy import select as sa_select
from sqlmodel import Session

from zanzibar._autoflush import own_autoflush
from . import pairform, pairsets, residuesets
from .core import IDS_PER_STATEMENT, rows_by_id, rows_by_key
from .invariants import (InvariantViolation, Touched, _check_residue_rows, _fail, _NodeFacts,
                         _ResidueFacts)
from .models import Node, Residue, ResidueRef

if TYPE_CHECKING:
    from ..schema import SchemaInfo

_residue = Residue.__table__          # type: ignore[attr-defined]
_ref = ResidueRef.__table__           # type: ignore[attr-defined]
_node = Node.__table__                # type: ignore[attr-defined]


def _chunks(ids: list) -> Iterator[list]:
    for i in range(0, len(ids), IDS_PER_STATEMENT):
        yield ids[i:i + IDS_PER_STATEMENT]


def _residues(session: Session, store_id: str, objects: list) -> list:
    r = _residue.c
    return [row for part in _chunks(objects) for row in session.connection().execute(sa_select(
        r.id, r.object_node_id, r.relation, r.stars, r.neg, r.upos)
        .where(r.store_id == store_id, r.object_node_id.in_(part)))]


def _nodes(session: Session, store_id: str, ids: list) -> dict:
    n = _node.c
    return {row[0]: _NodeFacts(*row) for part in _chunks(ids)
            for row in session.connection().execute(sa_select(
                n.id, n.type, n.name, n.predicate, n.wildcard, n.implicit)
                .where(n.store_id == store_id, n.id.in_(part)))}


@own_autoflush(stages=False)
def check_residue_touched(session: Session, store_id: str, schema_info: 'SchemaInfo | None',
                          touched: Touched) -> None:
    """The residue clauses over what one transaction wrote and deleted, at a cost that goes with
    the write (TK-389).

    It reads the residue rows of the objects written, and of any object the reverse index says
    records a node that was deleted or set implicit; the ``residue_ref`` rows of those objects
    (rows form); and of the two set tables (set form) the bit of each ``(subject or shape,
    object)`` recorded before or after, and each bit the writer was to change. It does NOT see
    damage that was there before in rows the transaction did not touch, a change made past the
    library's write path, or a wrong bit of a subject or shape the write neither recorded nor
    wrote: ``check_residue_hygiene`` and the ``full`` tier do."""
    conn = session.connection()
    sets = conn.execute(pairform.rows_guard(store_id, pairform.minus_one())).first() is not None
    # A deletion that a savepoint took back left its id here, and SQLite may since have given
    # the id to another store's node: only an id that is no node AT ALL is dead.
    dead = sorted(touched.dead - residuesets._existing(session, touched.dead))
    # Only a userset must not be implicit; a bare entity may be, and may be named everywhere.
    implicit = [i for i, n in _nodes(session, store_id, sorted(touched.implicit)).items()
                if n.predicate != '...']
    asked = sorted({*dead, *implicit})
    naming: set[int] = set()
    if asked and sets:
        if dead:
            column = residuesets.BY_SUBJECT.c.subject_id
            left = sorted({i for i, in rows_by_id(session, (column,), column, dead)})
            if left:
                _fail(f'residue sets: rows are kept for the deleted nodes {left[:5]}')
        for named in residuesets.objects_naming(session, store_id, asked).values():
            naming.update(named)
    elif asked:
        for part in _chunks(asked):
            naming.update(conn.execute(sa_select(_ref.c.object_node_id).where(
                _ref.c.store_id == store_id, _ref.c.subject_node_id.in_(part))).scalars())
    objects = sorted({o for o, _ in touched.objects} | naming | set(dead))

    rows = [_ResidueFacts(*r) for r in _residues(session, store_id, objects)]
    refs: dict[int, set[int]] = {}
    for part in _chunks(objects):
        for o, s in conn.execute(sa_select(_ref.c.object_node_id, _ref.c.subject_node_id).where(
                _ref.c.store_id == store_id, _ref.c.object_node_id.in_(part))):
            refs.setdefault(o, set()).add(s)
    if sets and refs:
        _fail('zanzibar_residue_ref_v2 holds rows of a store that keeps sets')

    said = {r.object_node_id: (json.loads(r.stars), json.loads(r.neg), json.loads(r.upos))
            for r in rows}
    wanted = set(objects)
    for _stars, neg, upos in said.values():
        wanted.update(neg, upos)
    _check_residue_rows(
        rows, _nodes(session, store_id, sorted(wanted)).get,
        derived_families=None if schema_info is None else schema_info.derived_families,
        subject_shapes=None if schema_info is None else schema_info.subject_wildcard_shapes,
        residue_refs=None if sets else refs)
    if sets:
        _check_touched_sets(session, store_id, touched,
                            () if schema_info is None else schema_info.subject_wildcard_shapes)


def _held(session: Session, table, names, bodies, keys) -> dict:
    """The stored rows of these keys of a set table, decoded."""
    columns = tuple(table.c[n] for n in names)
    ordered = sorted(keys)
    out = {}
    for i in range(0, len(ordered), pairsets.ROWS_PER_BATCH):
        for row in rows_by_key(session, (*columns, *(table.c[n] for n in bodies)), columns,
                               ordered[i:i + pairsets.ROWS_PER_BATCH]):
            key = tuple(row[:len(names)])
            try:
                masks = [residuesets.decode(b) for b in row[len(names):]]
            except InvariantViolation as exc:
                _fail(f'{table.name.removeprefix("zanzibar_")} row {key}: {exc}')
            if not any(masks):
                _fail(f'an empty {table.name.removeprefix("zanzibar_")} row {key}')
            out[key] = masks
    return out


def _others_unmoved(written: dict, got: dict, what: str) -> None:
    """No bit of a written row moved but those the writer was to change: the rest belongs to
    objects this transaction has nothing to do with, so nothing else here looks at it."""
    for key, (mask, was) in written.items():
        now = got.get(key, ())
        for side in range(max(len(now), len(was))):
            before = residuesets.decode(was[side]) if was else 0
            moved = ((now[side] if now else 0) ^ before) & ~mask
            if moved:
                _fail(f'residue sets: {what} row {key}: a write changed objects '
                      f'{list(residuesets.ids_of(key[-1], moved))[:5]}, which it was not to')


def _wrong(stored: bool, o: int) -> str:
    """One wrong bit, in the words of the whole check."""
    return f'lacks objects {[] if stored else [o]} and has too many {[o] if stored else []}'


def _check_touched_sets(session: Session, store_id: str, touched: Touched, declared) -> None:
    """Each stored bit the transaction had to do with says what the residue rows say: set exactly
    when the object is a node of the row's family whose residue holds it. A written object is
    looked up under every ``declared`` star shape: there are few, and a star bit left behind
    grants to everyone."""
    bits = pairsets.LAYOUT.out_bits
    # row key -> the objects to look at in it
    subjects: dict[tuple, set[int]] = {}
    stars: dict[tuple, set[int]] = {}
    # What the writer said, and what is STORED under the node's own family: a row that came out
    # other than the writer meant, or a wrong family, shows only there.
    asked = list(touched.objects.items())
    by_object: dict[int, tuple[set, set]] = {}
    for (o, _family), (who, shapes) in asked:
        every = by_object.setdefault(o, (set(), set()))
        every[0].update(who)
        every[1].update(shapes)
    for _row, o, _relation, st, neg, upos in _residues(session, store_id, sorted(by_object)):
        by_object[o][0].update(json.loads(neg), json.loads(upos))
        by_object[o][1].update(tuple(x) for x in json.loads(st))
    asked += [((i, (n.type, n.predicate)), by_object[i])
              for i, n in _nodes(session, store_id, sorted(by_object)).items()]
    for (o, family), (who, shapes) in asked:
        if family is None:
            continue
        for s in who:
            subjects.setdefault((s, *family, o >> bits), set()).add(o)
        for shape in {*shapes, *declared}:
            stars.setdefault((store_id, *shape, *family, o >> bits), set()).add(o)
    for written, into in ((touched.by_subject, subjects), (touched.stars, stars)):
        for key, (mask, _was) in written.items():
            into.setdefault(key, set()).update(residuesets.ids_of(key[-1], mask))
    # SQLite gives the ids of a rolled back savepoint out again, to any store: what such a write
    # noted may name another store's subject or object by now, which is not ours to judge.
    ids = {k[0] for k in subjects} | {o for f in (*subjects.values(), *stars.values()) for o in f}
    other = ids - set(residuesets._not_foreign(session, store_id, ids))
    subjects = {k: found - other for k, found in subjects.items() if k[0] not in other}
    stars = {k: found - other for k, found in stars.items()}
    looked = sorted({o for found in (*subjects.values(), *stars.values()) for o in found})
    said = {r[1]: ({tuple(x) for x in json.loads(r[3])}, set(json.loads(r[4])),
                   set(json.loads(r[5]))) for r in _residues(session, store_id, looked)}
    by_id = _nodes(session, store_id, looked)
    nothing: tuple = (set(), set(), set())

    def recorded(o: int, family: tuple) -> tuple:
        n = by_id.get(o)
        return said.get(o, nothing) if n and (n.type, n.predicate) == family else nothing

    got = _held(session, residuesets.BY_SUBJECT, residuesets._SUBJECT_KEY, ('neg', 'upos'),
                subjects)
    _others_unmoved({k: v for k, v in touched.by_subject.items() if k[0] not in other},
                    got, 'residue_by_subject')
    for key, found in subjects.items():
        s, type_, predicate, _chunk = key
        masks = got.get(key, (0, 0))
        for o in sorted(found):
            r, bit = recorded(o, (type_, predicate)), o & ((1 << bits) - 1)
            for side, name in enumerate(('neg', 'upos')):
                stored = bool(masks[side] >> bit & 1)
                if stored != (s in r[side + 1]):
                    _fail(f'residue sets: {name} of subject {s} ({type_}#{predicate}) '
                          f'{_wrong(stored, o)}')
    got = _held(session, residuesets.STAR, residuesets._STAR_KEY, ('body',), stars)
    _others_unmoved(touched.stars, got, 'residue_star')
    for key, found in stars.items():
        _store, s_type, s_predicate, type_, predicate, _chunk = key
        mask = got.get(key, (0,))[0]
        for o in sorted(found):
            want = (s_type, s_predicate) in recorded(o, (type_, predicate))[0]
            stored = bool(mask >> (o & ((1 << bits) - 1)) & 1)
            if stored != want:
                shape = (s_type, s_predicate, type_, predicate)
                _fail(f'residue sets: the star set {shape} {_wrong(stored, o)}')
