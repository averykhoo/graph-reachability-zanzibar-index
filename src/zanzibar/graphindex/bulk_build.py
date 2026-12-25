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

**``PairRows`` is the only writer of pairs.** It takes what the builder said, a batch of objects
at a time. Another form of the closure is another class with the same method.

Everything happens in the caller's transaction, and nothing is committed here.
"""
# Provenance: TK-28; docs/tk28-streaming-builder-2026-12-25.md. It replaced the in-memory
# builder of docs/architecture/p13-bulk-build-design.md and r4bf-bulk-backfill-design.md.

from __future__ import annotations

import json
import pickle
import tempfile
from array import array
from typing import TYPE_CHECKING, Any, Iterable, Iterator, cast

from sqlmodel import Session, select

from zanzibar._autoflush import own_autoflush
from zanzibar.schema import RuleSet
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.setops import SetOps

from .closure_stream import ClosureBuilder, Fact, IdSet, Planes, everybody
from .core import load_rows, reserve_node_ids
from .invariants import note_bulk_load
from .models import Edge, Node, Residue, ResidueRef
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

    def pairs(self, node: int, planes: Planes, direct: dict[int, int] | None) -> None:
        self.of_nodes.add((node, planes, direct), len(planes[0]))

    def residue(self, node: int, relation: str, stars: list[tuple[str, str]], neg: IdSet,
                upos: IdSet, version: int) -> None:
        self.residues.add((node, relation, stars, neg, upos, version), len(neg) + len(upos))

    def restart(self) -> None:
        self.of_nodes.clear()
        self.residues.clear()

    def close(self) -> None:
        self.of_nodes.file.close()
        self.residues.file.close()


class PairRows:
    """Writes pairs as rows of ``zanzibar_edge``. ``ids`` turns the builder's node numbers into
    node ids."""

    COLUMNS = ('store_id', 'subject_id', 'object_id', 'direct_edge_count', 'indirect_edge_count',
               'derived')

    def __init__(self, session: Session, store_id: str, ids: array):
        self.session, self.store_id, self.ids = session, store_id, ids

    def write(self, batch: Iterable[PairsOfNode]) -> int:
        """Append the pairs of these nodes; how many there were."""
        return load_rows(self.session, cast(Any, Edge).__table__, self.COLUMNS, self._rows(batch))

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


def _write_nodes(session: Session, store_id: str, builder: ClosureBuilder) -> array:
    """Write every node; the id of each of the builder's node numbers (0: no such node)."""
    runs = reserve_node_ids(session, len(builder.exists))
    fresh = (i for first, last in runs for i in range(first, last + 1))
    # As narrow as the ids allow: this is one entry per node.
    wide = bool(runs) and runs[-1][1] > 2 ** 31 - 1
    ids = array('q' if wide else 'i', bytes((8 if wide else 4) * builder.n_numbers))

    def rows() -> Iterator[tuple]:
        for node, pred, type_, name, wildcard, implicit, references in builder.nodes():
            ids[node] = i = next(fresh)
            yield i, store_id, pred, type_, name, wildcard, implicit, references

    load_rows(session, cast(Any, Node).__table__,
              ('id', 'store_id', 'predicate', 'type', 'name', 'wildcard', 'implicit',
               'reference_count'), rows())
    return ids


def _write_residues(session: Session, store_id: str, ids: array, waiting: _Waiting) -> None:
    """Write the residues, and the reverse index over the subjects they name. This path goes past
    ``DeltaProcessor._store_residue``, so it owes the index itself: without it the code that
    releases a node believes that nothing names it."""
    for batch in waiting.batches():
        rows: list[tuple] = []
        refs: list[tuple] = []
        for node, relation, stars, neg, upos, version in batch:
            object_id = ids[node]
            blocked, listed = sorted(ids[s] for s in neg), sorted(ids[s] for s in upos)
            rows.append((store_id, object_id, relation, json.dumps(sorted(map(list, stars))),
                         json.dumps(blocked), json.dumps(listed), version))
            refs.extend((store_id, s, object_id) for s in sorted({*blocked, *listed}))
        load_rows(session, cast(Any, Residue).__table__,
                  ('store_id', 'object_node_id', 'relation', 'stars', 'neg', 'upos', 'version'),
                  rows)
        load_rows(session, cast(Any, ResidueRef).__table__,
                  ('store_id', 'subject_node_id', 'object_node_id'), refs)


@own_autoflush()
def bulk_build(session: Session, source_store_id: str, index_store_id: str,
               ruleset: RuleSet, schema_info: 'SchemaInfo', *,
               ops: SetOps | None = None) -> None:
    """Build the graph index ``index_store_id``, which must hold no graph state, from the stored
    tuples of ``source_store_id``, inside the caller's transaction. ``ops``: the sets to work
    with (default: ``pyroaring``'s where it is installed, builtin ones otherwise)."""
    # First, so that it holds the write lock on SQLite, and also for a build of nothing: a
    # REBUILD to nothing threw a closure away, and a reader that is not told keeps it.
    write_snapshot_marker(session, index_store_id)
    builder = ClosureBuilder(ruleset, schema_info, ops)
    builder.load(_facts(session, source_store_id))
    waiting = _WaitingClosure()
    try:
        builder.run(waiting)
        ids = _write_nodes(session, index_store_id, builder)
        del builder
        _write_residues(session, index_store_id, ids, waiting.residues)
        writer = PairRows(session, index_store_id, ids)
        for batch in waiting.of_nodes.batches():
            writer.write(cast(list[PairsOfNode], batch))
    finally:
        waiting.close()
    note_bulk_load(session, index_store_id)
