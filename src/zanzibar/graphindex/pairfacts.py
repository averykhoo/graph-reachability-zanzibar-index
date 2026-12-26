"""What a write reads of a store's pairs, from the compressed pair tables (``pairsets.py``):
``SetPairs``, the reading half of the interface of ``pairstore.py::RowPairs``. Not wired in.

Every answer is what the database HOLDS. Counts come only from ``reach_in``: a pair that
``reach_out`` names and ``reach_in`` does not hold raises ``InvariantViolation``, never a
default. A path count of 1, and a direct count of 1 for a pair marked direct, are what the
format stores as "no count plane holds it", and are read so only for a pair that is there.
"""
# TK-368; plan: docs/tk334-breakdown-2026-12-26.md, row G6. Costs, the differences from the
# rows and what the writes (TK-370) must know: docs/tk368-pair-facts-2026-12-26.md.
# The pins: tests/test_tk368_pair_facts.py.
from __future__ import annotations

import itertools
from collections import defaultdict
from collections.abc import Collection, Generator, Iterable, Iterator, Mapping, Sequence
from typing import Any

from pyroaring import BitMap
from sqlalchemy import select as sa_select, true
from sqlmodel import Session

from . import core
from .invariants import InvariantViolation
from .models import Node, ReachFamily, ReachIn, ReachOut, ReachWhere
from .pairsets import (LAYOUT, InRow, Layout, bits_of, decode_bits, decode_in,
                       direct_count_in, members_in)

_IN: Any = ReachIn.__table__              # type: ignore[attr-defined]
_OUT: Any = ReachOut.__table__            # type: ignore[attr-defined]
_FAMILY: Any = ReachFamily.__table__      # type: ignore[attr-defined]
_WHERE: Any = ReachWhere.__table__        # type: ignore[attr-defined]
_NODE: Any = Node.__table__               # type: ignore[attr-defined]

#: Node ids whose whole rows are read by one statement, which bounds the bytes held at once.
IDS_PER_READ = 100
#: Rows fetched by their whole key, or streamed under a ``limit``, at a time.
ROWS_PER_FETCH = 64
KEYS_PER_BATCH = 500
#: Pairs of a subject whose counts are sought at a time, where the answer is not the pairs.
PAIRS_PER_BATCH = 50_000

#: ``(key, subject id, object id, direct count, path count, derived)``
PairRow = tuple[int, int, int, int, int, bool]


def pair_key(subject_id: int, object_id: int) -> int:
    """The ``key`` of a pair: orders pairs by subject id, then object id. It is negative, so
    below every order number that ``overlay.py`` gives a pair without a stored row."""
    return (subject_id << 64 | object_id) - (1 << 128)


def _counts(planes: Sequence[BitMap], among: BitMap) -> dict[int, int]:
    """``{x: 1 + sum of 2**i over the planes i that hold x}`` for every ``x`` of ``among``,
    which must be members that have that count."""
    out = dict.fromkeys(among, 1)
    for i, plane in enumerate(planes):
        for x in plane & among:
            out[x] += 1 << i
    return out


def _largest(planes: Sequence[BitMap], among: BitMap) -> int:
    """The largest of ``_counts(planes, among)`` without listing them; ``among`` not empty."""
    value = 0
    for i in range(len(planes) - 1, -1, -1):
        here = among & planes[i]
        if here:
            among, value = here, value | 1 << i
    return 1 + value


def _refuse_direct_over_paths(direct: int, paths: int, subject_id: int, object_id: int) -> None:
    """A direct edge is one of the paths: fewer paths than that means a count was lost."""
    if direct > paths:
        raise InvariantViolation(f'reach_in gives the pair ({subject_id}, {object_id}) '
                                 f'direct count {direct} with path count {paths}')


def _pair_rows(row: InRow, base: int, object_id: int, among: BitMap) -> Iterator[PairRow]:
    """The pair rows of the members ``among`` of one ``reach_in`` row."""
    paths = _counts(row.paths, among)
    direct = _counts(row.directs, among & row.direct)
    for x in among:
        s, d, n = base + x, direct.get(x, 0), paths[x]
        _refuse_direct_over_paths(d, n, s, object_id)
        yield pair_key(s, object_id), s, object_id, d, n, False


class SetPairs:
    """What one write reads of a store's pairs, from ``zanzibar_reach_*``.

    The names and answers are those of ``pairstore.py::RowPairs``, with these differences:
    ``key`` is no row id but ``pair_key`` (subject id, then object id), so "in ``key`` order"
    is by subject, not oldest first; ``derived`` is always ``False``; and the tables have no
    store column, so every id given must be a node of this store. No id argument may name an
    id twice (it would be counted twice). It writes nothing and flushes nothing. A call can take several statements, so the caller holds the store's lock
    (every write does). ``_test_layout`` is for tests."""

    def __init__(self, session: Session, store_id: str, *, _test_layout: Layout | None = None):
        self.session, self.store_id = session, store_id
        self.layout = LAYOUT if _test_layout is None else _test_layout

    # -- the reads underneath --

    def _whole(self, columns: tuple, key: Any, ids: Iterable[int], *where: Any) -> Iterator[Any]:
        """``columns`` of every row whose ``key`` is one of ``ids``."""
        for part in itertools.batched(ids, IDS_PER_READ, strict=False):
            yield from core.rows_by_id(self.session, columns, key, part, *where)

    def _streamed(self, columns: tuple, key: Any, ids: Iterable[int]
                  ) -> Generator[Any, None, None]:
        """As ``_whole``, but rows come from the database only as they are asked for. Close
        the generator when done with it."""
        conn = self.session.connection()
        for part in itertools.batched(ids, core.IDS_PER_STATEMENT, strict=False):
            query = sa_select(*columns)
            if core.is_sqlite(self.session):
                query = query.where(key.in_(part))
            else:                       # one index probe for each id, as ``core.rows_by_id``
                given = core._arrays([key], [(i,) for i in part])
                one = query.where(key == given.c.c0).offset(0).lateral('found')
                query = sa_select(one).select_from(given.join(one, true()))
            with conn.execute(query.execution_options(yield_per=ROWS_PER_FETCH)) as found:
                yield from found

    def _by_keys(self, columns: tuple, key: tuple, keys: Iterable[tuple]) -> Iterator[list]:
        """The rows that hold one of ``keys`` (distinct), one list for each batch of keys."""
        for batch in itertools.batched(keys, KEYS_PER_BATCH, strict=False):
            yield core.rows_by_key(self.session, columns, key, batch)

    def _in_rows(self, keys: Iterable[tuple[int, int]]) -> Iterator[tuple[int, int, Any]]:
        """``(object, subject chunk, body)`` of the ``reach_in`` rows there are among ``keys``."""
        for rows in self._by_keys((_IN.c.object_id, _IN.c.chunk, _IN.c.body),
                                  (_IN.c.object_id, _IN.c.chunk), keys):
            yield from rows

    def _counted(self, wanted: Mapping[tuple[int, int], BitMap]
                 ) -> Iterator[tuple[int, int, InRow, BitMap]]:
        """``{(object, subject chunk): offsets}``, pairs that ``reach_out`` names: the rows
        of ``reach_in`` that hold them. One that is not held there raises."""
        for batch in itertools.batched(sorted(wanted), KEYS_PER_BATCH, strict=False):
            decoded: dict[bytes, InRow] = {}     # many objects share one audience
            found = {(o, c): body for o, c, body in self._in_rows(batch)}
            for o, chunk in batch:
                among = wanted[o, chunk]
                body = found.get((o, chunk))
                if body is None:
                    row = InRow()
                else:
                    body = bytes(body)
                    row = decoded.get(body) or decoded.setdefault(
                        body, decode_in(body, self.layout))
                if not among <= row.members:
                    x = (among - row.members)[0]
                    raise InvariantViolation(
                        f'reach_out holds the pair ({(chunk << self.layout.in_bits) + x}, {o}),'
                        ' reach_in has no counts for it')
                yield o, chunk, row, among

    def _outs(self, subjects: Iterable[int]) -> Iterator[tuple[int, int, int]]:
        """``(subject, object chunk, bits)`` of every ``reach_out`` row of ``subjects``."""
        for s, chunk, body in self._whole((_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                                          _OUT.c.subject_id, sorted(subjects)):
            yield s, chunk, decode_bits(body, self.layout)

    def _objects_of(self, subject_id: int) -> Iterator[int]:
        """The objects the subject's ``reach_out`` rows name, ascending."""
        for _, chunk, mask in sorted(self._outs((subject_id,))):
            for y in bits_of(mask):
                yield (chunk << self.layout.out_bits) + y

    def _wanted(self, pairs: Iterable[tuple[int, int]]) -> dict[tuple[int, int], BitMap]:
        """``(subject, object)`` pairs as ``_counted`` takes them."""
        bits, mask = self.layout.in_bits, (1 << self.layout.in_bits) - 1
        out: dict[tuple[int, int], list[int]] = defaultdict(list)
        for s, o in pairs:
            out[o, s >> bits].append(s & mask)
        return {k: BitMap(v) for k, v in out.items()}

    def _rows_of(self, wanted: Mapping[tuple[int, int], BitMap]) -> Iterator[PairRow]:
        for o, chunk, row, among in self._counted(wanted):
            yield from _pair_rows(row, chunk << self.layout.in_bits, o, among)

    def _by_chunk(self, ids: Iterable[int], bits: int) -> dict[int, list[int]]:
        out: dict[int, list[int]] = defaultdict(list)
        for i in ids:
            out[i >> bits].append(i & (1 << bits) - 1)
        return out

    def _block(self, subjects: Collection[int], objects: Collection[int]
               ) -> Iterator[tuple[int, int, InRow, BitMap]]:
        """``(object, subject chunk, its reach_in row, the offsets in the block)`` of every
        row that holds a pair of ``subjects`` x ``objects``. Reads by whichever of the two
        directions has fewer rows to probe."""
        s_chunks = {c: BitMap(v) for c, v in
                    self._by_chunk(subjects, self.layout.in_bits).items()}
        o_chunks = {c: sum(1 << x for x in v) for c, v in
                    self._by_chunk(objects, self.layout.out_bits).items()}
        if len(subjects) * len(o_chunks) >= len(objects) * len(s_chunks):
            keys = ((o, c) for o in sorted(objects) for c in sorted(s_chunks))
            for o, chunk, body in self._in_rows(keys):
                row = decode_in(body, self.layout)
                hit = row.members & s_chunks[chunk]
                if hit:
                    yield o, chunk, row, hit
            return
        out_keys = ((s, c) for s in sorted(subjects) for c in sorted(o_chunks))
        for rows in self._by_keys((_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                                  (_OUT.c.subject_id, _OUT.c.chunk), out_keys):
            found = ((s, (chunk << self.layout.out_bits) + x) for s, chunk, body in rows
                     for x in bits_of(decode_bits(body, self.layout) & o_chunks[chunk]))
            for some in itertools.batched(found, PAIRS_PER_BATCH, strict=False):
                yield from self._counted(self._wanted(some))

    # -- pair rows --

    def into(self, objects: Collection[int], limit: int | None = None) -> list[PairRow]:
        """The pairs that end on one of ``objects``, at most ``limit`` of them."""
        out: list[PairRow] = []
        columns = (_IN.c.object_id, _IN.c.chunk, _IN.c.body)
        if limit is None:
            for o, chunk, body in self._whole(columns, _IN.c.object_id, sorted(objects)):
                row = decode_in(body, self.layout)
                out += _pair_rows(row, chunk << self.layout.in_bits, o, row.members)
            return out
        if limit <= 0:
            return out
        rows = self._streamed(columns, _IN.c.object_id, sorted(objects))
        try:
            for o, chunk, body in rows:
                row = decode_in(body, self.layout)
                among = row.members
                if len(among) > limit - len(out):
                    among = among[:limit - len(out)]
                out += _pair_rows(row, chunk << self.layout.in_bits, o, among)
                if len(out) >= limit:
                    break
        finally:
            rows.close()
        return out

    def out_of(self, subjects: Collection[int], limit: int | None = None) -> list[PairRow]:
        """The pairs that start at one of ``subjects``, at most ``limit`` of them."""
        columns = (_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body)
        if limit is None:
            found = [(s, (chunk << self.layout.out_bits) + x)
                     for s, chunk, mask in self._outs(subjects) for x in bits_of(mask)]
        else:
            found = []
            if limit <= 0:
                return []
            rows = self._streamed(columns, _OUT.c.subject_id, sorted(subjects))
            try:
                for s, chunk, body in rows:
                    base = chunk << self.layout.out_bits
                    found += [(s, base + x) for x in bits_of(decode_bits(body, self.layout))]
                    if len(found) >= limit:
                        break
            finally:
                rows.close()
            del found[limit:]
        return list(self._rows_of(self._wanted(found)))

    def direct_into(self, objects: Collection[int]) -> list[PairRow]:
        """The pairs with a direct edge that end on one of ``objects``."""
        out: list[PairRow] = []
        for o, chunk, body in self._whole((_IN.c.object_id, _IN.c.chunk, _IN.c.body),
                                          _IN.c.object_id, sorted(objects)):
            row = decode_in(body, self.layout)
            out += _pair_rows(row, chunk << self.layout.in_bits, o, row.direct)
        return out

    def block(self, subjects: Collection[int], objects: Collection[int]) -> Iterator[PairRow]:
        """The pairs of ``subjects`` x ``objects``."""
        for o, chunk, row, hit in self._block(subjects, objects):
            yield from _pair_rows(row, chunk << self.layout.in_bits, o, hit)

    # -- what can be asked without keeping rows --

    def paths_into(self, o: int) -> list[tuple[int, int]]:
        """``(subject, paths)`` of every pair that ends on ``o``, by subject id."""
        rows = sorted((chunk, bytes(body)) for _, chunk, body in self._whole(
            (_IN.c.object_id, _IN.c.chunk, _IN.c.body), _IN.c.object_id, (o,)))
        out: list[tuple[int, int]] = []
        for chunk, body in rows:
            row = decode_in(body, self.layout)
            base = chunk << self.layout.in_bits
            out += [(base + x, n) for x, n in _counts(row.paths, row.members).items()]
        return out

    def paths_out_of(self, s: int) -> list[tuple[int, int]]:
        """``(object, paths)`` of every pair that starts at ``s``, by object id."""
        chunk_of_s, x = s >> self.layout.in_bits, s & (1 << self.layout.in_bits) - 1
        mine = BitMap([x])
        out: list[tuple[int, int]] = []
        for batch in itertools.batched(self._objects_of(s), PAIRS_PER_BATCH, strict=False):
            wanted = {(o, chunk_of_s): mine for o in batch}
            out += [(o, _counts(row.paths, mine)[x]) for o, _, row, _ in self._counted(wanted)]
        return out

    def direct_touching(self, node_id: int) -> list[tuple[int, int, int]]:
        """``(subject, object, direct count)`` of the direct edges at either end of a node,
        in ``key`` order. Reads the counts of every pair that starts at the node."""
        out = [(s, o, d) for _, s, o, d, _, _ in self.direct_into((node_id,))]
        chunk_of, x = node_id >> self.layout.in_bits, node_id & (1 << self.layout.in_bits) - 1
        mine = BitMap([x])
        for batch in itertools.batched(self._objects_of(node_id), PAIRS_PER_BATCH,
                                       strict=False):
            # A self pair was read from its in side.
            wanted = {(o, chunk_of): mine for o in batch if o != node_id}
            for o, _, row, _ in self._counted(wanted):
                if x in row.direct:
                    d = _counts(row.directs, mine)[x]
                    _refuse_direct_over_paths(d, _counts(row.paths, mine)[x], node_id, o)
                    out.append((node_id, o, d))
        return sorted(out)

    def sizes(self, objects: Sequence[int], subjects: Sequence[int]
              ) -> Iterator[tuple[int, int, int]]:
        """``(0, object, pairs that end on it)`` and ``(1, subject, pairs that start at it)``;
        a node without a pair is left out. Both arguments ascend."""
        ends: dict[int, int] = defaultdict(int)
        for o, body in self._whole((_IN.c.object_id, _IN.c.body), _IN.c.object_id, objects):
            ends[o] += len(members_in(body, self.layout))
        starts: dict[int, int] = defaultdict(int)
        for s, body in self._whole((_OUT.c.subject_id, _OUT.c.body), _OUT.c.subject_id,
                                   subjects):
            starts[s] += decode_bits(body, self.layout).bit_count()
        for side, counted in enumerate((ends, starts)):
            for node_id, many in counted.items():
                yield side, node_id, many

    def direct_sums_out(self, subjects: Collection[int]) -> list[tuple[int, int]]:
        """``(subject, sum of the direct counts of its pairs)``, for those with one. Reads
        the counts of every pair that starts at one of ``subjects``."""
        found = ((s, (chunk << self.layout.out_bits) + y)
                 for s, chunk, mask in self._outs(subjects) for y in bits_of(mask))
        totals: dict[int, int] = defaultdict(int)
        for batch in itertools.batched(found, PAIRS_PER_BATCH, strict=False):
            for _, chunk, row, among in self._counted(self._wanted(batch)):
                base = chunk << self.layout.in_bits
                for x, d in _counts(row.directs, among & row.direct).items():
                    totals[base + x] += d
        return list(totals.items())

    def direct_counts_into(self, objects: Collection[int]) -> list[tuple[int, int]]:
        """``(object, direct pairs that end on it)``, for those with one. Lists no pair."""
        counted: dict[int, int] = defaultdict(int)
        for o, body in self._whole((_IN.c.object_id, _IN.c.body), _IN.c.object_id,
                                   sorted(objects)):
            counted[o] += direct_count_in(body, self.layout)
        return [(o, many) for o, many in counted.items() if many]

    def largest_paths(self, subjects: list[int], objects: list[int]) -> int:
        """The largest path count of a pair of ``subjects`` x ``objects``; 0 without one."""
        return max((_largest(row.paths, hit) for _, _, row, hit in
                    self._block(subjects, objects)), default=0)

    def reached(self, sources: Collection[int], object_type: str, predicate: str
                ) -> list[tuple[int, int, str]]:
        """``(source, node id, name)`` of the ``(object_type, predicate)`` nodes that each of
        ``sources`` reaches."""
        sources = sorted(sources)
        if not sources:
            return []
        conn = self.session.connection()
        n = _NODE.c
        # The wildcard nodes are in no family: at most two, sought by their whole key.
        wild = {i: name for i, name in conn.execute(sa_select(n.id, n.name).where(
            n.store_id == self.store_id, n.predicate == predicate, n.type == object_type,
            n.name == '*', n.wildcard != ''))}
        hits: list[tuple[int, int]] = []
        if wild:
            by_chunk = self._by_chunk(wild, self.layout.out_bits)
            keys = ((s, c) for s in sources for c in sorted(by_chunk))
            for rows in self._by_keys((_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                                      (_OUT.c.subject_id, _OUT.c.chunk), keys):
                for s, chunk, body in rows:
                    mask = decode_bits(body, self.layout)
                    base = chunk << self.layout.out_bits
                    hits += [(s, base + y) for y in by_chunk[chunk] if mask >> y & 1]
        concrete = self._reached_concrete(sources, object_type, predicate)
        # By id alone: with more conditions SQLite may walk every node of the family instead.
        names: dict[int, str] = {}
        for i, name, store_id, type_, of in core.rows_by_id(
                self.session, (n.id, n.name, n.store_id, n.type, n.predicate), n.id,
                sorted({o for _, o in concrete})):
            if (store_id, type_, of) == (self.store_id, object_type, predicate):
                names[i] = name
        for _, o in concrete:
            if o not in names:
                raise InvariantViolation(
                    f'reach_family holds {o}, which is no ({object_type}, {predicate}) node')
        names |= wild
        return [(s, o, names[o]) for s, o in sorted(concrete + hits)]

    def _reached_concrete(self, sources: Sequence[int], object_type: str, predicate: str
                          ) -> list[tuple[int, int]]:
        """``(source, concrete node)`` of one ``(type, predicate)``, through ``reach_where``."""
        w, width = _WHERE.c, self.layout.where_chunks
        leaf = '.' in predicate and predicate != '...'     # ``reach_where`` leaves these out
        if leaf:
            rows: Iterable[tuple] = ((s, c, body) for s, c, body in self._whole(
                (_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body), _OUT.c.subject_id, sources))
        else:
            keys = [(s, block * width + i) for s, block, mask in self._whole(
                (w.subject_id, w.block, w.chunks), w.subject_id, sources,
                w.type == object_type, w.predicate == predicate) for i in bits_of(mask)]
            rows = [tuple(r) for part in self._by_keys(
                (_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
                (_OUT.c.subject_id, _OUT.c.chunk), keys) for r in part]
            if len(rows) != len(keys):
                missing = sorted(set(keys) - {(s, c) for s, c, _ in rows})
                raise InvariantViolation(
                    f'reach_where names (subject, chunk) {missing[:3]}, which hold nothing')
        rows = [(s, c, decode_bits(body, self.layout)) for s, c, body in rows]
        f = _FAMILY.c
        family: dict[int, int] = {}
        for part in self._by_keys(
                (f.chunk, f.body), (f.store_id, f.chunk, f.type, f.predicate),
                ((self.store_id, c, object_type, predicate)
                 for c in sorted({c for _, c, _ in rows}))):
            family.update((c, decode_bits(body, self.layout)) for c, body in part)
        out = []
        for s, chunk, mask in rows:
            hit = mask & family.get(chunk, 0)
            if not leaf and chunk not in family:
                raise InvariantViolation(
                    f'reach_where names chunk {chunk} of {s}, which has no family')
            if not leaf and not hit:
                raise InvariantViolation(f'reach_where names chunk {chunk} of {s}, '
                                         'which reaches no node of the family')
            base = chunk << self.layout.out_bits
            out += [(s, base + y) for y in bits_of(hit)]
        return out
