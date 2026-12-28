"""The audit of a graph index store whose pairs are compressed sets (``pairsets.py``): every
pair, read from ``zanzibar_reach_in_v2``, after and while the four tables are checked against each
other, the nodes and the direct edges. ``pairstore.py::iter_pairs`` reads a set store through it,
so no audit sees such a store without these checks; a fault raises ``InvariantViolation``.

Memory goes with the nodes and with the rows of one batch of ids, never with the pairs of the
store. It takes several statements: run it under the store's lock, or with no writer.
"""
# TK-371 (row G8 of docs/tk334-breakdown-2026-12-26.md); the rules, their costs and what is not
# checked: docs/tk371-self-checks-2026-12-27.md. The pins: tests/test_tk371_self_checks.py.
from __future__ import annotations

import itertools
import json
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any, NamedTuple, NoReturn

from sqlalchemy import select as sa_select
from sqlmodel import Session

from . import core, pairsets, residuesets
from .invariants import InvariantViolation
from .models import Node, Residue, ResidueRef

_NODE: Any = Node.__table__               # type: ignore[attr-defined]
_IN: Any = pairsets._IN
_OUT: Any = pairsets._OUT
_FAMILY: Any = pairsets._FAMILY
_WHERE: Any = pairsets._WHERE

#: Node ids whose rows are held at once (with the rows of their direct in-neighbours).
IDS_PER_BATCH = 100


class _Facts(NamedTuple):
    type: str
    name: str
    predicate: str
    wildcard: str
    references: int


def _fail(msg: str) -> NoReturn:
    raise InvariantViolation(f'pair sets: {msg}')


class _Audit:
    def __init__(self, session: Session, store_id: str):
        self.session, self.store_id = session, store_id
        self.sets = pairsets.PairSets(session, store_id)
        self.layout = self.sets.layout
        query = sa_select(_NODE.c.id, _NODE.c.type, _NODE.c.name, _NODE.c.predicate,
                          _NODE.c.wildcard, _NODE.c.reference_count)
        # ``session.execute``: it sends the session's pending nodes first.
        self.nodes = {row[0]: _Facts(*row[1:]) for row in session.execute(
            query.where(_NODE.c.store_id == store_id))}
        self.ids = sorted(self.nodes)

    def named(self, i: int) -> str:
        n = self.nodes.get(i)
        return f'{i} (no node of this store)' if n is None else \
            f'{i} ({n.type}:{n.name}#{n.predicate}{" " + n.wildcard if n.wildcard else ""})'

    def batches(self) -> Iterator[tuple[int, ...]]:
        return itertools.batched(self.ids, IDS_PER_BATCH, strict=False)

    def rows(self, columns: tuple, key: Any, ids) -> list:
        return core.rows_by_id(self.session, columns, key, ids)

    def in_rows(self, objects) -> Iterator[tuple[int, int, pairsets.InRow]]:
        """``(object, subject chunk, decoded row)`` of the ``reach_in`` rows of ``objects``."""
        for o, chunk, body in self.rows((_IN.c.object_id, _IN.c.chunk, _IN.c.body),
                                        _IN.c.object_id, objects):
            where = f'reach_in row ({self.named(o)}, chunk {chunk})'
            try:
                empty = not pairsets.members_in(body, self.layout)
                row = None if empty else pairsets.decode_in(body, self.layout)
            except InvariantViolation as exc:
                _fail(f'{where}: {exc}')
            if row is None:
                _fail(f'an empty {where}')
            yield o, chunk, row

    def audiences(self, objects) -> dict[int, dict[int, tuple[int, int]]]:
        """``{object: {subject: (direct count, path count)}}`` as ``reach_in`` holds them."""
        out: dict[int, dict[int, tuple[int, int]]] = defaultdict(dict)
        for o, chunk, row in self.in_rows(objects):
            base = chunk << self.layout.in_bits
            for x in row.members:
                out[o][base + x] = row.get(x)
        return out

    def check_orphans(self) -> None:
        """Rows keyed by an id that is no node, of this store or of no store that can be
        told. Another store's are its own audit's to report (TK-388)."""
        for table, ids in self.sets.orphans().items():
            owners = self.owners(ids)
            ours = [i for i in ids if not owners[i] or self.store_id in owners[i]]
            if ours:
                whose = ('' if all(self.store_id in owners[i] for i in ours)
                         else ' (which store some of them were of cannot be told)')
                _fail(f'{table} keeps rows for dead node ids {ours[:5]} '
                      f'({len(ours)} in all){whose}; PairSets.clear_orphans deletes them')

    def owners(self, ids: list[int]) -> dict[int, set[str]]:
        """``{dead id: stores}``, as far as anything says: the ``reach_family`` rows that name
        it, else the stores of the live nodes that the rows keyed by it name. Reads every
        store's rows of these ids; only a damaged database gets here."""
        width = self.layout.out_bits
        owners: dict[int, set[str]] = {i: set() for i in ids}
        t = _FAMILY.c
        conn = self.session.connection()
        for chunks in itertools.batched(sorted({i >> width for i in ids}), 500, strict=False):
            for store, chunk, body in conn.execute(
                    sa_select(t.store_id, t.chunk, t.body).where(t.chunk.in_(chunks))):
                mask = self.bits_in(self.decode, body)
                for bit in pairsets.bits_of(mask):
                    if (chunk << width) + bit in owners:
                        owners[(chunk << width) + bit].add(store)
        unsaid = [i for i in ids if not owners[i]]
        named: dict[int, set[int]] = defaultdict(set)          # named node id -> dead ids
        for part in itertools.batched(unsaid, IDS_PER_BATCH, strict=False):
            for i, chunk, body in self.rows((_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                                            _OUT.c.subject_id, part):
                for bit in pairsets.bits_of(self.bits_in(self.decode, body)):
                    named[(chunk << width) + bit].add(i)
            for i, chunk, body in self.rows((_IN.c.object_id, _IN.c.chunk, _IN.c.body),
                                            _IN.c.object_id, part):
                base = chunk << self.layout.in_bits
                try:
                    members = pairsets.members_in(body, self.layout)
                except InvariantViolation:
                    continue                                    # names nothing readable
                for x in members:
                    named[base + x].add(i)
            by = residuesets.BY_SUBJECT.c
            for i, chunk, neg, upos in self.rows((by.subject_id, by.chunk, by.neg, by.upos),
                                                 by.subject_id, part):
                for body in (neg, upos):
                    for o in residuesets.ids_of(chunk, self.bits_in(residuesets.decode, body)):
                        named[o].add(i)
        for n, store in self.rows((_NODE.c.id, _NODE.c.store_id), _NODE.c.id, sorted(named)):
            for i in named[n]:
                owners[i].add(store)
        return owners

    def decode(self, body: bytes) -> int:
        return pairsets.decode_bits(body, self.layout)

    @staticmethod
    def bits_in(decode: Any, body: bytes) -> int:
        """The mask of a row read to tell whose it was; a damaged one says nothing."""
        try:
            return decode(body)
        except InvariantViolation:
            return 0

    def check_families(self) -> None:
        """Every concrete node in the family of its own type and predicate, and nothing else
        in any family."""
        width = self.layout.out_bits
        listed: dict[int, list[tuple[str, str]]] = defaultdict(list)
        t = _FAMILY.c
        for chunk, type_, predicate, body in self.session.connection().execute(
                sa_select(t.chunk, t.type, t.predicate, t.body)
                .where(t.store_id == self.store_id)):
            mask = pairsets.decode_bits(body, self.layout)
            if not mask:
                _fail(f'an empty reach_family row (chunk {chunk}, {type_}, {predicate})')
            for bit in pairsets.bits_of(mask):
                listed[(chunk << width) + bit].append((type_, predicate))
        for i, families in listed.items():
            node = self.nodes.get(i)
            if node is None:
                _fail(f'reach_family {families[0]} lists the dead or foreign node id {i}')
            elif node.wildcard:
                _fail(f'reach_family {families[0]} lists the wildcard node {self.named(i)}')
            elif len(families) > 1:
                _fail(f'node {self.named(i)} is born twice: it is in the families '
                      f'{sorted(families)}')
            elif families[0] != (node.type, node.predicate):
                _fail(f'node {self.named(i)} is in the family {families[0]}, not its own')
        for i, node in self.nodes.items():
            if not node.wildcard and i not in listed:
                _fail(f'concrete node {self.named(i)} is in no reach_family row')

    def check_out_and_where(self) -> tuple[int, str | None]:
        """``reach_out`` names live nodes only and ``reach_where`` is exactly what it implies.
        ``(pairs reach_out holds, the first disagreement of reach_where)``: that one is
        reported after the pairs, which explain it where the directions differ."""
        width, out_bits = self.layout.where_chunks, self.layout.out_bits
        total, disagreement = 0, None
        for batch in self.batches():
            want: dict[tuple[int, str, str], set[int]] = defaultdict(set)
            for s, chunk, body in self.rows((_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                                            _OUT.c.subject_id, batch):
                mask = pairsets.decode_bits(body, self.layout)
                if not mask:
                    _fail(f'an empty reach_out row ({self.named(s)}, chunk {chunk})')
                for bit in pairsets.bits_of(mask):
                    o = (chunk << out_bits) + bit
                    node = self.nodes.get(o)
                    if node is None:
                        _fail(f'reach_out of {self.named(s)} names the dead or foreign node '
                              f'id {o}')
                    total += 1
                    if not node.wildcard and not pairsets._is_leaf(node.predicate):
                        want[s, node.type, node.predicate].add(chunk)
            got: dict[tuple[int, str, str], set[int]] = defaultdict(set)
            columns = tuple(_WHERE.c[n] for n in ('subject_id', 'type', 'predicate', 'block',
                                                   'chunks'))
            for s, type_, predicate, block, chunks in self.rows(columns, _WHERE.c.subject_id,
                                                                batch):
                if not 0 < chunks < 1 << width:
                    _fail(f'an empty or damaged reach_where row ({self.named(s)}, {type_}, '
                          f'{predicate}, block {block}): {chunks}')
                got[s, type_, predicate].update(
                    block * width + i for i in pairsets.bits_of(chunks))
            if want != got and disagreement is None:
                for key in sorted(want.keys() | got.keys()):
                    s, type_, predicate = key
                    missing = sorted(want.get(key, set()) - got.get(key, set()))
                    extra = sorted(got.get(key, set()) - want.get(key, set()))
                    if missing or extra:
                        disagreement = (f'reach_where of {self.named(s)} for {type_}#'
                                        f'{predicate} disagrees with reach_out: missing '
                                        f'chunks {missing}, extra chunks {extra}')
                        break
        return total, disagreement

    def checked_pairs(self, in_out: int) -> Iterator[tuple[int, int, int, int]]:
        """``(subject, object, direct count, path count)`` from ``reach_in``. Each pair must be
        in ``reach_out``, and each path count what the direct edges into the object give over
        the stored counts of their subjects; by induction over the (acyclic) direct edges that
        is the number of paths, and a pair that is missing is found too. ``in_out``: the pairs
        of ``reach_out``, which ``reach_in`` must match in number."""
        out_bits = self.layout.out_bits
        masks: dict[tuple[int, int], int] = {}         # reach_out rows, of the chunks at hand
        total, miscount = 0, None
        for batch in self.batches():
            here = self.audiences(batch)
            through = {m for audience in here.values()
                       for m, (direct, _) in audience.items() if direct}
            other = self.audiences(sorted(through - set(batch)))
            first = batch[0] >> out_bits
            masks = {k: v for k, v in masks.items() if k[1] >= first}
            wanted = sorted({(s, o >> out_bits) for o, audience in here.items()
                             for s in audience} - masks.keys())
            for keys in itertools.batched(wanted, 500, strict=False):
                masks.update(dict.fromkeys(keys, 0))
                for s, chunk, body in core.rows_by_key(
                        self.session, (_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                        (_OUT.c.subject_id, _OUT.c.chunk), keys):
                    masks[s, chunk] = pairsets.decode_bits(body, self.layout)
            for o in batch:
                audience = here.get(o, {})
                paths: Counter = Counter()
                for m, (direct, _) in audience.items():
                    if direct:
                        paths[m] += direct
                        for x, (_, n) in (here if m in batch else other).get(m, {}).items():
                            paths[x] += direct * n
                for s, (direct, n) in sorted(audience.items()):
                    if s not in self.nodes:
                        _fail(f'reach_in of {self.named(o)} names the dead or foreign node '
                              f'id {s}')
                    if direct > n:
                        _fail(f'reach_in gives the pair ({self.named(s)} -> {self.named(o)}) '
                              f'direct count {direct} with path count {n}')
                    if not masks[s, o >> out_bits] >> (o & (1 << out_bits) - 1) & 1:
                        _fail(f'the two directions disagree: ({self.named(s)} -> '
                              f'{self.named(o)}) is in reach_in and not in reach_out')
                    total += 1
                    yield s, o, direct, n
                if miscount is None:
                    for s in sorted(paths.keys() | audience.keys()):
                        stored = audience.get(s, (0, 0))[1]
                        if paths[s] != stored:
                            miscount = (f'path count of ({self.named(s)} -> {self.named(o)}) '
                                        f'is {stored}, the direct edges give {paths[s]}')
                            break
        # Before the counts: a pair that one direction lacks is why they would be off.
        if total != in_out:
            self.name_the_extra()
        if miscount is not None:
            _fail(miscount)

    def name_the_extra(self) -> None:
        """Raise for a pair of ``reach_out`` that ``reach_in`` does not hold."""
        in_bits, out_bits = self.layout.in_bits, self.layout.out_bits
        for batch in self.batches():
            for s, chunk, body in self.rows((_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                                            _OUT.c.subject_id, batch):
                objects = [(chunk << out_bits) + bit
                           for bit in pairsets.bits_of(pairsets.decode_bits(body, self.layout))]
                for part in itertools.batched(objects, IDS_PER_BATCH, strict=False):
                    held = {o for o, c, row in self.in_rows(part)
                            if c == s >> in_bits and s & (1 << in_bits) - 1 in row.members}
                    for o in part:
                        if o not in held:
                            _fail(f'the two directions disagree: ({self.named(s)} -> '
                                  f'{self.named(o)}) is in reach_out and not in reach_in')
        _fail('the two directions hold different numbers of pairs')


def audited_pairs(session: Session, store_id: str) -> Iterator[tuple[int, int, int, int]]:
    """``(subject, object, direct count, path count)`` of every pair of a set store, by object
    id then subject id, checking the whole store on the way. The last checks run when the pairs
    are all taken: take them all."""
    audit = _Audit(session, store_id)
    linked = sum(1 for n in audit.nodes.values() if n.references > 0)
    if linked and not any(audit.rows((_IN.c.object_id,), _IN.c.object_id, batch)
                          for batch in audit.batches()):
        _fail(f'no pair is stored, though {linked} nodes count direct edges')
    audit.check_orphans()
    audit.check_families()
    in_out, where = audit.check_out_and_where()
    yield from audit.checked_pairs(in_out)
    if where is not None:
        _fail(where)
    check_residue_sets(session, store_id)


def check_residue_sets(session: Session, store_id: str) -> None:
    """The two residue set tables of a set store (``residuesets.py``) say exactly what its
    ``zanzibar_residue_v2`` rows say, both ways, and it has no ``zanzibar_residue_ref_v2`` row. A bit
    too many in either table is a wrong ALLOW. Reads every residue of the store."""
    residue, ref = Residue.__table__, ResidueRef.__table__     # type: ignore[attr-defined]
    conn = session.connection()
    if session.execute(sa_select(ref.c.id).where(ref.c.store_id == store_id).limit(1)).first():
        _fail('zanzibar_residue_ref_v2 holds rows of a store that keeps sets')
    query = sa_select(residue.c.object_node_id, residue.c.stars, residue.c.neg, residue.c.upos,
                      _NODE.c.type, _NODE.c.predicate).select_from(residue.outerjoin(
                          _NODE, (_NODE.c.id == residue.c.object_node_id)
                          & (_NODE.c.store_id == store_id))).where(residue.c.store_id == store_id)
    want, nowhere = residuesets.Collected(), pairsets.BitMap()
    for o, stars, neg, upos, type_, predicate in session.execute(query):
        if type_ is None:           # no read answers it; I6 reports it. Left out on both sides
            nowhere.add(o)
            continue
        want.add(o, type_, predicate,
                 ([tuple(x) for x in json.loads(stars)], json.loads(neg), json.loads(upos)))

    held = residuesets.Collected()
    by_subject, star = residuesets.BY_SUBJECT, residuesets.STAR

    def bits(body: bytes, where: str) -> int:
        try:
            return residuesets.decode(body)
        except InvariantViolation as exc:
            _fail(f'{where}: {exc}')

    for s, type_, predicate, chunk, neg, upos in conn.execute(
            sa_select(by_subject.c.subject_id, by_subject.c.type, by_subject.c.predicate,
                      by_subject.c.chunk, by_subject.c.neg, by_subject.c.upos)
            .select_from(by_subject.join(_NODE, _NODE.c.id == by_subject.c.subject_id))
            .where(_NODE.c.store_id == store_id)):
        where = f'residue_by_subject row ({s}, {type_}, {predicate}, chunk {chunk})'
        masks = [bits(neg, where), bits(upos, where)]
        if not any(masks):
            _fail(f'an empty {where}')
        for held_ids, mask in zip(held.of_subject(s, type_, predicate), masks, strict=True):
            held_ids.update(residuesets.ids_of(chunk, mask))
    for s_type, s_predicate, type_, predicate, chunk, body in conn.execute(
            sa_select(star.c.star_type, star.c.star_predicate, star.c.type, star.c.predicate,
                      star.c.chunk, star.c.body).where(star.c.store_id == store_id)):
        where = f'residue_star row ({s_type}, {s_predicate}, {type_}, {predicate}, {chunk})'
        mask = bits(body, where)
        if not mask:
            _fail(f'an empty {where}')
        held.stars.setdefault((s_type, s_predicate, type_, predicate), pairsets.BitMap()).update(
            residuesets.ids_of(chunk, mask))

    # A recorded id that is no node answers nothing; I6 (``invariants.py``) reports it.
    live = {i for i, in core.rows_by_id(
        session, (_NODE.c.id,), _NODE.c.id, sorted({s for s, _, _ in want.subjects}))}
    want.subjects = {k: v for k, v in want.subjects.items() if k[0] in live}
    for sides in held.subjects.values():
        for ids in sides:
            ids -= nowhere
    for ids in held.stars.values():
        ids -= nowhere
    held.subjects = {k: v for k, v in held.subjects.items() if any(v)}
    held.stars = {k: v for k, v in held.stars.items() if v}
    want.subjects = {k: v for k, v in want.subjects.items() if any(v)}
    none = pairsets.BitMap()
    for key in sorted(want.subjects.keys() | held.subjects.keys()):
        for side, name in enumerate(('neg', 'upos')):
            said = want.subjects.get(key, (none, none))[side]
            got = held.subjects.get(key, (none, none))[side]
            if said != got:
                _fail(f'residue sets: {name} of subject {key[0]} ({key[1]}#{key[2]}) lacks '
                      f'objects {list(said - got)[:5]} and has too many {list(got - said)[:5]}')
    for shape in sorted(want.stars.keys() | held.stars.keys()):
        said, got = want.stars.get(shape, none), held.stars.get(shape, none)
        if said != got:
            _fail(f'residue sets: the star set {shape} lacks objects {list(said - got)[:5]} '
                  f'and has too many {list(got - said)[:5]}')
