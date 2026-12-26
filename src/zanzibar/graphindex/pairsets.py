"""The graph index's pairs as compressed sets in rows updated in place. Not wired in.

``zanzibar_reach_out`` (subject, chunk of object ids) is the set of objects the subject
reaches; ``zanzibar_reach_in`` (object, chunk of subject ids) is the set of subjects that
reach the object, with the direct and path counts. A pair is in both or in neither.
``zanzibar_reach_family`` says which ids of an object chunk are concrete nodes of one
``(type, predicate)``, and ``zanzibar_reach_where`` in which chunks a subject reaches one.
No row holds nothing. Only ``PairSets.apply`` and ``PairSets.clear`` change the tables.
"""
# TK-364. The form, its sizes and why it was chosen:
# docs/tk350-full-size-plan-2026-12-25.md, sections 3, 4 and 13.
# Owed by the cut-over (G9 of the TK-334 breakdown): the new residue table declares the partial
# index ``(store_id, relation, object_node_id) WHERE stars <> '[]'`` the lookups need.
from __future__ import annotations

import itertools
import struct
import zlib
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from pyroaring import BitMap
from sqlalchemy import delete, select as sa_select
from sqlmodel import Session

from .core import (MAX_PATH_COUNT, delete_by_key, rows_by_key, store_lock_statements,
                   take_row_write_lock, upsert_rows)
from .invariants import InvariantViolation
from .models import Node, ReachFamily, ReachIn, ReachOut, ReachWhere

_IN: Any = ReachIn.__table__              # type: ignore[attr-defined]
_OUT: Any = ReachOut.__table__            # type: ignore[attr-defined]
_FAMILY: Any = ReachFamily.__table__      # type: ignore[attr-defined]
_WHERE: Any = ReachWhere.__table__        # type: ignore[attr-defined]
_NODE: Any = Node.__table__               # type: ignore[attr-defined]

#: Rows of one table that ``apply`` reads, changes and writes back at a time.
ROWS_PER_BATCH = 500


@dataclass(frozen=True)
class Layout:
    """How ids are cut into rows. One value for the life of a database: a row does not say
    which layout wrote it. Only tests use another, so that small stores cross rows."""
    out_bits: int = 12          # object ids in one row of reach_out and reach_family: 2**out_bits
    in_bits: int = 16           # subject ids in one row of reach_in: 2**in_bits
    where_chunks: int = 60      # object chunks in one row of reach_where, one bit each

    def __post_init__(self) -> None:
        # Members are stored as 16-bit offsets, the chunk bits as a signed 64-bit number.
        if not (1 <= self.out_bits <= 16 and 1 <= self.in_bits <= 16
                and 1 <= self.where_chunks <= 63):
            raise ValueError(f'unusable layout: {self}')


LAYOUT = Layout()


# --------------------------------------------------------------------------- #
# Packing. ``reach_out`` and ``reach_family`` hold a set of offsets as the bits of an int;
# ``reach_in`` holds roaring sets.
# --------------------------------------------------------------------------- #

def bits_of(mask: int) -> list[int]:
    """The positions of the set bits, ascending."""
    out = []
    while mask:
        low = mask & -mask
        out.append(low.bit_length() - 1)
        mask ^= low
    return out


def _u16(values: Sequence[int]) -> bytes:
    return struct.pack(f'<{len(values)}H', *values)


def _from_u16(b: bytes) -> tuple[int, ...]:
    return struct.unpack(f'<{len(b) // 2}H', b)


def encode_bits(mask: int, layout: Layout = LAYOUT) -> bytes:
    """A set of offsets as the shortest of: ``L`` a list, ``Z`` the deflated bit string, ``B``
    the bit string."""
    n = mask.bit_count()
    if n <= 6:
        return b'L' + _u16(bits_of(mask))
    size = ((1 << layout.out_bits) + 7) // 8
    plain = mask.to_bytes(size, 'little')
    packer = zlib.compressobj(6, zlib.DEFLATED, -15)
    packed = packer.compress(plain) + packer.flush()
    if n <= 200 and 2 * n <= min(len(packed), size):
        return b'L' + _u16(bits_of(mask))
    return b'Z' + packed if len(packed) < size else b'B' + plain


def decode_bits(body: bytes) -> int:
    body = bytes(body)
    kind = body[:1]
    if kind == b'Z':
        return int.from_bytes(zlib.decompress(body[1:], -15), 'little')
    if kind == b'B':
        return int.from_bytes(body[1:], 'little')
    if kind != b'L':
        raise InvariantViolation(f'unknown body kind {kind!r}')
    mask = 0
    for x in _from_u16(body[1:]):
        mask |= 1 << x
    return mask


def _encode_set(members: BitMap) -> bytes:
    """A count byte and the list, or ``0xff`` and the roaring bytes, whichever is shorter."""
    n = len(members)
    if n > 8:
        members = members.copy()
        members.run_optimize()
        packed = members.serialize()
        if n > 254 or len(packed) < 2 * n:
            return b'\xff' + packed
    return bytes((n,)) + _u16(list(members))


def _decode_set(b: bytes) -> BitMap:
    return BitMap.deserialize(b[1:]) if b[0] == 255 else BitMap(_from_u16(b[1:]))


@dataclass
class InRow:
    """One row of ``reach_in``, ids as offsets in the chunk. ``members`` reach the object and
    ``direct`` are linked to it directly; bit ``i`` of (path count - 1) is in ``paths[i]``,
    of (direct count - 1) in ``directs[i]``."""
    members: BitMap = field(default_factory=BitMap)
    direct: BitMap = field(default_factory=BitMap)
    paths: list[BitMap] = field(default_factory=list)
    directs: list[BitMap] = field(default_factory=list)

    def get(self, x: int) -> tuple[int, int]:
        """``(direct count, path count)`` of one member; ``(0, 0)`` for any other."""
        if x not in self.members:
            return 0, 0
        direct = 0
        if x in self.direct:
            direct = 1 + sum(1 << i for i, p in enumerate(self.directs) if x in p)
        return direct, 1 + sum(1 << i for i, p in enumerate(self.paths) if x in p)

    def put(self, x: int, direct: int, paths: int) -> None:
        """Set both counts of one member; path count 0 removes it."""
        if not 0 <= direct <= paths <= MAX_PATH_COUNT:
            raise InvariantViolation(f'direct count {direct} with path count {paths}')
        (self.members.add if paths else self.members.discard)(x)
        (self.direct.add if direct else self.direct.discard)(x)
        _set_planes(self.paths, x, max(paths - 1, 0))
        _set_planes(self.directs, x, max(direct - 1, 0))


def _set_planes(planes: list[BitMap], x: int, value: int) -> None:
    while len(planes) < value.bit_length():
        planes.append(BitMap())
    for i, plane in enumerate(planes):
        if value >> i & 1:
            plane.add(x)
        else:
            plane.discard(x)
    while planes and not planes[-1]:
        planes.pop()


def encode_in(row: InRow) -> bytes:
    """A head byte (which members are direct: none, all, or the set given; the number of path
    planes; whether there are direct planes), then the sets, each with its length, and last
    the members."""
    sets = []
    if len(row.direct) == len(row.members):
        mode = 1
    elif not row.direct:
        mode = 0
    else:
        mode = 2
        sets.append(_encode_set(row.direct))
    sets += [_encode_set(p) for p in row.paths]
    sets += [_encode_set(q) for q in row.directs]
    head = bytes((mode | len(row.paths) << 2 | (128 if row.directs else 0),))
    if row.directs:
        head += bytes((len(row.directs),))
    return head + b''.join(struct.pack('<H', len(x)) + x for x in sets) + _encode_set(row.members)


def decode_in(body: bytes) -> InRow:
    body = bytes(body)
    head, at, n_direct = body[0], 1, 0
    if head & 128:
        n_direct, at = body[1], 2
    mode, n_paths = head & 3, head >> 2 & 31
    sets = []
    for _ in range((mode == 2) + n_paths + n_direct):
        length, = struct.unpack_from('<H', body, at)
        sets.append(_decode_set(body[at + 2:at + 2 + length]))
        at += 2 + length
    members = _decode_set(body[at:])
    direct = sets.pop(0) if mode == 2 else members.copy() if mode else BitMap()
    return InRow(members, direct, sets[:n_paths], sets[n_paths:])


# --------------------------------------------------------------------------- #
# The tables
# --------------------------------------------------------------------------- #

class PairSets:
    """Every read and write of one store's pairs, in the caller's session and transaction.

    ``leaf`` is the schema's ``(type, predicate)`` leaf relations, which ``reach_where`` leaves
    out (no lookup answers them); every writer of a store must give the same."""

    def __init__(self, session: Session, store_id: str, leaf: Collection[tuple[str, str]],
                 layout: Layout = LAYOUT) -> None:
        self.session, self.store_id, self.layout = session, store_id, layout
        self.leaf = frozenset(leaf)

    def lock(self) -> None:
        """The store's write lock, until the transaction ends (the one every graph write takes).
        A read that a later write rests on must come after it."""
        take_row_write_lock(self.session, *store_lock_statements(self.store_id))

    # ---- reads -------------------------------------------------------------

    def _split_out(self, object_id: int) -> tuple[int, int]:
        return object_id >> self.layout.out_bits, object_id & (1 << self.layout.out_bits) - 1

    def _split_in(self, subject_id: int) -> tuple[int, int]:
        return subject_id >> self.layout.in_bits, subject_id & (1 << self.layout.in_bits) - 1

    def has(self, pairs: Collection[tuple[int, int]]) -> bool:
        """Whether any of these ``(subject, object)`` pairs is stored: one read of ``reach_out``."""
        keys = sorted({(s, self._split_out(o)[0]) for s, o in pairs})
        got = {(s, c): decode_bits(body) for s, c, body in rows_by_key(
            self.session, (_OUT.c.subject_id, _OUT.c.chunk, _OUT.c.body),
            (_OUT.c.subject_id, _OUT.c.chunk), keys)}
        for s, o in pairs:
            chunk, bit = self._split_out(o)
            if got.get((s, chunk), 0) >> bit & 1:
                return True
        return False

    def counts(self, pairs: Collection[tuple[int, int]]) -> dict[tuple[int, int], tuple[int, int]]:
        """``{(subject, object): (direct count, path count)}`` of those pairs that are stored."""
        keys = sorted({(o, self._split_in(s)[0]) for s, o in pairs})
        rows = {(o, c): decode_in(body) for o, c, body in rows_by_key(
            self.session, (_IN.c.object_id, _IN.c.chunk, _IN.c.body),
            (_IN.c.object_id, _IN.c.chunk), keys)}
        out = {}
        for s, o in pairs:
            chunk, x = self._split_in(s)
            row = rows.get((o, chunk))
            if row is not None and x in row.members:
                out[(s, o)] = row.get(x)
        return out

    def objects_of(self, subject_id: int) -> list[int]:
        """Every object the subject reaches, ascending. Reads all the subject's rows."""
        query = (sa_select(_OUT.c.chunk, _OUT.c.body)
                 .where(_OUT.c.subject_id == subject_id).order_by(_OUT.c.chunk))
        return [(chunk << self.layout.out_bits) + x
                for chunk, body in self.session.connection().execute(query)
                for x in bits_of(decode_bits(body))]

    def subjects_of(self, object_id: int) -> dict[int, tuple[int, int]]:
        """``{subject: (direct count, path count)}`` of everything that reaches the object, in
        ascending order. Reads all the object's rows."""
        query = (sa_select(_IN.c.chunk, _IN.c.body)
                 .where(_IN.c.object_id == object_id).order_by(_IN.c.chunk))
        out = {}
        for chunk, body in self.session.connection().execute(query):
            row = decode_in(body)
            base = chunk << self.layout.in_bits
            for x in row.members:
                out[base + x] = row.get(x)
        return out

    def reached(self, subject_id: int, type: str, predicate: str) -> list[int]:
        """The concrete ``(type, predicate)`` nodes the subject reaches, ascending, reading only
        chunks that ``reach_where`` names. Empty for a leaf relation."""
        width = self.layout.where_chunks
        query = sa_select(_WHERE.c.block, _WHERE.c.chunks).where(
            _WHERE.c.subject_id == subject_id, _WHERE.c.type == type,
            _WHERE.c.predicate == predicate)
        chunks = sorted(block * width + i
                        for block, mask in self.session.connection().execute(query)
                        for i in bits_of(mask))
        bodies = dict(tuple(row) for row in rows_by_key(
            self.session, (_OUT.c.chunk, _OUT.c.body), (_OUT.c.subject_id, _OUT.c.chunk),
            [(subject_id, c) for c in chunks]))
        t = _FAMILY.c
        families = dict(tuple(row) for row in rows_by_key(
            self.session, (t.chunk, t.body), (t.store_id, t.chunk, t.type, t.predicate),
            [(self.store_id, c, type, predicate) for c in chunks]))
        # A chunk that lost its row between the two statements holds no answer any more.
        return [(c << self.layout.out_bits) + x
                for c in chunks if c in bodies and c in families
                for x in bits_of(decode_bits(bodies[c]) & decode_bits(families[c]))]

    def iter_pairs(self) -> Iterator[tuple[int, int, int, int]]:
        """``(subject, object, direct count, path count)`` of every pair of the store, streamed
        from ``reach_in`` (by object, then subject). For audits: it reads the whole store."""
        query = (sa_select(_IN.c.object_id, _IN.c.chunk, _IN.c.body)
                 .select_from(_IN.join(_NODE, _NODE.c.id == _IN.c.object_id))
                 .where(_NODE.c.store_id == self.store_id)
                 .order_by(_IN.c.object_id, _IN.c.chunk))
        rows = self.session.connection().execute(
            query.execution_options(yield_per=ROWS_PER_BATCH))
        for object_id, chunk, body in rows:
            row = decode_in(body)
            base = chunk << self.layout.in_bits
            for x in row.members:
                yield (base + x, object_id, *row.get(x))

    # ---- writes ------------------------------------------------------------

    def apply(self, changes: Mapping[tuple[int, int], tuple[int, int]],
              born: Iterable[tuple[int, str, str]] = (),
              died: Iterable[tuple[int, str, str]] = ()) -> dict[tuple[int, int], int]:
        """Change pairs in all four tables; the pairs that appeared (``+1``) or went (``-1``).

        ``changes``: ``{(subject, object): (change of direct count, change of path count)}``,
        each the net change. ``born`` and ``died``: ``(id, type, predicate)`` of CONCRETE
        nodes created and deleted. A node is born in this call or an earlier one than its first
        pair, and dies in this call or a later one than its last: ``reach_where`` is kept from
        the families as they are here.

        Takes the store's lock. A change that does not fit what is stored raises
        ``InvariantViolation``. A raise leaves the transaction half written: roll it back.

        Memory: what grows with ``changes`` is ``changes`` grouped by row and the result.
        Of the stored rows at most ``ROWS_PER_BATCH`` of one table are held at a time, with
        the family and ``reach_where`` rows of those; a whole subject's or object's rows are
        never read."""
        self.lock()
        flips = self._apply_in(changes)
        add: dict[tuple[int, int], int] = defaultdict(int)
        cut: dict[tuple[int, int], int] = defaultdict(int)
        for (s, o), sign in flips.items():
            chunk, bit = self._split_out(o)
            (add if sign > 0 else cut)[(s, chunk)] |= 1 << bit
        born_in = self._by_family(born)
        died_in = self._by_family(died)
        # Before the families: ``reach_where`` needs them as they were, the newly born added.
        self._apply_out(add, cut, born_in)
        self._apply_family(born_in, died_in)
        return flips

    def _apply_in(self, changes: Mapping[tuple[int, int], tuple[int, int]]
                  ) -> dict[tuple[int, int], int]:
        per: dict[tuple[int, int], list] = defaultdict(list)
        for (s, o), (d_direct, d_paths) in changes.items():
            if d_direct or d_paths:
                chunk, x = self._split_in(s)
                per[(o, chunk)].append((s, x, d_direct, d_paths))
        flips: dict[tuple[int, int], int] = {}
        key = (_IN.c.object_id, _IN.c.chunk)
        for batch in itertools.batched(sorted(per), ROWS_PER_BATCH, strict=False):
            old = {(o, c): body for o, c, body in rows_by_key(
                self.session, (*key, _IN.c.body), key, batch)}
            kept, gone = [], []
            for k in batch:
                row = decode_in(old[k]) if k in old else InRow()
                for s, x, d_direct, d_paths in per[k]:
                    direct, paths = row.get(x)
                    row.put(x, direct + d_direct, paths + d_paths)
                    if bool(paths) != bool(paths + d_paths):
                        flips[(s, k[0])] = 1 if paths + d_paths else -1
                if row.members:
                    kept.append((*k, encode_in(row)))
                else:
                    gone.append(k)
            upsert_rows(self.session, _IN, ('object_id', 'chunk', 'body'),
                        ('object_id', 'chunk'), kept)
            delete_by_key(self.session, _IN, ('object_id', 'chunk'), gone)
        return flips

    def _by_family(self, nodes: Iterable[tuple[int, str, str]]
                   ) -> dict[tuple[int, str, str], int]:
        out: dict[tuple[int, str, str], int] = defaultdict(int)
        for i, type, predicate in nodes:
            chunk, bit = self._split_out(i)
            out[(chunk, type, predicate)] |= 1 << bit
        return out

    def _family_rows(self, chunks: Sequence[int]) -> dict[tuple[int, str, str], int]:
        t = _FAMILY.c
        rows = self.session.connection().execute(
            sa_select(t.chunk, t.type, t.predicate, t.body)
            .where(t.store_id == self.store_id, t.chunk.in_(chunks)))
        return {(c, type, predicate): decode_bits(body) for c, type, predicate, body in rows}

    def _apply_out(self, add: Mapping[tuple[int, int], int], cut: Mapping[tuple[int, int], int],
                   born: Mapping[tuple[int, str, str], int]) -> None:
        key = (_OUT.c.subject_id, _OUT.c.chunk)
        born_at: dict[int, list] = defaultdict(list)
        for new in born:
            born_at[new[0]].append(new)
        for batch in itertools.batched(sorted(add.keys() | cut.keys()), ROWS_PER_BATCH,
                                       strict=False):
            chunks = sorted({c for _, c in batch})
            family = self._family_rows(chunks)
            for c in chunks:
                for new in born_at.get(c, ()):
                    family[new] = family.get(new, 0) | born[new]
            here: dict[int, list] = defaultdict(list)
            for (c, type, predicate), mask in family.items():
                if (type, predicate) not in self.leaf:
                    here[c].append((type, predicate, mask))
            old = {(s, c): body for s, c, body in rows_by_key(
                self.session, (*key, _OUT.c.body), key, batch)}
            up: dict[tuple, int] = defaultdict(int)
            down: dict[tuple, int] = defaultdict(int)
            kept, gone = [], []
            for k in batch:
                s, chunk = k
                was = decode_bits(old[k]) if k in old else 0
                plus, minus = add.get(k, 0), cut.get(k, 0)
                if was & plus or minus & ~was:
                    raise InvariantViolation(f'reach_out ({s}, {chunk}) disagrees with reach_in')
                now = was & ~minus | plus
                block, i = divmod(chunk, self.layout.where_chunks)
                for type, predicate, mask in here.get(chunk, ()):
                    if mask & plus and not mask & was:
                        up[(s, type, predicate, block)] |= 1 << i
                    # ``now``, not what the removals alone leave: an addition keeps the bit.
                    if mask & minus and not mask & now:
                        down[(s, type, predicate, block)] |= 1 << i
                if now:
                    kept.append((*k, encode_bits(now, self.layout)))
                else:
                    gone.append(k)
            upsert_rows(self.session, _OUT, ('subject_id', 'chunk', 'body'),
                        ('subject_id', 'chunk'), kept)
            delete_by_key(self.session, _OUT, ('subject_id', 'chunk'), gone)
            self._apply_where(up, down)

    def _apply_where(self, up: Mapping[tuple, int], down: Mapping[tuple, int]) -> None:
        names = ('subject_id', 'type', 'predicate', 'block')
        key = tuple(_WHERE.c[n] for n in names)
        for batch in itertools.batched(sorted(up.keys() | down.keys()), ROWS_PER_BATCH,
                                       strict=False):
            old = {tuple(row[:4]): row[4] for row in rows_by_key(
                self.session, (*key, _WHERE.c.chunks), key, batch)}
            kept, gone = [], []
            for k in batch:
                was, plus, minus = old.get(k, 0), up.get(k, 0), down.get(k, 0)
                if was & plus or minus & ~was:
                    raise InvariantViolation(f'reach_where {k} disagrees with reach_out')
                now = was & ~minus | plus
                if now:
                    kept.append((*k, now))
                else:
                    gone.append(k)
            upsert_rows(self.session, _WHERE, (*names, 'chunks'), names, kept)
            delete_by_key(self.session, _WHERE, names, gone)

    def _apply_family(self, born: Mapping[tuple[int, str, str], int],
                      died: Mapping[tuple[int, str, str], int]) -> None:
        names = ('store_id', 'chunk', 'type', 'predicate')
        key = tuple(_FAMILY.c[n] for n in names)
        keys = sorted(born.keys() | died.keys())
        for batch in itertools.batched(keys, ROWS_PER_BATCH, strict=False):
            old = {tuple(row[1:4]): row[4] for row in rows_by_key(
                self.session, (*key, _FAMILY.c.body), key,
                [(self.store_id, *k) for k in batch])}
            kept, gone = [], []
            for k in batch:
                was = decode_bits(old[k]) if k in old else 0
                plus, minus = born.get(k, 0), died.get(k, 0)
                # A node born and dead in one call leaves nothing: deaths come after births.
                if was & plus or minus & ~(was | plus):
                    raise InvariantViolation(f'reach_family {k}: a node born or dead twice')
                now = (was | plus) & ~minus
                if now:
                    kept.append((self.store_id, *k, encode_bits(now, self.layout)))
                else:
                    gone.append((self.store_id, *k))
            upsert_rows(self.session, _FAMILY, (*names, 'body'), names, kept)
            delete_by_key(self.session, _FAMILY, names, gone)

    def clear(self) -> None:
        """Delete every row of the store (before a rebuild). Call it while the store's rows of
        ``zanzibar_node`` are still there: three of the tables know a store only by its nodes."""
        self.lock()
        mine = sa_select(_NODE.c.id).where(_NODE.c.store_id == self.store_id)
        conn = self.session.connection()
        conn.execute(delete(_OUT).where(_OUT.c.subject_id.in_(mine)))
        conn.execute(delete(_IN).where(_IN.c.object_id.in_(mine)))
        conn.execute(delete(_WHERE).where(_WHERE.c.subject_id.in_(mine)))
        conn.execute(delete(_FAMILY).where(_FAMILY.c.store_id == self.store_id))
