"""The bulk build of the graph index: the whole closure from the stored tuples, in one pass.

``closure_stream.ClosureBuilder`` works out who reaches what; this module reads the tuples for
it and writes the tables. The result is what the tuple-by-tuple load writes
(``build_index(..., bulk=False)``, the reference this is tested against): the same nodes with
the same reference counts, the same pairs with the same direct and path counts and the same
``derived`` flag, the same residues with their versions and reverse index. Two things differ:
the ids, and the outbox, which gets ONE ``SNAPSHOT`` row and not a row per pair. Nothing in the
library reads a build's rows, and an outside reader that starts before the build is refused
(``SnapshotRequired``) and told to take a snapshot.

**The order of the writes.** A pair points at two nodes, and what a node row says (its
reference count) is known only when everything is worked out. So what the builder says waits in a
temporary file until the nodes are written: as SETS, a few dozen bytes per object, not as rows.
Memory goes with the tuples and the nodes, never with the pairs; the file is gone when the build
ends, however it ends.

**Node ids** are chosen here, since the pairs need them, but they come from the table's own
counter (``core.py::reserve_node_ids``), so an id is never given to a second name.

**Two writers of pairs.** Each takes what the builder said, a batch of objects at a time, and
``finish`` ends it. ``PairRows`` writes rows of ``zanzibar_edge_v2`` and is the default.
``PairSetRows`` writes the four ``zanzibar_reach_*`` tables (``pairsets.py``), for a store that
is marked so or for ``bulk_build(pair_sets=True)``, and writes no edge row.

Everything happens in the caller's transaction, and nothing is committed here.
"""
# Provenance: TK-28; docs/tk28-streaming-builder-2026-12-25.md. It replaced the in-memory
# builder of docs/architecture/p13-bulk-build-design.md and r4bf-bulk-backfill-design.md.

from __future__ import annotations

import itertools
import json
import pickle
import tempfile
from array import array
from collections import defaultdict
from typing import TYPE_CHECKING, Any, Iterable, Iterator, cast

from sqlmodel import Session, col, select

from zanzibar._autoflush import own_autoflush
from zanzibar.schema import RuleSet
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.setops import SetOps

from . import pairform, pairsets, residuesets
from .closure_stream import ClosureBuilder, Fact, IdSet, Planes, everybody
from .core import load_rows, reserve_node_ids
from .invariants import InvariantViolation, note_bulk_load
from .models import Edge, IndexStore, Node, ReachFamily, ReachIn, ReachOut, ReachWhere, Residue, ResidueRef
from .outbox import write_snapshot_marker

if TYPE_CHECKING:
    from zanzibar.schema import SchemaInfo

#: Tuples fetched at a time.
_READ_ROWS = 10_000
#: A batch of the waiting file is closed at this many pairs or objects, whichever comes first.
_BATCH_PAIRS = 50_000
_BATCH_OBJECTS = 2_000
#: What may wait in memory before the file goes to disk.
_WAIT_IN_MEMORY = 16 << 20
#: ``PairSetRows``: rows of one table, and bytes of their bodies, that wait to be written; the
#: audiences and encoded rows it remembers; the audiences of one chunk before they are folded.
_SET_ROWS = 20_000
_SET_BYTES = 8 << 20
_AUDIENCES = 4096
_AUDIENCE_BYTES = 32 << 20
#: A build of this many nodes starts its ids where a row of ``reach_in`` starts, so that the
#: nodes numbered first (people among them) are not cut over two rows of every object.
_ALIGN_FROM = 1 << 16

#: ``(node, planes, direct counts, or None for a boolean relation)``, as ``Sink.pairs`` is told
PairsOfNode = tuple[int, Planes, dict[int, int] | None]


class _Waiting:
    """Things written once and read back once, in batches, in order. Pickle keeps a set that many
    objects of a batch share as one."""

    def __init__(self) -> None:
        self.file: Any = tempfile.SpooledTemporaryFile(max_size=_WAIT_IN_MEMORY)
        self.batch: list[tuple] = []
        self.pairs = 0

    def add(self, item: tuple, pairs: int) -> None:
        self.batch.append(item)
        self.pairs += pairs
        if self.pairs >= _BATCH_PAIRS or len(self.batch) >= _BATCH_OBJECTS:
            self._close_batch()

    def _close_batch(self) -> None:
        pickle.dump(self.batch, self.file, pickle.HIGHEST_PROTOCOL)
        self.batch, self.pairs = [], 0

    def batches(self) -> Iterator[list[tuple]]:
        self._close_batch()
        end = self.file.tell()
        self.file.seek(0)
        while self.file.tell() < end:
            yield pickle.load(self.file)

    def clear(self) -> None:
        self.file.close()
        self.__init__()     # type: ignore[misc]


class _WaitingClosure:
    """The builder's sink: keeps what it says until the nodes are written."""

    def __init__(self) -> None:
        self.of_nodes, self.residues = _Waiting(), _Waiting()
        self.order = array('I')     # the nodes of ``of_nodes``, as they wait

    def pairs(self, node: int, planes: Planes, direct: dict[int, int] | None) -> None:
        self.order.append(node)
        self.of_nodes.add((node, planes, direct), len(planes[0]))

    def residue(self, node: int, relation: str, stars: list[tuple[str, str]], neg: IdSet,
                upos: IdSet, version: int) -> None:
        self.residues.add((node, relation, stars, neg, upos, version), len(neg) + len(upos))

    def restart(self) -> None:
        self.of_nodes.clear()
        self.residues.clear()
        del self.order[:]

    def close(self) -> None:
        self.of_nodes.file.close()
        self.residues.file.close()


class PairRows:
    """Writes pairs as rows of ``zanzibar_edge_v2``. ``ids`` turns the builder's node numbers into
    node ids."""

    COLUMNS = ('store_id', 'subject_id', 'object_id', 'direct_edge_count', 'indirect_edge_count',
               'derived')

    def __init__(self, session: Session, store_id: str, ids: array):
        self.session, self.store_id, self.ids = session, store_id, ids

    def write(self, batch: Iterable[PairsOfNode]) -> int:
        """Append the pairs of these nodes; how many there were."""
        return load_rows(self.session, cast(Any, Edge).__table__, self.COLUMNS, self._rows(batch))

    def finish(self) -> None:
        """Nothing waits: ``write`` writes all of its batch."""

    def _rows(self, batch: Iterable[PairsOfNode]) -> Iterator[tuple]:
        store_id, ids = self.store_id, self.ids
        for node, planes, direct in batch:
            object_id = ids[node]
            if direct is None:
                for s in planes[0]:
                    yield store_id, ids[s], object_id, 1, 1, True
            elif len(planes) == 1:
                for s in planes[0]:
                    yield store_id, ids[s], object_id, direct.get(s, 0), 1, False
            else:
                paths = dict.fromkeys(everybody(planes), 0)
                for i, plane in enumerate(planes):
                    for s in plane:
                        paths[s] += 1 << i
                for s, n in paths.items():
                    yield store_id, ids[s], object_id, direct.get(s, 0), n, False


class _Rows:
    """Rows of one table that wait to be written together."""

    def __init__(self, session: Session, model: Any, columns: tuple[str, ...]):
        self.session, self.table, self.columns = session, model.__table__, columns
        self.rows: list[tuple] = []
        self.bytes = 0

    def add(self, row: tuple, size: int = 0) -> None:
        self.rows.append(row)
        self.bytes += size
        if len(self.rows) >= _SET_ROWS or self.bytes >= _SET_BYTES:
            self.send()

    def send(self) -> None:
        load_rows(self.session, self.table, self.columns, self.rows)
        self.rows, self.bytes = [], 0


class _Audience:
    """One set of subjects, as ids, with what was worked out about it."""

    __slots__ = ('ids', 'bodies')

    def __init__(self, ids: pairsets.BitMap):
        self.ids = ids
        self.bodies: list[tuple[int, bytes]] | None = None     # its ``reach_in`` rows, all direct


class PairSetRows:
    """Writes pairs as the sets of ``pairsets.py``, into its four tables.

    ``reach_in`` is one row or a few for each object, written from the builder's sets.
    ``reach_out`` turns the pairs round, and needs no sort: the caller gives the nodes rising
    ids in the order ``write`` hears of them, so the objects of one chunk come together and the
    chunk is written when the next begins. One chunk of 4,096 objects is open at a time, and
    one block of ``reach_where``. An id out of that order raises.

    ``families``: ``{(chunk, type, predicate): bits}`` of the concrete nodes written."""

    def __init__(self, session: Session, store_id: str, ids: array,
                 families: dict[tuple[int, str, str], int]):
        self.store_id, self.ids, self.families = store_id, ids, families
        self.layout = pairsets.LAYOUT
        self.in_rows = _Rows(session, ReachIn, ('object_id', 'chunk', 'body'))
        self.out_rows = _Rows(session, ReachOut, ('subject_id', 'chunk', 'body'))
        self.where_rows = _Rows(session, ReachWhere,
                                ('subject_id', 'type', 'predicate', 'block', 'chunks'))
        self.family_rows = _Rows(session, ReachFamily,
                                 ('store_id', 'chunk', 'type', 'predicate', 'body'))
        # what ``reach_where`` lists, by chunk
        self.listed: dict[int, list[tuple[tuple[str, str], int]]] = defaultdict(list)
        for (chunk, type_, predicate), bits in families.items():
            if not pairsets._is_leaf(predicate):
                self.listed[chunk].append(((type_, predicate), bits))
        self.known: dict[bytes, _Audience] = {}
        self.known_bytes = 0
        self.chunk = -1                                     # the open chunk of object ids
        self.open: dict[bytes, list] = {}                   # audience -> [ids, object bits]
        self.open_bytes = 0
        self.reached: dict[int, int] = defaultdict(int)     # subject -> object bits, folded
        self.block = -1
        self.where: dict[tuple[int, str, str], int] = defaultdict(int)

    def write(self, batch: Iterable[PairsOfNode]) -> None:
        for node, planes, direct in batch:
            self._object(self.ids[node], planes, direct)

    def finish(self) -> None:
        """Write what is still open, and the families."""
        self._close_chunk()
        self._close_block()
        for (chunk, type_, predicate), bits in sorted(self.families.items()):
            self.family_rows.add((self.store_id, chunk, type_, predicate,
                                  pairsets.encode_bits(bits, self.layout)))
        for rows in (self.in_rows, self.out_rows, self.where_rows, self.family_rows):
            rows.send()

    def _ids_of(self, nodes: Iterable[int]) -> pairsets.BitMap:
        return pairsets.BitMap(map(self.ids.__getitem__, nodes))

    def _object(self, object_id: int, planes: Planes, direct: dict[int, int] | None) -> None:
        nodes = pairsets.BitMap(everybody(planes))
        key = nodes.serialize()
        audience = self.known.get(key)
        if audience is None:
            if len(self.known) >= _AUDIENCES or self.known_bytes >= _AUDIENCE_BYTES:
                self.known.clear()
                self.known_bytes = 0
            audience = self.known[key] = _Audience(self._ids_of(nodes))
            self.known_bytes += 2 * len(key)
        self._add_in(object_id, audience, nodes, planes, direct)
        self._add_out(object_id, key, audience.ids)

    def _add_in(self, object_id: int, audience: _Audience, nodes: pairsets.BitMap,
                planes: Planes, direct: dict[int, int] | None) -> None:
        # ``direct`` None: a boolean relation, whose every pair is one direct edge and one path.
        all_direct = direct is None or (len(direct) == len(nodes)
                                        and max(direct.values()) == 1)
        if all_direct and len(planes) == 1:
            if audience.bodies is None:
                audience.bodies = [(c, pairsets.encode_in(pairsets.InRow(m, m.copy())))
                                   for c, m in self._cut(audience.ids)]
                self.known_bytes += sum(len(b) for _, b in audience.bodies)
            for chunk, body in audience.bodies:
                self.in_rows.add((object_id, chunk, body), len(body))
            return
        linked = audience.ids
        directs: list = []
        if direct is not None and not all_direct:
            if len(direct) != len(nodes):
                linked = self._ids_of(direct)
            over = [(s, n - 1) for s, n in direct.items() if n > 1]
            for i in range(max((n for _, n in over), default=0).bit_length()):
                directs.append(self._ids_of(s for s, n in over if n >> i & 1))
        # The builder's planes hold the count, the row's (count - 1): take one off every member.
        paths: list = []
        if len(planes) > 1:
            borrow = nodes
            for plane in planes:
                plane = pairsets.BitMap(plane)
                paths.append(self._ids_of(plane ^ borrow))
                borrow = borrow - plane
        for chunk, members in self._cut(audience.ids):
            base = chunk << self.layout.in_bits
            span = (base, base + (1 << self.layout.in_bits))
            here = [_within(p, span) for p in paths]
            there = [_within(q, span) for q in directs]
            while here and not here[-1]:
                here.pop()
            while there and not there[-1]:
                there.pop()
            body = pairsets.encode_in(pairsets.InRow(members, _within(linked, span), here, there))
            self.in_rows.add((object_id, chunk, body), len(body))

    def _cut(self, ids: pairsets.BitMap) -> Iterator[tuple[int, pairsets.BitMap]]:
        """``(chunk of subject ids, the offsets in it)`` of a set that is not empty."""
        bits = self.layout.in_bits
        chunk, last = ids.min() >> bits, ids.max() >> bits
        if chunk == last:
            yield chunk, ids.shift(-(chunk << bits)) if chunk else ids
            return
        while True:
            base = chunk << bits
            yield chunk, _within(ids, (base, base + (1 << bits)))
            if chunk == last:
                return
            chunk = ids[ids.rank(base + (1 << bits) - 1)] >> bits      # the next that has any

    def _add_out(self, object_id: int, key: bytes, subjects: pairsets.BitMap) -> None:
        chunk, bit = object_id >> self.layout.out_bits, object_id & (1 << self.layout.out_bits) - 1
        if chunk != self.chunk:
            if chunk < self.chunk:
                raise InvariantViolation(f'bulk_build: object {object_id} came after its chunk '
                                         f'was written')
            self._close_chunk()
            self.chunk = chunk
        held = self.open.get(key)
        if held is None:
            if self.open_bytes >= _AUDIENCE_BYTES:
                self._fold()
            self.open[key] = [subjects, 1 << bit]
            self.open_bytes += 2 * len(key)
        else:
            held[1] |= 1 << bit

    def _fold(self) -> None:
        """Turn the open audiences round, into the objects of each subject."""
        reached = self.reached
        for subjects, objects in self.open.values():
            for s in subjects:
                reached[s] |= objects
        self.open.clear()
        self.open_bytes = 0

    def _close_chunk(self) -> None:
        self._fold()
        if not self.reached:
            return
        block, i = divmod(self.chunk, self.layout.where_chunks)
        if block != self.block:
            self._close_block()
            self.block = block
        listed, here = self.listed.get(self.chunk, []), 1 << i
        # Many subjects reach the same objects of a chunk: each such set is encoded once.
        seen: dict[int, tuple[bytes, list[tuple[str, str]]]] = {}
        for s in sorted(self.reached):
            objects = self.reached[s]
            got = seen.get(objects)
            if got is None:
                got = seen[objects] = (pairsets.encode_bits(objects, self.layout),
                                       [family for family, bits in listed if bits & objects])
            body, families = got
            self.out_rows.add((s, self.chunk, body), len(body))
            for type_, predicate in families:
                self.where[s, type_, predicate] |= here
        self.reached.clear()

    def _close_block(self) -> None:
        for (s, type_, predicate), chunks in sorted(self.where.items()):
            self.where_rows.add((s, type_, predicate, self.block, chunks))
        self.where.clear()


def _within(ids: pairsets.BitMap, span: tuple[int, int]) -> pairsets.BitMap:
    """The members of ``ids`` in ``range(*span)``, as offsets from its start."""
    return (ids & pairsets.BitMap(range(*span))).shift(-span[0])


def _facts(session: Session, source_store_id: str) -> Iterable[Fact]:
    """The stored tuples in id order, a few at a time, without ORM objects."""
    return cast(Iterable[Fact], session.exec(
        # sqlmodel's select() overload stubs stop at four columns; six is valid at runtime
        select(RelationTuple.subject_predicate, RelationTuple.subject_type,  # type: ignore[call-overload]
               RelationTuple.subject_name, RelationTuple.relation, RelationTuple.object_type,
               RelationTuple.object_name)
        .where(RelationTuple.store_id == source_store_id)
        .order_by(RelationTuple.id)
        .execution_options(yield_per=_READ_ROWS)))


def _write_nodes(session: Session, store_id: str, builder: ClosureBuilder,
                 told: array | None = None,
                 families: dict[tuple[int, str, str], int] | None = None) -> array:
    """Write every node; the id of each of the builder's node numbers (0: no such node).

    ``told`` and ``families`` are for ``PairSetRows``. ``told``: the nodes that have pairs, in
    the order they wait; they take the highest ids, rising in that order, after all the others.
    ``families`` is filled with the concrete ids written."""
    count, layout = len(builder.exists), pairsets.LAYOUT
    align = 1 << layout.in_bits if told is not None and count >= _ALIGN_FROM else 1
    runs = reserve_node_ids(session, count + align - 1)
    # Another session that draws meanwhile can leave a gap over the aligned id (PostgreSQL).
    while align > 1 and (short := count - _from_aligned(runs, align)) > 0:
        runs += reserve_node_ids(session, short + align - 1)
    reserved = (i for first, last in runs for i in range(first, last + 1))
    fresh = itertools.dropwhile(lambda i: i % align, reserved)
    # As narrow as the ids allow: this is one entry per node.
    wide = bool(runs) and runs[-1][1] > 2 ** 31 - 1
    ids = array('q' if wide else 'i', bytes((8 if wide else 4) * builder.n_numbers))
    order: Iterable[int] | None = None
    if told is not None:
        # Those without pairs are only subjects: in number order, which keeps a family together.
        order = itertools.chain(sorted(builder.exists - builder.new(told)), told)

    def rows() -> Iterator[tuple]:
        for node, pred, type_, name, wildcard, implicit, references in builder.nodes(order):
            ids[node] = i = next(fresh)
            if families is not None and not wildcard:
                families[i >> layout.out_bits, type_, pred] |= 1 << (i & (1 << layout.out_bits) - 1)
            yield i, store_id, pred, type_, name, wildcard, implicit, references

    load_rows(session, cast(Any, Node).__table__,
              ('id', 'store_id', 'predicate', 'type', 'name', 'wildcard', 'implicit',
               'reference_count'), rows())
    return ids


def _from_aligned(runs: list[tuple[int, int]], align: int) -> int:
    """How many ids of ``runs`` there are from the first multiple of ``align`` among them."""
    start = next((s for first, last in runs if (s := first + -first % align) <= last), None)
    return 0 if start is None else sum(max(0, last - max(first, start) + 1)
                                       for first, last in runs)


def _write_residues(session: Session, store_id: str, ids: array, waiting: _Waiting,
                    families: dict[tuple[int, str, str], int] | None = None) -> None:
    """Write the residues, and the reverse index over the subjects they name. This path goes past
    ``DeltaProcessor._store_residue``, so it owes the index itself: without it the code that
    releases a node believes that nothing names it. ``families`` (of a set store, as
    ``_write_nodes`` filled it) says to write the index as sets (``residuesets.py``)."""
    sets = None if families is None else residuesets.Collected()
    bits = pairsets.LAYOUT.out_bits
    of_chunk: dict[int, list[tuple[str, str, int]]] = defaultdict(list)
    for (chunk, type_, predicate), mask in (families or {}).items():
        of_chunk[chunk].append((type_, predicate, mask))
    for batch in waiting.batches():
        rows: list[tuple] = []
        refs: list[tuple] = []
        for node, relation, stars, neg, upos, version in batch:
            object_id = ids[node]
            blocked, listed = sorted(ids[s] for s in neg), sorted(ids[s] for s in upos)
            rows.append((store_id, object_id, relation, json.dumps(sorted(map(list, stars))),
                         json.dumps(blocked), json.dumps(listed), version))
            if sets is None:
                refs.extend((store_id, s, object_id) for s in sorted({*blocked, *listed}))
                continue
            bit = object_id & (1 << bits) - 1
            type_, = (t for t, p, mask in of_chunk[object_id >> bits]
                      if p == relation and mask >> bit & 1)
            sets.add(object_id, type_, relation, (stars, blocked, listed))
        load_rows(session, cast(Any, Residue).__table__,
                  ('store_id', 'object_node_id', 'relation', 'stars', 'neg', 'upos', 'version'),
                  rows)
        load_rows(session, cast(Any, ResidueRef).__table__,
                  ('store_id', 'subject_node_id', 'object_node_id'), refs)
    if sets is not None:
        sets.write(session, store_id)


@own_autoflush()
def bulk_build(session: Session, source_store_id: str, index_store_id: str,
               ruleset: RuleSet, schema_info: 'SchemaInfo', *,
               ops: SetOps | None = None, pair_sets: bool | None = None) -> None:
    """Build the graph index ``index_store_id``, which must hold no graph state, from the stored
    tuples of ``source_store_id``, inside the caller's transaction. ``ops``: the sets to work
    with (default: ``pyroaring``'s where it is installed, builtin ones otherwise).
    The pairs are written as ``PairSetRows`` does, and the store's row is marked so
    (``pairform.py``); checks, lookups and writes go by that mark. A store without a row, or one
    marked for rows, gets edge rows. ``pair_sets`` is for the tests: ``True`` marks sets on a
    row that must exist, ``False`` marks rows. The mark and the pairs written always agree."""
    # First, so that it holds the write lock on SQLite, and also for a build of nothing: a
    # REBUILD to nothing threw a closure away, and a reader that is not told keeps it.
    write_snapshot_marker(session, index_store_id)
    mark = session.execute(select(col(IndexStore.description)).where(
        col(IndexStore.id) == index_store_id)).scalar()
    if pair_sets is None:
        pair_sets = pairform.adopt_sets(session, index_store_id, mark)
    elif pair_sets:
        pairform.set_form(session, index_store_id, sets=True)
    elif mark is not None:
        pairform.set_form(session, index_store_id, sets=False)
    builder = ClosureBuilder(ruleset, schema_info, ops)
    builder.load(_facts(session, source_store_id))
    waiting = _WaitingClosure()
    try:
        builder.run(waiting)
        families: dict[tuple[int, str, str], int] = defaultdict(int)
        ids = _write_nodes(session, index_store_id, builder,
                           *((waiting.order, families) if pair_sets else ()))
        del builder
        _write_residues(session, index_store_id, ids, waiting.residues,
                        families if pair_sets else None)
        writer = (PairSetRows(session, index_store_id, ids, families) if pair_sets
                  else PairRows(session, index_store_id, ids))
        for batch in waiting.of_nodes.batches():
            writer.write(cast(list[PairsOfNode], batch))
        writer.finish()
    finally:
        waiting.close()
    note_bulk_load(session, index_store_id)
