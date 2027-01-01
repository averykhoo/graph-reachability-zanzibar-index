"""Checks and lookups on the stored pairs (``pairsets.py``): one statement each on the pairs.
"""
# TK-369 (row G5 of docs/tk334-breakdown-2026-12-26.md); measurements:
# docs/tk369-pair-reads-2026-12-26.md.
from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Collection, Iterator, Sequence
from itertools import compress
from typing import Any

from pyroaring import BitMap
from sqlalchemy import bindparam, text
from sqlmodel import Session

from . import pairsets, residuesets
from .invariants import InvariantViolation
from .models import Node, Residue

#: Ids named by one statement.
IDS_PER_STATEMENT = 900
#: Probes of one statement: under SQLite's 500 branches and, at three each, 999 parameters.
KEYS_PER_STATEMENT = 300
#: An answer of more ids than this may be named by one read of the whole relation.
DENSE_ANSWER = 5000

_NODE_TABLE = str(Node.__tablename__)
_RESIDUE_TABLE = str(Residue.__tablename__)


# --------------------------------------------------------------------------- #
# Statements. Each returns rows whose first column says which branch they are from.
# --------------------------------------------------------------------------- #

def _run(session: Session, store_id: str, sql: str, *, expanding: Sequence[str] = (),
         **values: Any) -> list:
    query = text(sql)
    if expanding:
        query = query.bindparams(*(bindparam(n, expanding=True) for n in expanding))
    return list(session.execute(query, dict(values, store=store_id)).all())


_DIGITS = bytes.maketrans(b'01', b'\x00\x01')


def _ids_of(mask: int, base: int) -> Iterator[int]:
    """``base + i`` for each set bit ``i`` of ``mask``, as ``pairsets.bits_of`` but without a
    Python step for each bit: a read may unpack millions."""
    digits = bin(mask)[:1:-1].encode().translate(_DIGITS)
    return compress(range(base, base + len(digits)), digits)


def _tables() -> tuple[str, str, str, str]:
    return (pairsets._OUT.name, pairsets._IN.name, pairsets._FAMILY.name, pairsets._WHERE.name)


def _own(node_id: str) -> str:
    """That a node belongs to the asking store. The pair tables have no store column, so every
    read by an id asks this in the same statement (TK-369)."""
    return f'exists (select 1 from {_NODE_TABLE} as n where n.id = {node_id} and n.store_id = :store)'


def has(session: Session, store_id: str, pairs: Collection[tuple[int, int]]) -> bool:
    """Whether any of these ``(subject, object)`` pairs is stored. One statement."""
    layout = pairsets.LAYOUT
    out = _tables()[0]
    keys = sorted({(s, o >> layout.out_bits) for s, o in pairs})
    got: dict[tuple[int, int], int] = {}
    for i in range(0, len(keys), KEYS_PER_STATEMENT):
        part = keys[i:i + KEYS_PER_STATEMENT]
        branches = [f'select 0, subject_id, chunk, body from {out} '
                    f'where subject_id = :s{n} and chunk = :c{n} and {_own(f":s{n}")}'
                    for n in range(len(part))]
        values: dict[str, Any] = {f's{n}': s for n, (s, _) in enumerate(part)}
        values.update({f'c{n}': c for n, (_, c) in enumerate(part)})
        rows = _run(session, store_id, ' union all '.join(branches), **values)
        for _, s, c, body in rows:
            got[s, c] = pairsets.decode_bits(body, layout)
    low = (1 << layout.out_bits) - 1
    return any(got.get((s, o >> layout.out_bits), 0) >> (o & low) & 1 for s, o in pairs)


def objects_of(session: Session, store_id: str, subject_id: int) -> list[int]:
    """Every object the subject reaches."""
    layout = pairsets.LAYOUT
    rows = _run(session, store_id,
                f'select 0, chunk, body from {_tables()[0]} where subject_id = :s '
                f'and {_own(":s")}', s=subject_id)
    return [i for _, chunk, body in rows
            for i in _ids_of(pairsets.decode_bits(body, layout), chunk << layout.out_bits)]


def objects_of_each(session: Session, store_id: str, subject_ids: Sequence[int]
                    ) -> dict[int, BitMap]:
    """``objects_of`` for many subjects, in one statement for ``IDS_PER_STATEMENT`` of them;
    every subject asked for has an entry."""
    layout = pairsets.LAYOUT
    out = _tables()[0]
    found: dict[int, BitMap] = {s: BitMap() for s in subject_ids}
    for i in range(0, len(subject_ids), IDS_PER_STATEMENT):
        rows = _run(session, store_id,
                    f'select 0, subject_id, chunk, body from {out} where subject_id in :ids '
                    f'and {_own(out + ".subject_id")}',
                    expanding=('ids',), ids=list(subject_ids[i:i + IDS_PER_STATEMENT]))
        for _, subject_id, chunk, body in rows:
            _add_bits(found[subject_id], chunk, body)
    return found


def _in_rows(session: Session, store_id: str, object_ids: Sequence[int]
             ) -> Iterator[tuple[int, int, pairsets.InRow]]:
    layout = pairsets.LAYOUT
    reach_in = _tables()[1]
    for i in range(0, len(object_ids), IDS_PER_STATEMENT):
        rows = _run(session, store_id,
                    f'select 0, object_id, chunk, body from {reach_in} where object_id in :ids '
                    f'and {_own(reach_in + ".object_id")}',
                    expanding=('ids',), ids=list(object_ids[i:i + IDS_PER_STATEMENT]))
        for _, object_id, chunk, body in rows:
            yield object_id, chunk << layout.in_bits, pairsets.decode_in(body, layout)


def subjects_of(session: Session, store_id: str, object_id: int) -> list[int]:
    """Every subject that reaches the object."""
    return [base + x for _, base, row in _in_rows(session, store_id, [object_id])
            for x in row.members]


def direct_subjects_of(session: Session, store_id: str, object_id: int) -> list[int]:
    """The subjects linked to the object directly."""
    return [base + x for _, base, row in _in_rows(session, store_id, [object_id])
            for x in row.direct]


def direct_count(session: Session, store_id: str, subject_id: int, object_id: int) -> int:
    """The direct count of one pair; 0 when there is no such pair."""
    layout = pairsets.LAYOUT
    rows = _run(session, store_id,
                f'select 0, body from {_tables()[1]} where object_id = :o and chunk = :c '
                f'and {_own(":o")}',
                o=object_id, c=subject_id >> layout.in_bits)
    x = subject_id & (1 << layout.in_bits) - 1
    return pairsets.decode_in(rows[0][1], layout).get(x)[0] if rows else 0


def _family_range() -> str:
    """The family chunks under one row ``i`` of ``reach_in``."""
    return ('f.chunk >= (i.chunk * :in_size) / :out_size '
            'and f.chunk <= (i.chunk * :in_size + :in_size - 1) / :out_size')


def _sizes() -> dict[str, Any]:
    return dict(in_size=1 << pairsets.LAYOUT.in_bits, out_size=1 << pairsets.LAYOUT.out_bits)


def userset_candidates(session: Session, store_id: str, object_ids: Sequence[int]
                       ) -> dict[int, BitMap]:
    """For each object, the ids that reach it and are not concrete bare names: the usersets,
    and whatever no family holds (the wildcard nodes), which the caller looks up."""
    members: dict[int, BitMap] = defaultdict(BitMap)
    for object_id, base, row in _in_rows(session, store_id, object_ids):
        members[object_id] |= BitMap(base + x for x in row.members)
    every = BitMap().union(*members.values())
    bare = BitMap()
    for (_, predicate), ids in families_of(session, store_id, every).items():
        if predicate == '...':
            bare |= ids
    return {o: m - bare for o, m in members.items()}


def _add_bits(into: BitMap, chunk: int, body: bytes) -> None:
    layout = pairsets.LAYOUT
    base, mask = chunk << layout.out_bits, pairsets.decode_bits(body, layout)
    low = mask & -mask
    if mask and not mask & (mask + low):        # one run, as a family's ids mostly are
        into.add_range(base + low.bit_length() - 1, base + mask.bit_length())
    else:
        into.update(_ids_of(mask, base))


def families_of(session: Session, store_id: str, ids: BitMap
                ) -> dict[tuple[str, str], BitMap]:
    """``{(type, predicate): ids}`` of those ``ids`` that are concrete nodes; an id in none is
    a wildcard node or no node. Not a statement on pairs: an id keeps its family for life."""
    out_bits = pairsets.LAYOUT.out_bits
    chunks = sorted({i >> out_bits for i in ids})
    found: dict[tuple[str, str], BitMap] = defaultdict(BitMap)
    query = text(f'select chunk, type, predicate, body from {_tables()[2]} '
                 'where store_id = :store and chunk in :chunks'
                 ).bindparams(bindparam('chunks', expanding=True))
    for i in range(0, len(chunks), IDS_PER_STATEMENT):
        for chunk, type_, predicate, body in session.execute(
                query, dict(store=store_id, chunks=chunks[i:i + IDS_PER_STATEMENT])):
            _add_bits(found[type_, predicate], chunk, body)
    return {k: v & ids for k, v in found.items()}


def of_family(session: Session, store_id: str, ids: BitMap, type_: str, predicate: str
              ) -> BitMap:
    """Those of ``ids`` that are concrete ``(type_, predicate)`` nodes: ``families_of`` for one
    family, reading no other."""
    out_bits = pairsets.LAYOUT.out_bits
    chunks = sorted({i >> out_bits for i in ids})
    found = BitMap()
    query = text(f'select chunk, body from {_tables()[2]} where store_id = :store and '
                 'chunk in :chunks and type = :t and predicate = :p'
                 ).bindparams(bindparam('chunks', expanding=True))
    for i in range(0, len(chunks), IDS_PER_STATEMENT):
        for chunk, body in session.execute(query, dict(
                store=store_id, t=type_, p=predicate, chunks=chunks[i:i + IDS_PER_STATEMENT])):
            _add_bits(found, chunk, body)
    return found & ids


# --------------------------------------------------------------------------- #
# "What can X see" and "who can see Y" of one shape
# --------------------------------------------------------------------------- #

def _ids_where(prefix: str, name: str, star: str | None) -> str:
    """A query for the ids of the concrete node ``:<prefix>n`` and, when ``star`` names a
    variant, the shape's wildcard node. A ``'*'`` name has only the latter."""
    which = [f"(name = :{prefix}n and wildcard = '')"] if name != '*' else []
    if star is not None:
        which.append(f"(name = '*' and wildcard = '{star}')")
    if not which:
        raise InvariantViolation('a star endpoint without its wildcard variant')
    # The names in a list of their own: under the ``or`` alone SQLite reads every node of the type.
    names = ', '.join(([f':{prefix}n'] if name != '*' else []) + (["'*'"] if star else []))
    return (f'select id from {_NODE_TABLE} where store_id = :store and type = :{prefix}t '
            f"and predicate = :{prefix}p and name in ({names}) and ({' or '.join(which)})")


# A typed null: PostgreSQL types a union of bare nulls as text.
_NO_BLOB = 'cast(null as bytea)'


def _family_body(of: str) -> str:
    """The family row of the chunk of row ``of``, whose ``type`` and ``predicate`` are the
    objects'."""
    return (f'(select body from {_tables()[2]} where store_id = :store and chunk = {of}.chunk '
            f'and type = {of}.type and predicate = {of}.predicate)')


def _residue_branches(s_pred: str, sid: str | None, o_type: str | None, relation: str | None,
                      more: str) -> list[str]:
    """The rows of the two residue set tables (``residuesets.py``) that concern the subject, as
    ``(branch, chunk, star or neg body, family body, upos body)`` with ``more`` columns after.
    ``sid`` selects the id of the subject's concrete node, which holds the owner check of the
    table by subject; ``None`` for a ``'*'`` name, which no residue records."""
    def kind(alias: str) -> str:
        return ((f' and {alias}.type = :ot' if o_type is not None else '')
                + (f' and {alias}.predicate = :op' if relation is not None else ''))
    out = [f'select 2, r.chunk, r.body, {_family_body("r")}, {_NO_BLOB}{more} from '
           f'{residuesets.STAR.name} as r where r.store_id = :store and r.star_type = :st and '
           f'r.star_predicate = :sp{kind("r")}']
    if sid is not None:
        upos = _NO_BLOB if s_pred == '...' else 'r.upos'   # ``upos`` holds userset ids alone
        out.append(f'select 3, r.chunk, r.neg, {_family_body("r")}, {upos}{more} from '
                   f'{residuesets.BY_SUBJECT.name} as r where r.subject_id in ({sid})'
                   f'{kind("r")}')
    return out


class _Grants:
    """``upos | (star - neg)``, by chunk, within the families: what the residues give a
    subject. An object is in one family, so one set of each serves them all."""

    def __init__(self) -> None:
        self.star: dict[int, int] = defaultdict(int)
        self.neg: dict[int, int] = defaultdict(int)
        self.upos: dict[int, int] = defaultdict(int)

    def add(self, branch: int, chunk: int, body: bytes, family: bytes | None,
            upos: bytes | None) -> None:
        layout = pairsets.LAYOUT
        there = 0 if family is None else pairsets.decode_bits(family, layout)
        # On a star row the cut removes nothing: its bits are the nodes of this family that
        # have a residue (I6; no residue is on a wildcard node, which no family holds).
        if branch == 2:
            self.star[chunk] |= pairsets.decode_bits(body, layout) & there
        else:
            self.neg[chunk] |= pairsets.decode_bits(body, layout)
            if upos is not None:
                self.upos[chunk] |= pairsets.decode_bits(upos, layout) & there

    def into(self, ids: BitMap) -> None:
        # No id is in both ``neg`` and ``upos`` (I6, ``invariants._check_residue_rows``), so
        # which of the two is taken first makes no difference.
        for chunk in self.star.keys() | self.upos.keys():
            mask = self.upos.get(chunk, 0) | self.star.get(chunk, 0) & ~self.neg.get(chunk, 0)
            if mask:
                ids.update(_ids_of(mask, chunk << pairsets.LAYOUT.out_bits))


def residue_grants(session: Session, store_id: str, subject: tuple[str, str, str]) -> BitMap:
    """The ids of the objects whose residue grants the subject, in ONE statement."""
    s_type, s_pred, s_name = subject
    sid = _ids_where('s', s_name, None) if s_name != '*' else None
    values: dict[str, Any] = dict(st=s_type, sp=s_pred)
    if sid is not None:
        values['sn'] = s_name
    rows = _run(session, store_id, ' union all '.join(
        _residue_branches(s_pred, sid, None, None, '')), **values)
    grants, ids = _Grants(), BitMap()
    for row in rows:
        grants.add(*row)
    grants.into(ids)
    return ids


def forward(session: Session, store_id: str, subject: tuple[str, str, str], star: str | None,
            o_type: str, relation: str, derived: bool) -> tuple[BitMap, bool]:
    """In ONE statement: the ids of the concrete ``(o_type, relation)`` nodes the subject
    reaches or, for a derived relation, a residue grants it, and whether it reaches the shape's
    ``all`` node."""
    layout = pairsets.LAYOUT
    out, _, family, where = _tables()
    s_type, s_pred, s_name = subject
    me = _ids_where('s', s_name, star)
    width = layout.where_chunks
    bits = ','.join(f'({i})' for i in range(width))
    branches = [
        # ``reach_where`` names the chunks; each is then fetched by its whole key.
        f'select 0, c.chunk, (select body from {out} where subject_id = c.s and chunk = c.chunk),'
        f' (select body from {family} where store_id = :store and chunk = c.chunk and type = :ot'
        f' and predicate = :op), {_NO_BLOB} from (select w.subject_id as s, '
        f'w.block * {width} + i.column1 as chunk from {where} as w cross join (values {bits}) as i'
        f' where w.subject_id in ({me}) and w.type = :ot and w.predicate = :op'
        ' and (w.chunks >> i.column1) & 1 = 1) as c',
        f'select 1, n.id, o.body, null, {_NO_BLOB} from {_NODE_TABLE} as n join {out} as o on '
        f'o.chunk = n.id / :out_size and o.subject_id in ({me}) where n.store_id = :store and '
        "n.type = :ot and n.predicate = :op and n.name = '*' and n.wildcard = 'all'"]
    values: dict[str, Any] = dict(st=s_type, sp=s_pred, sn=s_name, ot=o_type, op=relation,
                  out_size=1 << layout.out_bits)
    if derived:
        # The subject's id comes from this statement too: "it has no node", read earlier,
        # would let a star through that now excludes it by that id.
        sid = _ids_where('s', s_name, None) if s_name != '*' else None
        branches += _residue_branches(s_pred, sid, o_type, relation, '')
    rows = _run(session, store_id, ' union all '.join(branches), **values)
    ids, everything, grants = BitMap(), False, _Grants()
    low = (1 << layout.out_bits) - 1
    for branch, key, body, fam, upos in rows:
        if branch == 0:
            if body is None or fam is None:
                raise InvariantViolation(f'reach_where names chunk {key}, which holds nothing')
            ids.update(_ids_of(
                pairsets.decode_bits(body, layout) & pairsets.decode_bits(fam, layout),
                key << layout.out_bits))
        elif branch == 1:
            everything = everything or bool(
                pairsets.decode_bits(body, layout) >> (key & low) & 1)
        else:
            grants.add(branch, key, body, fam, upos)
    grants.into(ids)
    return ids, everything


def reached(session: Session, store_id: str, subject_id: int,
            wildcards: Sequence[tuple[str, str, str]]
            ) -> tuple[BitMap, list[tuple[str, str, str]]]:
    """Everything the subject reaches that a lookup lists: the ids of the concrete nodes of
    every family but the leaf ones, which ``reach_where`` leaves out, and which of the
    ``(type, predicate, variant)`` wildcard nodes in ``wildcards`` it reaches. One statement
    (TK-381); more only past ``KEYS_PER_STATEMENT`` wildcard shapes."""
    layout = pairsets.LAYOUT
    out, _, family, where = _tables()
    width = layout.where_chunks
    bits = ','.join(f'({i})' for i in range(width))
    none = 'cast(null as text), cast(null as text), cast(null as text)'
    concrete = (
        f'select 0, c.chunk, (select body from {out} where subject_id = :s and chunk = c.chunk),'
        f' (select body from {family} where store_id = :store and chunk = c.chunk'
        f' and type = c.type and predicate = c.predicate), {none}'
        f' from (select w.type, w.predicate, w.block * {width} + i.column1 as chunk'
        f' from {where} as w cross join (values {bits}) as i'
        f' where w.subject_id = :s and {_own(":s")} and (w.chunks >> i.column1) & 1 = 1) as c')
    ids, found = BitMap(), []
    for at in range(0, max(len(wildcards), 1), KEYS_PER_STATEMENT):
        branches = [concrete] if not at else []
        values: dict[str, Any] = dict(s=subject_id, out_size=1 << layout.out_bits)
        for n, (type_, predicate, variant) in enumerate(wildcards[at:at + KEYS_PER_STATEMENT]):
            values.update({f't{n}': type_, f'p{n}': predicate, f'w{n}': variant})
            branches.append(
                f'select 1, n.id, o.body, null, n.type, n.predicate, n.wildcard from '
                f'{_NODE_TABLE} as n join {out} as o on o.subject_id = :s and '
                f'o.chunk = n.id / :out_size where n.store_id = :store and n.type = :t{n} and '
                f"n.predicate = :p{n} and n.name = '*' and n.wildcard = :w{n} "
                f'and {_own(":s")}')
        rows = _run(session, store_id, ' union all '.join(branches), **values)
        for branch, key, body, fam, type_, predicate, variant in rows:
            if branch == 0:
                if body is None or fam is None:
                    raise InvariantViolation(
                        f'reach_where names chunk {key}, which holds nothing')
                ids.update(_ids_of(
                    pairsets.decode_bits(body, layout) & pairsets.decode_bits(fam, layout),
                    key << layout.out_bits))
            elif pairsets.decode_bits(body, layout) >> (key & (1 << layout.out_bits) - 1) & 1:
                found.append((type_, predicate, variant))
    return ids, found


def reached_of(session: Session, store_id: str, subject: tuple[str, str, str], star: str | None,
               o_type: str | None, relation: str | None,
               wildcards: Sequence[tuple[str, str, str]], derived: bool
               ) -> tuple[BitMap, list[tuple[str, str, str]]]:
    """``reached`` for one object type and/or relation (``None``: any), in ONE statement: the
    ids of the concrete nodes of those families the subject reaches or, when ``derived``, a
    residue grants it, and which of ``wildcards`` (already of that kind) it reaches. No row of
    another family of the subject is fetched (TK-386). More statements only past
    ``KEYS_PER_STATEMENT`` wildcard shapes."""
    layout = pairsets.LAYOUT
    out, _, family, where = _tables()
    s_type, s_pred, s_name = subject
    me = _ids_where('s', s_name, star)
    width = layout.where_chunks
    bits = ','.join(f'({i})' for i in range(width))
    kind = ((' and w.type = :ot' if o_type is not None else '')
            + (' and w.predicate = :op' if relation is not None else ''))
    none = 'cast(null as text)'
    no_names = f'{none}, {none}, {none}'
    concrete = (
        f'select 0, c.chunk, (select body from {out} where subject_id = c.s and chunk = c.chunk),'
        f' (select body from {family} where store_id = :store and chunk = c.chunk'
        f' and type = c.type and predicate = c.predicate), {_NO_BLOB}, {no_names}'
        f' from (select w.subject_id as s, w.type, w.predicate, w.block * {width} + i.column1 '
        f'as chunk from {where} as w cross join (values {bits}) as i where w.subject_id in ({me})'
        f'{kind} and (w.chunks >> i.column1) & 1 = 1) as c')
    values: dict[str, Any] = dict(st=s_type, sp=s_pred, sn=s_name, out_size=1 << layout.out_bits)
    if o_type is not None:
        values['ot'] = o_type
    if relation is not None:
        values['op'] = relation
    residue_branches = [] if not derived else _residue_branches(
        s_pred, _ids_where('s', s_name, None) if s_name != '*' else None, o_type, relation,
        f', {no_names}')
    ids, found, grants = BitMap(), [], _Grants()
    low = (1 << layout.out_bits) - 1
    for at in range(0, max(len(wildcards), 1), KEYS_PER_STATEMENT):
        branches = [concrete, *residue_branches] if not at else []
        more = dict(values)
        for n, (type_, predicate, variant) in enumerate(wildcards[at:at + KEYS_PER_STATEMENT]):
            more.update({f't{n}': type_, f'p{n}': predicate, f'w{n}': variant})
            branches.append(
                f'select 1, n.id, o.body, null, {_NO_BLOB}, n.type, n.predicate, n.wildcard '
                f'from {_NODE_TABLE} as n join {out} as o on o.subject_id in ({me}) and '
                f'o.chunk = n.id / :out_size where n.store_id = :store and n.type = :t{n} and '
                f"n.predicate = :p{n} and n.name = '*' and n.wildcard = :w{n}")
        rows = _run(session, store_id, ' union all '.join(branches), **more)
        for branch, key, body, fam, upos, type_, predicate, variant in rows:
            if branch == 0:
                if body is None or fam is None:
                    raise InvariantViolation(
                        f'reach_where names chunk {key}, which holds nothing')
                ids.update(_ids_of(
                    pairsets.decode_bits(body, layout) & pairsets.decode_bits(fam, layout),
                    key << layout.out_bits))
            elif branch == 1:
                if pairsets.decode_bits(body, layout) >> (key & low) & 1:
                    found.append((type_, predicate, variant))
            else:
                grants.add(branch, key, body, fam, upos)
    grants.into(ids)
    return ids, found


def reverse(session: Session, store_id: str, relation: str, o_type: str, o_name: str,
            star: str | None, s_type: str, s_pred: str, derived: bool
            ) -> tuple[BitMap, bool, list[int], list[int], dict[int, tuple[str, str, str]]]:
    """In ONE statement, the names aside: ``(ids, everyone, refused, granted, recorded)``: the ids of the
    concrete ``(s_type, s_pred)`` nodes that reach the object, whether the shape's ``any`` node
    does or its residue has the star, the residue's ``neg`` and ``upos``, and the
    ``(type, name, predicate)`` behind their ids."""
    layout = pairsets.LAYOUT
    _, reach_in, family, _ = _tables()
    targets = _ids_where('o', o_name, star)
    empty = 'null, null, null'
    branches = [
        f'select 0, chunk, body, {empty} from {reach_in} where object_id in ({targets})',
        f'select 1, f.chunk, f.body, {empty} from {reach_in} as i join {family} as f on '
        f'f.store_id = :store and f.type = :st and f.predicate = :sp and {_family_range()} '
        f'where i.object_id in ({targets})',
        f'select 2, id, null, {empty} from {_NODE_TABLE} where store_id = :store and '
        "type = :st and predicate = :sp and name = '*' and wildcard = 'any'"]
    if derived:
        target = _ids_where('o', o_name, None)
        branches.append(
            f'select 3, 0, null, stars, neg, upos from {_RESIDUE_TABLE} where '
            f'store_id = :store and object_node_id in ({target})')
    rows = _run(session, store_id, ' union all '.join(branches),
                ot=o_type, op=relation, on=o_name, st=s_type, sp=s_pred, **_sizes())
    members, fam = BitMap(), BitMap()
    stars_of: list[int] = []
    everyone, refused, granted = False, [], []
    for branch, key, body, stars, neg, upos in rows:
        if branch == 0:
            base = key << layout.in_bits
            members |= BitMap(base + x for x in pairsets.decode_in(body, layout).members)
        elif branch == 1:
            _add_bits(fam, key, body)
        elif branch == 2:
            stars_of.append(key)
        else:
            refused, granted = json.loads(neg), json.loads(upos)
            everyone = everyone or [s_type, s_pred] in json.loads(stars)
    everyone = everyone or any(i in members for i in stars_of)
    return members & fam, everyone, refused, granted, _nodes_of(
        session, store_id, [*refused, *granted])


def _nodes_of(session: Session, store_id: str, ids: Sequence[int]
              ) -> dict[int, tuple[str, str, str]]:
    """``(type, name, predicate)`` of those ids that are nodes of the store. An id never gets
    a second name, so this may follow the statement that read the ids."""
    query = text(f'select id, type, name, predicate, store_id from {_NODE_TABLE} where id in :ids'
                 ).bindparams(bindparam('ids', expanding=True))
    wanted = sorted(set(ids))
    # The store is compared here: beside a list of ids SQLite would walk the store's index.
    return {i: (t, n, p) for at in range(0, len(wanted), IDS_PER_STATEMENT)
            for i, t, n, p, store in session.execute(
                query, dict(ids=wanted[at:at + IDS_PER_STATEMENT]))
            if store == store_id}


def is_dense(session: Session, store_id: str, ids: BitMap, type_: str, predicate: str) -> bool:
    """Whether ``ids`` are so much of the ``(type_, predicate)`` relation that one read of all
    of it beats reading them id by id. The relation is counted no further than three times the
    answer, so the cost still follows the answer."""
    return len(ids) > DENSE_ANSWER and session.execute(text(
        f"select count(*) from (select 1 from {_NODE_TABLE} where store_id = :store and "
        "predicate = :p and type = :t and wildcard = '' limit :n) as x"),
        dict(store=store_id, t=type_, p=predicate, n=3 * len(ids) + 1)
        ).scalar_one() <= 3 * len(ids)


def ids_of_names(session: Session, store_id: str, names: set[str], type_: str, predicate: str
                 ) -> tuple[list[int], set[str]]:
    """The ids of the concrete ``(type_, predicate)`` nodes with these names, and the names
    that have no such node: ``names_of`` the other way. Not a statement on pairs."""
    query = text(f'select id, name from {_NODE_TABLE} where store_id = :store and '
                 "predicate = :p and type = :t and wildcard = '' and name in :names"
                 ).bindparams(bindparam('names', expanding=True))
    ids, left = [], set(names)
    wanted = sorted(names)
    for at in range(0, len(wanted), IDS_PER_STATEMENT):
        for i, name in session.execute(query, dict(
                store=store_id, t=type_, p=predicate,
                names=wanted[at:at + IDS_PER_STATEMENT])):
            ids.append(i)
            left.discard(name)
    return ids, left


def names_of(session: Session, store_id: str, ids: BitMap, type_: str, predicate: str
             ) -> tuple[set[str], int]:
    """The names of the concrete ``(type_, predicate)`` nodes among ``ids``, and how many of
    the ids have no node any more. Not a statement on pairs."""
    if not ids:
        return set(), 0
    values = dict(store=store_id, t=type_, p=predicate)
    shape = "store_id = :store and predicate = :p and type = :t and wildcard = ''"
    found: list[str] = []
    # Most of a relation is read once, not name by name.
    if is_dense(session, store_id, ids, type_, predicate):
        # No server-side cursor: a session in AUTOCOMMIT has none.
        rows = session.execute(text(f'select id, name from {_NODE_TABLE} where {shape}'), values)
        found = [name for i, name in rows if i in ids]
    else:
        query = text(f'select name from {_NODE_TABLE} where id in :ids'
                     ).bindparams(bindparam('ids', expanding=True))
        wanted = iter(ids)
        for _ in range(0, len(ids), IDS_PER_STATEMENT):
            part = [i for _, i in zip(range(IDS_PER_STATEMENT), wanted, strict=False)]
            found += [name for name, in session.execute(query, dict(ids=part))]
    return set(found), len(ids) - len(found)
