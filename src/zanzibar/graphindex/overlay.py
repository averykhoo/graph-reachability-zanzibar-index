"""One write of the graph index, worked out in memory and sent to the database once.

``Overlay`` holds the rows one write call has read and the rows it has changed: closure pairs,
nodes, residues and outbox rows. Every read of the write goes through it, so the write sees its
own changes although the database has not got them yet. When the call ends, everything goes out
in a few statements, one for each kind of row and change, whatever the number of rows.

* ``ReachabilityIndex._write_call`` opens one, after the store lock is taken. A call inside a
  call shares it. It is kept in ``session.info`` under the store id, so two sessions, or two
  stores on one session, never see each other's rows.
* It asks for BLOCKS, people x objects, never for one pair after another. The caller names the
  ids it is going to need, all together, and what was read once is not read again.
* Stored pairs are read and written only through ``pairstore.RowPairs``, or through
  ``pairwrites.SetWrites`` on a store that keeps them as compressed sets. Both answer with what
  the database holds, so a read here corrects its answer by the changes that wait, or sends
  them first.
* A pair, a node or a residue that was not read yet is read when it is asked for, except inside
  ``closed()``: there it raises ``UndeclaredRead``. The delta processor evaluates ``and`` /
  ``but not`` inside ``closed()``, so an operand it forgot to name is an error, never a "no".
* At most ``PAIRS_IN_MEMORY`` changed pairs wait at a time. Before a larger change the ones
  waiting are sent, and a block that is larger by itself is cut into pieces.
* A statement that somebody else runs on the same ``Session`` while a call is open (a listener
  of the caller's, a method that does not know the overlay) finds the rows in the database:
  they are sent first.
* A call that ends with an ordinary exception sends what was finished before it, as if each
  edge had been written at once. A change that was cut off half way is dropped, and the
  session's commit then refuses with ``InterruptedWrite`` until it is rolled back.
"""
# Provenance: docs/tk349-seam-in-src-2026-12-25.md (what was built, the
# measurements, and where the plan is).

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple, cast

from sqlalchemy import String, event, func, insert, literal, select, tuple_, union_all
from sqlalchemy.orm.attributes import set_committed_value
from sqlmodel import Session

from zanzibar._interrupt import poison

from . import core, pairform, pairstore, pairwrites, residuesets
from .invariants import (InvariantViolation, note_edge_flips, note_implicit, note_node_writes,
                         note_residue_writes, watches_residues)
from .models import DeltaOutbox, IndexEntity, Node, Residue, ResidueRef
from .outbox import _outbox_chunk, outbox_watermark

#: At most this many changed closure pairs wait in memory; a larger change is sent in pieces.
#: Four times as many may be held that were only read.
PAIRS_IN_MEMORY = 50_000

#: ``Overlay.hear`` gives the flips in chunks of at most this many, and of the pair bound.
OUTBOX_ROWS_AT_A_TIME = 5_000

NodeKey = tuple[str, str, str, str]              # (predicate, type, name, wildcard)

_OVERLAYS = 'zanzibar_overlays'                  # ``session.info`` key: {store id: open overlay}
_LISTENS = 'zanzibar_overlay_listens'            # ``session.info`` key: listeners installed
_CHANGES = 'zanzibar_overlay_changes'            # ``session.info`` key: ``rows_changed``
_NEW = 1 << 62                                   # order numbers of rows without an id start here

_node: Any = Node.__table__                      # type: ignore[attr-defined]
_residue: Any = Residue.__table__                # type: ignore[attr-defined]
_ref: Any = ResidueRef.__table__                 # type: ignore[attr-defined]
_entity: Any = IndexEntity.__table__             # type: ignore[attr-defined]
_outbox: Any = DeltaOutbox.__table__             # type: ignore[attr-defined]


class UndeclaredRead(InvariantViolation):
    """The evaluation of a derived relation asked for a row that was not read beforehand. A
    missing row there would count as "not a member", so it is an error."""


class Flip(NamedTuple):
    """One pair that became reachable or stopped being so: what an outbox row says."""
    action: str
    subject_node_id: int
    object_node_id: int
    subject_predicate: str
    subject_type: str
    subject_name: str
    object_predicate: str
    object_type: str
    object_name: str


class Pair:
    """One closure row: subject and object id, direct count, path count, derived flag. The
    ``*0`` fields are what the database holds NOW (0 paths: no row), whatever is to become of it:
    only a ``send`` changes them, and every count that corrects one of the database rests on it.
    ``again``: the pair went and came back, so its stored row is to make way for a new one."""
    __slots__ = ('id', 's', 'o', 'd', 'n', 'v', 'd0', 'n0', 'v0', 'at', 'again')

    def __init__(self, id: int | None, s: int, o: int, d: int, n: int, v: bool, at: int):
        self.id, self.s, self.o, self.at = id, s, o, at
        self.d, self.n, self.v = d, n, v
        self.d0, self.n0, self.v0 = (0, 0, False) if id is None else (d, n, v)
        self.again = False


class Record:
    """One residue. Without a member it stands for "no row"."""
    __slots__ = ('stars', 'neg', 'upos', 'version', 'relation', 'stored')

    def __init__(self, stars: frozenset = frozenset(), neg: frozenset[int] = frozenset(),
                 upos: frozenset[int] = frozenset(), version: int = 0, relation: str = '',
                 stored: bool = False):
        self.stars, self.neg, self.upos = stars, neg, upos
        self.version, self.relation, self.stored = version, relation, stored

    @property
    def empty(self) -> bool:
        return not (self.stars or self.neg or self.upos)


def _open_ones(session: Session) -> list[Overlay]:
    # One of an earlier transaction can be left over when two interrupts cut a call off.
    return [m for m in session.info.get(_OVERLAYS, {}).values()
            if m.txn is session.get_transaction()]


def opened(session: Session, store_id: str) -> Overlay | None:
    """The overlay of the write call under way on this store and session."""
    overlays = session.info.get(_OVERLAYS)
    m = overlays.get(store_id) if overlays else None
    return m if m is not None and m.txn is session.get_transaction() else None


def rows_changed(session: Session) -> int:
    """Goes up before every change an overlay of this session takes into memory, and never
    down: two equal readings mean that no row was changed in between (TK-357)."""
    return session.info.get(_CHANGES, 0)


def refuse_open(session: Session) -> None:
    """Rows of the open calls were undone under them (a SAVEPOINT rolled back inside): what
    they hold in memory is wrong, so each ends as a half made edge does, refusing the commit."""
    for m in _open_ones(session):
        m.partial = True


def _before_statement(state: Any) -> None:
    """Somebody runs a statement on the session while a call is open: the database must hold
    the rows that wait, and after a write of theirs nothing we have read can be relied on."""
    for m in _open_ones(state.session):
        if not m._ours:
            m.foreign += 1
            m.send()
            if not state.is_select:
                m.forget()
                m.mark = None                    # it can have written outbox rows of its own


def _before_commit(session: Session) -> None:
    for m in _open_ones(session):
        if m.waiting:
            raise InvariantViolation(
                f'commit inside an open write call of store {m.store_id!r}: '
                f'{len(m.changed)} closure rows were not sent yet')


@contextmanager
def write_call(session: Session, store_id: str, *, sets: bool) -> Iterator[Overlay]:
    """The overlay of one write call, sent when the ``with`` block ends. The
    caller holds the store lock, has asked ``opened`` first, and says as ``sets`` what the
    locked store row said: whether its pairs are compressed sets."""
    if session.new or session.dirty or session.deleted:
        session.flush()                          # what is read below must see these rows
    if _LISTENS not in session.info:
        event.listen(session, 'do_orm_execute', _before_statement)
        event.listen(session, 'before_commit', _before_commit, insert=True)
        session.info[_LISTENS] = True
    m = Overlay(session, store_id, sets=sets)
    overlays = session.info.setdefault(_OVERLAYS, {})
    overlays[store_id] = m
    try:
        try:
            yield m
        except Exception as exc:
            if not (m.torn or m.partial):
                try:
                    m.send()
                except Exception as late:
                    exc.add_note(f'zanzibar: sending the rows finished before this error also '
                                 f'failed: {type(late).__name__}: {late}')
            raise
        m.send()
    finally:
        # Also after an interrupt: whatever still waits is lost, so the commit must refuse.
        if overlays.get(store_id) is m:
            del overlays[store_id]
        if m.waiting:
            m.drop()


class Overlay:
    """See the module docstring."""

    def __init__(self, session: Session, store_id: str, *, sets: bool = False):
        self.session, self.store_id = session, store_id
        self.sets = sets                                  # pairs are compressed sets
        self.form_epoch = pairform.form_epoch(session, store_id)
        self.txn = session.get_transaction()
        self.bound = PAIRS_IN_MEMORY
        # -- closure pairs --
        self.pairs: pairstore.RowPairs | pairwrites.SetWrites = (   # the only way to them
            pairwrites.SetWrites(session, store_id) if sets
            else pairstore.RowPairs(session, store_id))
        self.by_s: dict[int, dict[int, Pair]] = {}
        self.by_o: dict[int, dict[int, Pair]] = {}
        self.full_s: set[int] = set()                    # every row from this subject is here
        self.full_o: set[int] = set()                    # every row to this object is here
        self.direct_o: set[int] = set()                  # every DIRECT row to this object is
        self.asked: dict[int, list[Collection[int]]] = {}     # object -> sets of subjects read
        self.changed: dict[tuple[int, int], Pair] = {}
        self.held = 0                                    # pairs in memory
        self.most_paths = 0                              # no pair in memory ever had more
        self._order = _NEW
        # -- nodes --
        self.cache: dict[NodeKey, Node | None] = {}      # None: there is no such node
        self.nodes: dict[int, Node | None] = {}
        self.names: dict[int, NodeKey | None] = {}
        self.node_was: dict[int, tuple[int, bool]] = {}  # (reference count, implicit) stored
        self.node_now: dict[int, tuple[int, bool]] = {}  # the same, waiting
        self.dead: dict[int, Node] = {}                  # waiting to be deleted
        self.killed: set[int] = set()                    # every node this call removed
        self.dead_keys: set[NodeKey] = set()
        self.made: set[int] = set()                      # created since the last ``send``
        self.entities: dict[tuple[str, str], dict[int, Node]] = {}
        self.instances: dict[str, list[str]] = {}
        # -- residues --
        self.records: dict[int, Record] = {}
        self.records_changed: set[int] = set()
        self.reborn: list[int] = []                      # emptied and filled again: a new row
        self.recorded_now: dict[int, set[int]] = {}      # subject -> CHANGED residues naming it
        # -- answers of the database about what it stores, good until the next ``send`` --
        self.recorder: dict[int, tuple[int | None, int | None]] = {}
        self.names_dead: dict[int, bool] = {}            # object -> its residue names a dead node
        self.out_direct: dict[int, int] = {}
        self.in_direct: dict[int, int] = {}               # sets: direct pairs that end here
        self.sizes_o: dict[int, int] = {}
        self.sizes_s: dict[int, int] = {}
        self.reached: dict[tuple[int, str, str], dict[int, str]] = {}
        self.alike: set[int] = set()                     # node ids likely to be asked about too
        # -- outbox --
        self.flips: list[tuple[int, int, bool]] = []
        self.heard = 0                                   # flips the cascade has seen
        self.heard_id: int | None = None                 # outbox id it has seen; None: no cascade
        self.mark: int | None = None                     # ``watermark`` before the first flip
        self.unheard_rows = False                        # rows above ``heard_id`` may exist
        # -- state --
        self.torn = False                                # cut off inside one change of memory
        self.partial = False                             # an edge is not finished
        self.epoch = 0                                   # goes up when reads are forgotten
        self.sends = self.foreign = self.most_waiting = self.most_held = 0
        self._ours = 0
        self._closed = 0

    # ------------------------------------------------------------------ #
    # Statements of our own
    # ------------------------------------------------------------------ #

    @contextmanager
    def ours(self) -> Iterator[None]:
        """Statements on the session that know about the rows waiting here."""
        self._ours += 1
        try:
            yield
        finally:
            self._ours -= 1

    @contextmanager
    def closed(self) -> Iterator[None]:
        """Everything read in here must have been read before."""
        self._closed += 1
        try:
            yield
        finally:
            self._closed -= 1

    def _changing(self) -> None:
        """A row is about to change. Every method that puts a row among those that wait
        (``_rows_wait``) or inserts one calls this first
        (``tests/test_tk357_cut_cascade.py``)."""
        info = self.session.info
        info[_CHANGES] = info.get(_CHANGES, 0) + 1

    def _reading(self, what: str, ids: Any) -> None:
        if self._closed:
            raise UndeclaredRead(f'{what} was never read: {sorted(ids)[:5]}')

    def _by_id(self, columns: tuple, key: Any, ids: Iterable[int], *more: Any,
               limit: int | None = None) -> list:
        return core.rows_by_id(self.session, columns, key, sorted(ids),
                               key.table.c.store_id == self.store_id, *more, limit=limit)

    # ------------------------------------------------------------------ #
    # Closure pairs: reading
    # ------------------------------------------------------------------ #

    def _add(self, rows: Iterable[Any]) -> None:
        by_s, by_o = self.by_s, self.by_o
        for i, s, o, d, n, v in rows:
            of_s = by_s.get(s)
            if of_s is None:
                of_s = by_s[s] = {}
            elif o in of_s:
                continue                                 # what is here is newer
            if n < 1:
                raise InvariantViolation(
                    f'a zero-count closure row is stored: node {s} -> node {o}')
            of_s[o] = p = Pair(i, s, o, d, n, bool(v), i)
            of_o = by_o.get(o)
            if of_o is None:
                of_o = by_o[o] = {}
            of_o[s] = p
            self.held += 1
            if n > self.most_paths:
                self.most_paths = n
        self.most_held = max(self.most_held, self.held)

    def read_into(self, objects: Iterable[int], at_most: int | None = None) -> bool:
        """Every pair that ends on one of ``objects``. With ``at_most``: False, and nothing
        kept, when there are more."""
        miss = set(objects) - self.full_o
        if miss:
            self._reading('who reaches a node', miss)
            rows = self.pairs.into(miss, limit=None if at_most is None else at_most + 1)
            if at_most is not None and len(rows) > at_most:
                return False
            self._add(rows)
            self.full_o |= miss
        return True

    def read_out(self, subjects: Iterable[int], at_most: int | None = None) -> bool:
        """Every pair that starts at one of ``subjects``; ``at_most`` as in ``read_into``."""
        miss = set(subjects) - self.full_s
        if miss:
            self._reading('what a node reaches', miss)
            limit = None if at_most is None else at_most + 1
            if self.sets and at_most is not None:
                # On sets a bounded read pays for the counts of every pair it then drops, so
                # the sizes are asked first.
                self.read_sizes((), miss)
                if sum(self.sizes_s[s] for s in miss) > at_most:
                    return False
                limit = None
            rows = self.pairs.out_of(miss, limit=limit)
            if at_most is not None and len(rows) > at_most:
                return False
            self._add(rows)
            self.full_s |= miss
        return True

    def read_direct(self, objects: Iterable[int]) -> None:
        """Every DIRECT edge that ends on one of ``objects``."""
        miss = set(objects) - self.full_o - self.direct_o
        if miss:
            self._reading('the stored edges to a node', miss)
            self._add(self.pairs.direct_into(miss))
            self.direct_o |= miss

    def read_block(self, subjects: Collection[int], objects: Iterable[int]) -> None:
        """Every pair of ``subjects`` x ``objects``."""
        open_s = frozenset(subjects) - self.full_s
        if not open_s:
            return
        want: dict[frozenset[int], list[int]] = {}
        for o in set(objects) - self.full_o:
            rest = open_s
            for asked in self.asked.get(o, ()):
                rest = rest.difference(asked)
            if rest:
                want.setdefault(rest, []).append(o)
        if not want:
            return
        self._reading('a pair', [(min(k), v[0]) for k, v in want.items()])
        for some, objs in want.items():
            self._add(self.pairs.block(some, objs))
            for o in objs:
                self.asked.setdefault(o, []).append(some)

    def anyone_reaches(self, objects: Iterable[int]) -> bool:
        """Whether a pair ends on any of these nodes."""
        objects = list(objects)
        return not self.read_into(objects, self.bound) or any(
            p.n > 0 for o in objects for p in self.by_o.get(o, {}).values())

    def pair(self, s: int, o: int) -> Pair | None:
        """The pair when ``s`` reaches ``o``."""
        p = self.by_s.get(s, {}).get(o)
        if p is None:
            self.read_block((s,), (o,))
            p = self.by_s.get(s, {}).get(o)
        return p if p is not None and p.n > 0 else None

    def into(self, o: int) -> list[Pair]:
        """The pairs that end on ``o``, the oldest first."""
        self.read_into((o,))
        return sorted((p for p in self.by_o.get(o, {}).values() if p.n > 0),
                      key=lambda p: p.at)

    def direct(self, o: int) -> list[Pair]:
        """The pairs with a direct edge that end on ``o``, the oldest first."""
        self.read_direct((o,))
        return sorted((p for p in self.by_o.get(o, {}).values() if p.d > 0),
                      key=lambda p: p.at)

    def out(self, s: int) -> list[Pair]:
        """The pairs that start at ``s``, by object id."""
        self.read_out((s,))
        return sorted((p for p in self.by_s.get(s, {}).values() if p.n > 0),
                      key=lambda p: p.o)

    def paths_into(self, o: int) -> list[tuple[int, int]]:
        """``(subject, paths)`` of everything that reaches ``o``, the oldest pair first. More
        than the bound are read as two numbers each and not kept."""
        if self.read_into((o,), self.bound):
            return [(p.s, p.n) for p in self.into(o)]
        self.send()
        return self.pairs.paths_into(o)

    def paths_out(self, s: int) -> list[tuple[int, int]]:
        """``(object, paths)`` of everything ``s`` reaches, by object id; as ``paths_into``."""
        if self.read_out((s,), self.bound):
            return [(p.o, p.n) for p in self.out(s)]
        self.send()
        return self.pairs.paths_out_of(s)

    def holding(self, objects: Iterable[int], subjects: Collection[int] | None
                ) -> Iterator[tuple[int, int, int]]:
        """``(object, subject, direct count)`` of every pair on ``objects``, from any subject
        or only from ``subjects``."""
        objects = sorted(objects)
        if subjects is None:
            self.read_into(objects)
        else:
            self.read_block(subjects, objects)
        for o in objects:
            of_o = self.by_o.get(o)
            if not of_o:
                continue
            if subjects is None or len(of_o) <= len(subjects):
                for s, p in of_o.items():
                    if p.n > 0 and (subjects is None or s in subjects):
                        yield o, s, p.d
            else:
                for s in subjects:
                    q = of_o.get(s)
                    if q is not None and q.n > 0:
                        yield o, s, q.d

    # -- sets over rows that were read, for the evaluation of blocks (``blocks.py``) --

    def require(self, subjects: set[int], objects: Iterable[int]) -> None:
        """Every pair of ``subjects`` x ``objects`` was read, so that one which is not here
        does not exist; otherwise ``UndeclaredRead``. ``from_among`` and ``to_among`` rest on it."""
        open_s = subjects - self.full_s
        for o in objects:
            if o in self.full_o:
                continue
            rest = open_s
            for asked in self.asked.get(o, ()):
                rest = rest.difference(asked)
            if rest:
                raise UndeclaredRead(f'who reaches node {o} was never read for {sorted(rest)[:5]}')

    def from_among(self, o: int, subjects: set[int], *, direct: bool = False) -> set[int]:
        """Those of ``subjects`` with a path (``direct``: an edge) to ``o``. After ``require``."""
        of_o = self.by_o.get(o)
        if not of_o:
            return set()
        hit = of_o.keys() & subjects
        return ({s for s in hit if of_o[s].d > 0} if direct
                else {s for s in hit if of_o[s].n > 0})

    def to_among(self, s: int, objects: Iterable[int], *, direct: bool = False) -> set[int]:
        """Those of ``objects`` that ``s`` has a path (``direct``: an edge) to. After
        ``require``."""
        of_s = self.by_s.get(s)
        if not of_s:
            return set()
        hit = of_s.keys() & objects
        return ({o for o in hit if of_s[o].d > 0} if direct
                else {o for o in hit if of_s[o].n > 0})

    def direct_degrees(self, node_id: int) -> dict[int, int]:
        """How many direct edges join this node and each other one."""
        if node_id in self.full_s and node_id in self.full_o:
            rows = sorted((p for p in (*self.by_o.get(node_id, {}).values(),
                                       *self.by_s.get(node_id, {}).values()) if p.d > 0),
                          key=lambda p: p.at)
            pairs: Iterable[Any] = [(p.s, p.o, p.d) for p in rows]
        else:
            self.send()
            pairs = self.pairs.direct_touching(node_id)
        out: dict[int, int] = {}
        for s, o, d in pairs:
            other = s if o == node_id else o
            out[other] = out.get(other, 0) + d
        return out

    # -- counts, sums and names the database can give without the rows --

    def read_sizes(self, objects: Iterable[int], subjects: Iterable[int]) -> None:
        """How many pairs end on ``objects`` and start at ``subjects``, for those whose pairs
        are not here."""
        objects = set(objects) - self.full_o - self.sizes_o.keys()
        subjects = set(subjects) - self.full_s - self.sizes_s.keys()
        if not objects and not subjects:
            return
        objs, subs = sorted(objects), sorted(subjects)
        for side, node_id, many in self.pairs.sizes(objs, subs):
            (self.sizes_s if side else self.sizes_o)[node_id] = many
        for i in objs:
            self.sizes_o.setdefault(i, 0)
        for i in subs:
            self.sizes_s.setdefault(i, 0)

    def size_into(self, o: int) -> int:
        """How many pairs end on ``o``."""
        rows = self.by_o.get(o, {}).values()
        if o in self.full_o:
            return sum(1 for p in rows if p.n > 0)
        self.read_sizes((o,), ())
        return self.sizes_o[o] + sum((p.n > 0) - (p.n0 > 0) for p in rows)

    def size_out(self, s: int) -> int:
        """How many pairs start at ``s``."""
        rows = self.by_s.get(s, {}).values()
        if s in self.full_s:
            return sum(1 for p in rows if p.n > 0)
        self.read_sizes((), (s,))
        return self.sizes_s[s] + sum((p.n > 0) - (p.n0 > 0) for p in rows)

    def held_directly(self, node: Node) -> bool:
        """Whether a direct edge ends on ``node``. What the node leads to is not read. On rows:
        the edges it counts, less those that start there, which the database sums. On sets:
        whether more direct pairs end on it than are here, all of them taken away."""
        i = core.persisted_id(node)
        if any(p.d > 0 for p in self.by_o.get(i, {}).values()):
            return True
        if i in self.full_o or i in self.direct_o:
            return False
        mine = self.by_s.get(i, {}).values()
        if i in self.full_s:
            return node.reference_count > sum(p.d for p in mine)
        if isinstance(self.pairs, pairwrites.SetWrites):
            # Not the sum below: a node here can be a user with millions of pairs.
            if i not in self.in_direct:
                ids = ({i, *self.alike} - self.in_direct.keys() - self.full_o
                       - self.direct_o)
                self.in_direct.update(dict.fromkeys(ids, 0))
                self.in_direct.update(self.pairs.direct_counts_into(ids))
            # Every pair of ``by_o[i]`` has no direct edge left here, and one with ``d0`` is
            # among the stored ones counted.
            return self.in_direct[i] > sum(p.d0 > 0 for p in self.by_o.get(i, {}).values())
        if i not in self.out_direct:
            ids = {i, *self.alike} - self.out_direct.keys() - self.full_s
            self.out_direct.update(dict.fromkeys(ids, 0))
            for s, total in self.pairs.direct_sums_out(ids):
                self.out_direct[s] = int(total)
        return node.reference_count > self.out_direct[i] + sum(p.d - p.d0 for p in mine)

    def reach(self, sources: Iterable[int], object_type: str, predicate: str) -> None:
        """Read which ``(object_type, predicate)`` nodes each of ``sources`` reaches."""
        miss = {i for i in sources if (i, object_type, predicate) not in self.reached
                and i not in self.made}
        if not miss:
            return
        self._reading('the objects a node reaches', miss)
        for i in miss:
            self.reached[i, object_type, predicate] = {}
        for s, o, name in self.pairs.reached(miss, object_type, predicate):
            self.reached[s, object_type, predicate][o] = name

    def names_reached(self, source: int, object_type: str, predicate: str) -> list[str]:
        """The names ``reach`` found, with the changes that wait here."""
        self.reach((source,), object_type, predicate)
        found = dict(self.reached.get((source, object_type, predicate), {}))
        mine = [p for p in self.by_s.get(source, {}).values() if (p.n > 0) != (p.n0 > 0)]
        self.know(p.o for p in mine)
        for p in mine:
            name = self.names[p.o]
            if p.n == 0:
                found.pop(p.o, None)
            elif name is not None and (name[1], name[0]) == (object_type, predicate):
                found[p.o] = name[2]
        return [found[o] for o in sorted(found)]

    # ------------------------------------------------------------------ #
    # Closure pairs: changing
    # ------------------------------------------------------------------ #

    def room(self, pairs: int) -> None:
        """Make room for ``pairs`` more changed pairs: over the bound, send those waiting."""
        if self.changed and len(self.changed) + pairs > self.bound:
            self.send()
        if self.held + pairs > 4 * self.bound:
            self.send()
            self.forget()

    def breathe(self) -> None:
        """Between two pieces of work: let go of what was read when it has become a lot."""
        if self.held + len(self.names) > 4 * self.bound:
            self.send()
            self.forget()

    def _set(self, p: Pair, d: int, n: int, v: bool) -> None:
        """New counts for one pair, and its flip."""
        self._changing()
        if (n > 0) != (p.n > 0):
            self.flips.append((p.s, p.o, n > 0))
            if n > 0:
                p.again = p.n0 > 0                        # it comes back: a row of its own
                self._order += 1
                p.at = self._order
        p.d, p.n, p.v = d, n, v
        if n > self.most_paths:
            self.most_paths = n
        if n == 0 and p.n0 == 0:
            self.changed.pop((p.s, p.o), None)            # never stored
        else:
            self.changed[p.s, p.o] = p

    def _get(self, s: int, o: int) -> Pair:
        of_s = self.by_s.setdefault(s, {})
        p = of_s.get(o)
        if p is None:
            p = of_s[o] = self.by_o.setdefault(o, {})[s] = Pair(None, s, o, 0, 0, False, 0)
            self.held += 1
        return p

    @contextmanager
    def one_change(self) -> Iterator[None]:
        """Changes that only make sense together. Cut off inside, they are never sent, and what
        a ``send`` has written of them must be rolled back: ``partial`` then stays for the rest of
        the call, also for a caller that catches the failure and writes on."""
        was, self.partial = self.partial, True
        yield
        self.partial = was                               # not after an exception

    def _tearing(self) -> bool:
        """Start a change of memory. What to hand ``_done``: whether an earlier change was cut
        off, which no later one repairs."""
        was, self.torn = self.torn, True
        return was

    def _done(self, was: bool) -> None:
        self.torn = was
        self.most_waiting = max(self.most_waiting, len(self.changed))
        self.most_held = max(self.most_held, self.held)

    def change_direct(self, s: int, o: int, count: int, derived: bool) -> None:
        """``count`` more direct edges, each one path, on one pair."""
        self.room(1)
        self.read_block((s,), (o,))
        was = self._tearing()
        p = self._get(s, o)
        d, n = p.d + count, p.n + count
        if not (n >= d >= 0):
            raise InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
        # The flag follows the direct edge: a pair that only keeps a path is not a derived grant.
        self._set(p, d, n, d > 0 and (p.v or (derived and count > 0)))
        self._done(was)

    def change_block(self, subjects: list[tuple[int, int]], objects: list[tuple[int, int]],
                     sign: int) -> None:
        """``paths(subject) * paths(object) * sign`` more paths on every pair of a block of
        ``(id, paths)``. No direct edge is touched. The caller has made ``room``."""
        self.read_block([s for s, _ in subjects], [o for o, _ in objects])
        was = self._tearing()
        for s, by in subjects:
            for o, to in objects:
                p = self._get(s, o)
                n = p.n + by * to * sign
                if n < p.d or n < 0:
                    raise InvariantViolation(
                        f'I1 violated: closure row node {s} -> node {o} would have {p.d} direct '
                        f'edges and {n} paths')
                self._set(p, p.d, n, p.v and p.d > 0)
        self._done(was)

    def clear_block(self, subjects: list[int], objects: list[int]) -> None:
        """No path and no edge any more between the nodes of a block."""
        self.read_block(subjects, objects)
        was = self._tearing()
        for s in subjects:
            for o in objects:
                p = self.by_s.get(s, {}).get(o)
                if p is not None and p.n > 0:
                    self._set(p, 0, 0, False)
        self._done(was)

    def largest_stored(self, subjects: list[int], objects: list[int]) -> int:
        """The largest path count in a block, asked of the database. Nothing may wait."""
        return self.pairs.largest_paths(subjects, objects)

    # ------------------------------------------------------------------ #
    # Nodes
    # ------------------------------------------------------------------ #

    def _keep(self, n: Node) -> None:
        i = core.persisted_id(n)
        self.nodes[i] = n
        self.names[i] = key = (n.predicate, n.type, n.name, n.wildcard)
        self.cache[key] = n

    def _select_nodes(self, *where: Any) -> list[Node]:
        """Node objects, with the values stored now: an object the session has held since before
        the store lock may be out of date. Without the ones this call has removed."""
        with self.ours():
            found = list(self.session.execute(
                select(Node).where(_node.c.store_id == self.store_id, *where)
                .execution_options(populate_existing=True)).scalars())
        found = [n for n in found if n.id not in self.dead]
        for n in found:
            waits = self.node_now.get(core.persisted_id(n))
            if waits is not None:                        # what waits is newer than what is stored
                set_committed_value(n, 'reference_count', waits[0])
                set_committed_value(n, 'implicit', waits[1])
            self._keep(n)
        return found

    def load_nodes(self, ids: Iterable[int]) -> dict[int, Node]:
        """The live nodes with these ids."""
        ids = list(dict.fromkeys(ids))
        miss = [i for i in ids if i not in self.nodes]
        if miss:
            self._reading('a node', miss)
            size = core.IDS_PER_STATEMENT
            for k in range(0, len(miss), size):
                self._select_nodes(_node.c.id.in_(miss[k:k + size]))
            for i in miss:
                if self.nodes.setdefault(i, None) is None:
                    self.names.setdefault(i, None)
        return {i: n for i in ids if (n := self.nodes[i]) is not None}

    def node(self, node_id: int) -> Node | None:
        """The live node with this id."""
        return self.load_nodes((node_id,)).get(node_id)

    def find(self, keys: Iterable[NodeKey]) -> dict[NodeKey, Node]:
        """The live nodes with these ``(predicate, type, name, wildcard)`` keys. ``cache``
        remembers them, and the ones that do not exist."""
        keys, cache = list(dict.fromkeys(keys)), self.cache
        miss = [k for k in keys if k not in cache]
        if miss:
            self._reading('a node', miss)
            size = core.IDS_PER_STATEMENT // 4               # four parameters a key
            step = max(size, 1)
            if self.sets or len(miss) <= size:
                # A set store asks by whole keys only: with statistics SQLite finds the
                # product of predicates and names, below, by a prefix of the unique index.
                found = []
                for at in range(0, len(miss), step):
                    found += self._select_nodes(tuple_(
                        _node.c.predicate, _node.c.type, _node.c.name,
                        _node.c.wildcard).in_(miss[at:at + step]))
            else:                                            # predicates x names of each type
                found = []
                blocks: dict[tuple[str, str], tuple[set[str], set[str]]] = {}
                for p, t, n, w in miss:
                    predicates, names = blocks.setdefault((t, w), (set(), set()))
                    predicates.add(p)
                    names.add(n)
                size = core.IDS_PER_STATEMENT // 2
                for (t, w), (predicates, names) in blocks.items():
                    ps, ns = sorted(predicates), sorted(names)
                    for i in range(0, len(ps), size):
                        for j in range(0, len(ns), size):
                            found += self._select_nodes(
                                _node.c.type == t, _node.c.wildcard == w,
                                _node.c.predicate.in_(ps[i:i + size]),
                                _node.c.name.in_(ns[j:j + size]))
            for k in miss:
                cache.setdefault(k, None)
        return {k: have for k in keys if (have := cache[k]) is not None}

    def know(self, ids: Iterable[int]) -> None:
        """Read the keys of these nodes into ``names``, without the node objects."""
        miss = {i for i in ids if i not in self.names}
        if miss:
            self._reading('the name of a node', miss)
            columns = (_node.c.id, _node.c.predicate, _node.c.type, _node.c.name,
                       _node.c.wildcard)
            if self.sets:
                # By id alone, the store checked here: given hundreds of ids and the store,
                # SQLite walks every node of the store in the unique index (21 million at
                # full size, 4 s for one new issue).
                found: list = [r[:5] for r in core.rows_by_id(
                    self.session, (*columns, _node.c.store_id), _node.c.id, sorted(miss))
                    if r[5] == self.store_id]
            else:
                found = self._by_id(columns, _node.c.id, miss)
            for i, *key in found:
                self.names[i] = cast(NodeKey, tuple(key))
            for i in miss:
                self.names.setdefault(i, None)

    def gone(self, ids: Iterable[int]) -> list[int]:
        """The ids among these whose node does not exist (any more)."""
        ids = sorted(set(ids))
        self.know(ids)
        return [i for i in ids if i in self.killed or self.names[i] is None]

    def entity_nodes(self, entity_type: str, name: str) -> list[Node]:
        """The live concrete nodes of one entity, by id."""
        have = self.entities.get((entity_type, name))
        if have is None:
            self._reading('the nodes of an entity', [(entity_type, name)])
            have = {core.persisted_id(n): n for n in self._select_nodes(
                _node.c.type == entity_type, _node.c.name == name, _node.c.wildcard == '')}
            self.entities[entity_type, name] = have
        return [have[i] for i in sorted(have)]

    def nodes_of(self, entity_type: str, predicate: str | None = None) -> list[Node]:
        """The live concrete nodes of a type, or of one relation on it, by id."""
        self._reading('the nodes of a type', [entity_type])
        found = {core.persisted_id(n): n for n in self._select_nodes(
            _node.c.type == entity_type, _node.c.wildcard == '',
            *(() if predicate is None else (_node.c.predicate == predicate,)))}
        return [found[i] for i in sorted(found)]

    def names_of_shape(self, entity_type: str, predicate: str) -> list[str]:
        """The names of the live concrete nodes of one relation (or of bare entities)."""
        self._reading('the nodes of a type', [entity_type])
        return [n for i, n in self.session.connection().execute(
            select(_node.c.id, _node.c.name).where(
                _node.c.store_id == self.store_id, _node.c.type == entity_type,
                _node.c.predicate == predicate, _node.c.wildcard == ''))
            if i not in self.dead]

    def names_of_type(self, entity_type: str) -> list[str]:
        """The names of every live concrete node of a type."""
        have = self.instances.get(entity_type)
        if have is None:
            self._reading('the entities of a type', [entity_type])
            query = select(_node.c.id, _node.c.name).where(
                _node.c.store_id == self.store_id, _node.c.type == entity_type,
                _node.c.wildcard == '')
            have = sorted({n for i, n in self.session.connection().execute(query)
                           if n != '*' and i not in self.dead})
            self.instances[entity_type] = have
        return have

    def create(self, keys: Iterable[NodeKey], implicit: bool) -> list[Node]:
        """New nodes for keys that have none. They are inserted at once, for their ids, and
        reach nothing yet."""
        keys = list(dict.fromkeys(keys))
        if not self.dead_keys.isdisjoint(keys):
            self.send()                       # the row of the same key must go first
        self._changing()
        # On sets a node is two writes, its row and its place in its family: a raise between
        # them must not be committed, so it counts as a torn change.
        was = self._tearing() if self.sets else None
        self._name_entities(dict.fromkeys((t, n) for _p, t, n, w in keys if w == ''))
        # Not a flush: one that is interrupted leaves its cursor open for as long as the
        # transaction is remembered (``Mark``), and on SQLite the database locked with it.
        with self.ours():
            made = list(self.session.execute(
                # populate_existing: after a rolled back savepoint the session can still
                # hold an object with the id that SQLite now gives out again.
                insert(Node).returning(Node, sort_by_parameter_order=True)
                .execution_options(populate_existing=True),
                [{'store_id': self.store_id, 'predicate': p, 'type': t, 'name': n,
                  'wildcard': w, 'implicit': implicit} for p, t, n, w in keys]).scalars())
        note_node_writes(self.session, self.store_id, made, made=True)
        with self.ours():
            self.pairs.nodes_born(made)
        for node in made:
            i = core.persisted_id(node)
            self._keep(node)
            self.full_s.add(i)
            self.full_o.add(i)
            self.made.add(i)
            self.records[i] = Record()
            self._entity_changed(node, True)
        if was is not None:
            self._done(was)
        return made

    def _entity_changed(self, node: Node, alive: bool) -> None:
        """An entity got or lost a node: the lists by entity and by type follow."""
        if node.wildcard != '':
            return
        have = self.entities.get((node.type, node.name))
        if have is not None:
            if alive:
                have[core.persisted_id(node)] = node
            else:
                have.pop(core.persisted_id(node), None)
        if self.instances.pop(node.type, None) is not None:
            self.epoch += 1                   # a stored ``T:*`` parent now has other instances

    def _name_entities(self, entities: Iterable[tuple[str, str]]) -> None:
        """Give each ``(type, name)`` its ordinal (``IndexEntity``) before its first node. A name
        keeps its row for good, so ``last + 1`` was never used."""
        by_type: dict[str, list[str]] = {}
        for t, n in entities:
            by_type.setdefault(t, []).append(n)
        have: set[tuple[str, str]] = set()
        last: dict[str, int] = {}
        size, new = core.IDS_PER_STATEMENT // 4, []
        parts = [(t, names[i:i + size]) for t, names in by_type.items()
                 for i in range(0, len(names), size)]
        for i in range(0, len(parts), 3):                # the last ordinal and the names there are
            for e_type, name, most in self.session.connection().execute(union_all(*(
                    q for t, names in parts[i:i + 3] for q in (
                        select(_entity.c.type, _entity.c.name, _entity.c.ordinal).where(
                            _entity.c.store_id == self.store_id, _entity.c.type == t,
                            _entity.c.name.in_(names)),
                        select(literal(t, String), literal(None, String),
                               select(func.max(_entity.c.ordinal)).where(
                                   _entity.c.store_id == self.store_id, _entity.c.type == t)
                               .scalar_subquery()))))):
                if name is not None:
                    have.add((e_type, name))
                elif most is not None:
                    last[e_type] = most
        for t, names in by_type.items():
            for n in names:
                if (t, n) not in have:
                    last[t] = last.get(t, -1) + 1
                    new.append((self.store_id, t, n, last[t]))
        core.insert_rows(self.session, _entity, ('store_id', 'type', 'name', 'ordinal'), new)

    def set_node(self, node: Node, count: int = 0, implicit: bool | None = None) -> None:
        """``count`` more direct edges on ``node``; an implicit node without an edge goes. And,
        or, a new ``implicit`` flag."""
        i = core.persisted_id(node)
        total, flag = node.reference_count + count, node.implicit if implicit is None else implicit
        if total < 0:
            raise InvariantViolation('reference_count would go negative')
        self._changing()
        if count < 0 and total == 0 and flag:
            self.kill(node)
            return
        self.node_was.setdefault(i, (node.reference_count, node.implicit))
        # Not a change the session knows of: it would send it by itself, one row at a time.
        set_committed_value(node, 'reference_count', total)
        set_committed_value(node, 'implicit', flag)
        self.node_now[i] = (total, flag)

    def kill(self, node: Node) -> None:
        """Remove a node that has no edge left. Its rows go out with the next ``send``."""
        self._changing()
        i = core.persisted_id(node)
        key = (node.predicate, node.type, node.name, node.wildcard)
        self.node_was.pop(i, None)
        self.node_now.pop(i, None)
        self.dead[i] = node
        self.killed.add(i)
        self.dead_keys.add(key)
        self.nodes[i] = None
        self.cache[key] = None
        self._entity_changed(node, False)

    # ------------------------------------------------------------------ #
    # Residues
    # ------------------------------------------------------------------ #

    def read_records(self, ids: Iterable[int]) -> None:
        """The residues on these object nodes."""
        miss = {i for i in ids if i not in self.records}
        if miss:
            self._reading('a residue', miss)
            for o, rel, stars, neg, upos, version in self._by_id(
                    (_residue.c.object_node_id, _residue.c.relation, _residue.c.stars,
                     _residue.c.neg, _residue.c.upos, _residue.c.version),
                    _residue.c.object_node_id, miss):
                self.records[o] = Record(
                    frozenset(tuple(x) for x in json.loads(stars)), frozenset(json.loads(neg)),
                    frozenset(json.loads(upos)), version, rel, stored=True)
            for i in miss:
                self.records.setdefault(i, Record())

    def record(self, object_node_id: int) -> Record:
        """The residue on one object node, empty when there is none."""
        self.read_records((object_node_id,))
        return self.records[object_node_id]

    def set_record(self, object_node_id: int, relation: str, stars: frozenset,
                   neg: Collection[int], upos: Collection[int]) -> None:
        """A new residue on one object node; an empty one removes the row."""
        self._changing()
        old = self.record(object_node_id)
        if old.empty and old.stored:
            self.reborn.append(object_node_id)
            old.stored = False
        new = Record(stars, frozenset(neg), frozenset(upos), 0, relation, old.stored)
        if not new.empty:
            new.version = 1 if old.empty else old.version + 1
        self.records[object_node_id] = new
        before = old.neg | old.upos if object_node_id in self.records_changed else frozenset()
        self.records_changed.add(object_node_id)
        after = new.neg | new.upos
        for i in before - after:
            self.recorded_now[i].discard(object_node_id)
        for i in after:
            self.recorded_now.setdefault(i, set()).add(object_node_id)

    def recorded(self, node_id: int, *, live: bool) -> bool:
        """Whether a residue names this node in ``neg`` or ``upos``; ``live``: one whose object
        node still exists. One existence probe per node, however many residues name it, and one
        statement for all the nodes in ``alike``."""
        if self.recorded_now.get(node_id):
            return True
        if node_id in self.made:
            return False
        witness = self.recorder.get(node_id)
        if witness is None or witness[live] in self.records_changed:
            if len(self.records_changed) > core.IDS_PER_STATEMENT // 3:
                self.send()
            ids = {node_id, *(i for i in self.alike if i not in self.recorder)} - self.made
            ask = residuesets.recorders if self.sets else core.recorders
            for i, some, alive in ask(self.session, self.store_id, sorted(ids),
                                      sorted(self.records_changed)):
                self.recorder[i] = (some, alive)
            witness = self.recorder.setdefault(node_id, (None, None))
        return witness[live] is not None

    def recorders(self, ids: Collection[int]) -> list[tuple[str, str, str]]:
        """``(type, predicate, name)`` of every live object whose residue names one of ``ids``,
        by the object's id."""
        found: dict[int, tuple[str, str, str]] = {}
        ids = set(ids)
        if ids - self.made:
            for o, t, p, n in self._recorders_stored(sorted(ids - self.made)):
                if o not in self.records_changed and o not in self.dead:
                    found[o] = (t, p, n)
        now = {o for i in ids for o in self.recorded_now.get(i, ()) if o not in self.dead}
        self.know(now)
        for o in now:
            key = self.names[o]
            if key is not None:
                found[o] = (key[1], key[0], key[2])
        return [found[o] for o in sorted(found)]

    def _recorders_stored(self, ids: list[int]) -> Iterator[Any]:
        size = core.IDS_PER_STATEMENT
        if self.sets:
            named = residuesets.objects_naming(self.session, self.store_id, ids)
            objects = sorted(set().union(*named.values()))
            # by id alone: see ``know``
            yield from (row[:4] for row in core.rows_by_id(
                self.session, (_node.c.id, _node.c.type, _node.c.predicate, _node.c.name,
                               _node.c.store_id), _node.c.id, objects)
                if row[4] == self.store_id)
            return
        for k in range(0, len(ids), size):
            yield from self.session.connection().execute(
                select(_node.c.id, _node.c.type, _node.c.predicate, _node.c.name)
                .join(_ref, _ref.c.object_node_id == _node.c.id)
                .where(_ref.c.store_id == self.store_id)
                .where(_ref.c.subject_node_id.in_(ids[k:k + size])).distinct())

    def records_dead_id(self, object_node_id: int) -> bool:
        """Whether the residue on this object names a node that is gone."""
        r = self.record(object_node_id)
        ids = r.neg | r.upos
        if not ids.isdisjoint(self.killed):
            return True
        if object_node_id in self.records_changed:
            self.know(ids)
            return any(self.names[i] is None for i in ids)
        if self.sets and object_node_id not in self.names_dead:
            # No index by object: the ids are the residue's own, as read.
            objects = {o for o in {object_node_id, *self.alike} - self.names_dead.keys()
                       if o in self.records and o not in self.records_changed}
            named = set().union(*(self.records[o].neg | self.records[o].upos for o in objects))
            alive = {i for i, in core.rows_by_id(self.session, (_node.c.id,), _node.c.id,
                                                 sorted(named))}
            for o in objects:
                self.names_dead[o] = not (self.records[o].neg | self.records[o].upos) <= alive
        if object_node_id not in self.names_dead:
            objects = {object_node_id, *self.alike} - self.names_dead.keys()
            self.names_dead.update(dict.fromkeys(objects, False))
            for (o,) in self._by_id(
                    (_ref.c.object_node_id,), _ref.c.object_node_id, objects,
                    ~select(_node.c.id).where(_node.c.id == _ref.c.subject_node_id).exists()):
                self.names_dead[o] = True
        return self.names_dead[object_node_id]

    # ------------------------------------------------------------------ #
    # The flips the cascade reads
    # ------------------------------------------------------------------ #

    def _flip(self, s: int, o: int, added: bool) -> Flip:
        nothing = ('', '', '', '')                       # a damaged store: an edge without a node
        for i in (s, o):
            if self.names[i] is None and i in self.killed:
                raise InvariantViolation(f'an outbox row has lost the name of node {i}')
        sp, st, sn, _ = self.names[s] or nothing
        op, ot, on, _ = self.names[o] or nothing
        return Flip('ADDED' if added else 'REMOVED', s, o, sp, st, sn, op, ot, on)

    def watermark(self) -> int:
        """The outbox cursor before the next flip of this call."""
        if self.flips:
            self.send()
        with self.ours():
            self.mark = outbox_watermark(self.session, self.store_id)
        return self.mark

    def deaf(self) -> None:
        """The cascade is over."""
        self.heard, self.heard_id = 0, None
        self.mark = None

    def listen(self, start: int) -> None:
        """The cascade begins: ``hear`` gives everything after outbox id ``start``."""
        self.unheard_rows = self.mark != start
        self.heard, self.heard_id = 0, start

    def hear(self) -> Iterator[list[Any]]:
        """The flips since the last ``hear``, a chunk at a time: the ones that wait here, then
        rows of the outbox. This call fixes which flips they are; the loop may send and, between
        two chunks of rows, forget. No more than one chunk is made or read at a time (TK-383)."""
        new = self.flips[self.heard:]
        self.heard = len(self.flips)
        after = head = 0
        if self.unheard_rows:
            after = head = cast(int, self.heard_id)
            with self.ours():
                head = max(head, outbox_watermark(self.session, self.store_id))
            self.heard_id, self.unheard_rows = head, False
        # now, and nothing below forgets before the last of them: a node may be deleted later
        self.know(i for s, o, _ in new for i in (s, o))
        return self._chunks(new, after, head)

    def _chunks(self, new: list[tuple[int, int, bool]], after: int,
                head: int) -> Iterator[list[Any]]:
        size = max(1, min(OUTBOX_ROWS_AT_A_TIME, self.bound))
        for i in range(0, len(new), size):
            yield [self._flip(*f) for f in new[i:i + size]]
        while after < head:
            self.breathe()
            with self.ours():
                rows = _outbox_chunk(self.session, self.store_id, after, head, size)
            if not rows:
                return
            after = rows[-1].id
            yield rows

    # ------------------------------------------------------------------ #
    # Sending
    # ------------------------------------------------------------------ #

    @property
    def waiting(self) -> bool:
        """Whether something has not been sent, or only a part of a change has."""
        return self.torn or self.partial or self._rows_wait

    @property
    def _rows_wait(self) -> bool:
        return bool(self.changed or self.flips or self.node_now or self.dead
                    or self.records_changed)

    def send(self) -> None:
        """Write everything that waits: rows that go before the rows they point to, new rows
        after them, the outbox last."""
        if not self.waiting:
            return
        if self.torn:
            raise InvariantViolation('a change that was cut off half way cannot be sent')
        if pairform.form_epoch(self.session, self.store_id) != self.form_epoch:
            raise InvariantViolation(     # ``self.pairs`` writes the form the call began in
                f'the pair form of store {self.store_id!r} changed under an open write call')
        self.sends += 1
        self.torn = True                                 # until all of it is there
        with self.ours():
            # An outbox row names its two nodes: read before one of them is deleted below.
            self.know(i for s, o, _ in self.flips for i in (s, o))
            self._send_edges()
            self._send_records()
            self._send_nodes()
            self._insert_edges()
            self._send_flips()
        self.torn = False
        self.made.clear()                                # they have rows of their own now
        self.recorder.clear()
        self.names_dead.clear()
        self.out_direct.clear()
        self.in_direct.clear()
        self.sizes_o.clear()
        self.sizes_s.clear()
        self.reached.clear()

    def _expire(self, cls: type, ids: Iterable[int], *, gone: bool) -> None:
        """The session's own objects of rows we changed: read again when next used, or let go."""
        held = self.session.identity_map
        for i in ids:
            obj = held.get((cls, (i,), None))
            if obj is not None:
                (self.session.expunge if gone else self.session.expire)(obj)

    def _send_edges(self) -> None:
        gone = self.pairs.send_stored(self.changed.values())
        note_edge_flips(self.session, self.store_id, gone, was_present=True)

    def _insert_edges(self) -> None:
        new = self.pairs.send_new(self.changed.values())
        note_edge_flips(self.session, self.store_id, new, was_present=False)
        for p in self.changed.values():
            p.d0, p.n0, p.v0, p.again = p.d, p.n, p.v, False
        self.changed.clear()

    def _send_records(self) -> None:
        if not self.records_changed:
            return
        conn, objects = self.session.connection(), sorted(self.records_changed)
        now = {o: self.records[o] for o in objects}
        dead = [*self.reborn, *(o for o in objects if now[o].stored and now[o].empty)]
        kept = [o for o in objects if now[o].stored and not now[o].empty]
        new = [o for o in objects if not now[o].stored and not now[o].empty]

        def body(r: Record) -> tuple[str, str, str, int]:
            return (json.dumps(sorted(list(s) for s in r.stars)), json.dumps(sorted(r.neg)),
                    json.dumps(sorted(r.upos)), r.version)

        # On sets, what the database holds says which bits to change, and the commit check of
        # the ``residue`` tier asks who was recorded before (TK-389): read before it goes.
        watched = watches_residues(self.session, self.store_id)
        was = (self._stored_residues(o for o in objects if o not in self.made)
               if self.sets or watched else {})

        size = core.IDS_PER_STATEMENT
        for i in range(0, len(dead), size):
            conn.execute(_residue.delete().where(
                _residue.c.store_id == self.store_id,
                _residue.c.object_node_id.in_(dead[i:i + size])))
        core.update_rows(self.session, _residue.c.object_node_id,
                         (_residue.c.stars, _residue.c.neg, _residue.c.upos,
                          _residue.c.version), [(o, *body(now[o])) for o in kept],
                         _residue.c.store_id == self.store_id)
        core.insert_rows(self.session, _residue,
                         ('store_id', 'object_node_id', 'relation', 'stars', 'neg', 'upos',
                          'version'),
                         [(self.store_id, o, now[o].relation, *body(now[o])) for o in new])
        for obj in list(self.session.identity_map.values()):
            if isinstance(obj, Residue):
                self.session.expire(obj)

        written: tuple[residuesets.Written, residuesets.Written] = ({}, {})
        if self.sets:
            written = self._send_record_sets(was, now)
        else:
            self._send_record_refs(objects, now)
        if watched:
            self._note_residues(was, now, written)
        for r in now.values():
            r.stored = not r.empty
        self.records_changed.clear()
        self.reborn.clear()
        self.recorded_now.clear()

    def _stored_residues(self, objects: Iterable[int]) -> dict[int, residuesets.Residual]:
        """``(stars, neg, upos)`` that the database holds on these object nodes."""
        return {o: ([tuple(x) for x in json.loads(stars)], json.loads(neg), json.loads(upos))
                for o, stars, neg, upos in self._by_id(
                    (_residue.c.object_node_id, _residue.c.stars, _residue.c.neg,
                     _residue.c.upos), _residue.c.object_node_id, objects)}

    def _note_residues(self, was: dict[int, residuesets.Residual], now: dict[int, Record],
                       written: tuple[residuesets.Written, residuesets.Written]) -> None:
        """Refuse a send whose two reads of the residue rows disagree, then tell the guard what
        it wrote: each object with its family and the subjects and star shapes before or after."""
        # Two reads of one row: taken for new, a residue leaves its old bits in the sets.
        there = {o for o, r in now.items() if r.stored} | set(self.reborn)
        if there != was.keys():
            raise InvariantViolation(f'residue rows of the objects '
                                     f'{sorted(there ^ was.keys())[:5]} were misread')
        family = self._families(now)
        touched = []
        for o, r in now.items():
            stars, neg, upos = was.get(o, residuesets.NOTHING)
            touched.append((o, family.get(o), {*neg, *upos, *r.neg, *r.upos},
                            {*stars, *r.stars}))
        note_residue_writes(self.session, self.store_id, touched, written)

    def _families(self, objects: Iterable[int]) -> dict[int, tuple[str, str]]:
        """``(type, predicate)`` of these nodes, which are still there (``_send_nodes`` comes
        after). By id alone: see ``know``."""
        out = {i: (key[1], key[0]) for i in objects if (key := self.names.get(i)) is not None}
        out.update((i, (t, p)) for i, t, p in core.rows_by_id(
            self.session, (_node.c.id, _node.c.type, _node.c.predicate), _node.c.id,
            sorted(i for i in objects if i not in out)))
        return out

    def _send_record_sets(self, was: dict[int, residuesets.Residual],
                          now: dict[int, Record]
                          ) -> tuple[residuesets.Written, residuesets.Written]:
        """The reverse index of a set store (``residuesets.py``), in the transaction that
        wrote the rows."""
        changes = []
        for o, r in now.items():
            old, new = was.get(o, residuesets.NOTHING), (r.stars, r.neg, r.upos)
            if any(set(a) != set(b) for a, b in zip(old, new, strict=True)):
                changes.append((o, old, new))
        # The object's type and predicate say where its bit is.
        family = self._families([i for i, _, _ in changes])
        lost = sorted(o for o, _, _ in changes if o not in family)
        if lost:            # left as it is, a set could go on granting
            raise InvariantViolation(f'a residue on the node ids {lost[:5]}, which are no node')
        return residuesets.apply(self.session, self.store_id,
                                 ((o, *family[o], old, new) for o, old, new in changes))

    def _send_record_refs(self, objects: list[int], now: dict[int, Record]) -> None:
        """The reverse index of a rows store, ``zanzibar_residue_ref_v2``."""
        # It follows the rows as they ARE, not as they should have been, so a row that went
        # missing is put back.
        old = [o for o in objects if o not in self.made]
        have: dict[int, dict[int, int]] = {}
        for row_id, s, o in self._by_id((_ref.c.id, _ref.c.subject_node_id,
                                         _ref.c.object_node_id), _ref.c.object_node_id, old):
            have.setdefault(o, {})[s] = row_id
        drop: list[int] = []
        add: list[tuple[str, int, int]] = []
        for o in objects:
            named, stored = now[o].neg | now[o].upos, have.get(o, {})
            drop += [row_id for s, row_id in stored.items() if s not in named]
            add += [(self.store_id, s, o) for s in sorted(named - stored.keys())]
        core.delete_rows(self.session, _ref, drop)
        self._expire(ResidueRef, drop, gone=True)
        core.insert_rows(self.session, _ref, ('store_id', 'subject_node_id', 'object_node_id'),
                         add)

    def _send_nodes(self) -> None:
        kept = [(i, *now) for i, now in self.node_now.items() if now != self.node_was[i]]
        core.update_rows(self.session, _node.c.id, (_node.c.reference_count, _node.c.implicit),
                         kept)
        note_node_writes(self.session, self.store_id,
                         [n for i, *_ in kept if (n := self.nodes.get(i)) is not None])
        note_implicit(self.session, self.store_id,        # a recorded userset must not be
                      [i for i, _count, implicit in kept if implicit])
        self.node_was.clear()
        self.node_now.clear()
        if self.dead:
            self.pairs.nodes_died(self.dead.values())
            for n in self.dead.values():
                self.session.delete(n)
            self.session.flush()
            self.dead.clear()
            self.dead_keys.clear()

    def _send_flips(self) -> None:
        def put(flips: list[tuple[int, int, bool]]) -> None:
            core.insert_rows(self.session, _outbox, ('store_id', *Flip._fields),
                             [(self.store_id, *self._flip(*f)) for f in flips])
        if self.heard_id is None:
            put(self.flips)
            if self.flips:
                self.mark = None
        else:                                            # a cascade reads on from where it was
            put(self.flips[:self.heard])
            if self.heard:
                self.heard_id = outbox_watermark(self.session, self.store_id)
            put(self.flips[self.heard:])
            self.unheard_rows = self.unheard_rows or len(self.flips) > self.heard
            self.heard = 0
        self.flips.clear()

    def forget(self) -> None:
        """Let go of what was read. No row may wait."""
        if self.torn or self._rows_wait:
            raise InvariantViolation('rows that were not sent yet cannot be forgotten')
        self.cache.clear()
        self.nodes.clear()
        self.names.clear()
        self.by_s.clear()
        self.by_o.clear()
        self.full_s.clear()
        self.full_o.clear()
        self.direct_o.clear()
        self.asked.clear()
        self.records.clear()
        self.entities.clear()
        self.instances.clear()
        self.reached.clear()
        self.sizes_o.clear()
        self.sizes_s.clear()
        self.recorder.clear()                            # ``send`` with nothing to send kept them
        self.names_dead.clear()
        self.out_direct.clear()
        self.in_direct.clear()
        self.made.clear()
        self.held = 0
        self.epoch += 1

    def drop(self) -> None:
        """Give up what waits. The caller's transaction may then hold a part of the write, so
        its commit refuses from now on (``InterruptedWrite``)."""
        poison(self.session, f'a write to the graph index {self.store_id!r}')
        for n in [*self.dead.values(), *(self.nodes.get(i) for i in self.node_now)]:
            if n is not None and n in self.session:
                self.session.expire(n)
