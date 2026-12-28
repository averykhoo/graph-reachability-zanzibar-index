"""The graph index's pairs as compressed sets in rows updated in place.

``zanzibar_reach_out_v2`` (subject, chunk of object ids) is the set of objects the subject
reaches; ``zanzibar_reach_in_v2`` (object, chunk of subject ids) is the set of subjects that
reach the object, with the direct and path counts. A pair is in both or in neither.
``zanzibar_reach_family_v2`` says which ids of an object chunk are concrete nodes of one
``(type, predicate)``, and ``zanzibar_reach_where_v2`` in which chunks a subject reaches one.
No row holds nothing. ``PairSets`` changes the tables (``apply``, ``clear``,
``clear_orphans``), and the bulk build fills them (``bulk_build.py::PairSetRows``).

Each read of ``PairSets`` is one statement, so it sees one state of the database. A read that
takes several calls, or (on SQLite) one call over more keys than a statement holds, needs
``zanzibar.store.source.snapshot_read`` or the store's lock.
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
from sqlalchemy import delete, select as sa_select, text
from sqlmodel import Session

from . import core        # a module, not its names: ``core.py`` imports this one on its way
from .invariants import InvariantViolation
from .models import (IndexStore, Node, ReachFamily, ReachIn, ReachOut, ReachWhere,
                     ResidueBySubject, ResidueStar)

_IN: Any = ReachIn.__table__              # type: ignore[attr-defined]
_OUT: Any = ReachOut.__table__            # type: ignore[attr-defined]
_FAMILY: Any = ReachFamily.__table__      # type: ignore[attr-defined]
_WHERE: Any = ReachWhere.__table__        # type: ignore[attr-defined]
_NODE: Any = Node.__table__               # type: ignore[attr-defined]
_STORE: Any = IndexStore.__table__        # type: ignore[attr-defined]
# the reverse index over the residues (``residuesets.py``): cleared and audited with the pairs
_REF_SUBJECT: Any = ResidueBySubject.__table__  # type: ignore[attr-defined]
_REF_STAR: Any = ResidueStar.__table__          # type: ignore[attr-defined]

#: Rows of one table that ``apply`` reads, changes and writes back at a time.
ROWS_PER_BATCH = 500
#: Node ids whose rows ``clear`` deletes with one statement (under SQLite's 999 parameters).
IDS_PER_DELETE = 500


@dataclass(frozen=True)
class Layout:
    """How ids are cut into rows. ``LAYOUT`` is the one production uses, for the life of a
    database: a row does not say which layout wrote it, and another one reads wrong ids. Only
    tests make another, so that small stores cross rows (``PairSets(_test_layout=...)``)."""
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


def _from_u16(b: bytes, bits: int) -> tuple[int, ...]:
    """Offsets below ``2**bits``, strictly ascending."""
    if len(b) % 2:
        raise InvariantViolation('damaged body: half a member')
    values = struct.unpack(f'<{len(b) // 2}H', b)
    if values and (values[-1] >> bits or any(x >= y for x, y in itertools.pairwise(values))):
        raise InvariantViolation('damaged body: members out of order or past the chunk')
    return values


def encode_bits(mask: int, layout: Layout = LAYOUT) -> bytes:
    """A set of offsets as the shortest of: ``L`` a count and a list, ``Z`` the deflated bit
    string, ``B`` the bit string."""
    n = mask.bit_count()
    if n <= 6:
        return b'L' + bytes((n,)) + _u16(bits_of(mask))
    size = ((1 << layout.out_bits) + 7) // 8
    plain = mask.to_bytes(size, 'little')
    packer = zlib.compressobj(6, zlib.DEFLATED, -15)
    packed = packer.compress(plain) + packer.flush()
    if n <= 200 and 2 * n <= min(len(packed), size):
        return b'L' + bytes((n,)) + _u16(bits_of(mask))
    return b'Z' + packed if len(packed) < size else b'B' + plain


def decode_bits(body: bytes, layout: Layout = LAYOUT) -> int:
    """The set of ``encode_bits``. A body that is cut, too long, or holds an offset past the
    chunk raises ``InvariantViolation``."""
    body = bytes(body)
    kind, rest = body[:1], body[1:]
    size = ((1 << layout.out_bits) + 7) // 8
    if kind == b'Z':
        unpacker = zlib.decompressobj(-15)
        try:
            rest = unpacker.decompress(rest, size + 1)
        except zlib.error as exc:
            raise InvariantViolation(f'damaged body: {exc}') from exc
        if not unpacker.eof or unpacker.unused_data or unpacker.unconsumed_tail:
            raise InvariantViolation('damaged body: a cut or lengthened deflate stream')
    if kind in (b'Z', b'B'):
        mask = int.from_bytes(rest, 'little')
        if len(rest) != size or mask >> (1 << layout.out_bits):
            raise InvariantViolation('damaged body: a bit string of the wrong length')
        return mask
    if kind != b'L' or not rest or len(rest) != 1 + 2 * rest[0]:
        raise InvariantViolation(f'damaged body: kind {kind!r} of {len(body)} bytes')
    mask = 0
    for x in _from_u16(rest[1:], layout.out_bits):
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


def _decode_set(b: bytes, bits: int) -> BitMap:
    if not b:
        raise InvariantViolation('damaged body: a set is missing')
    if b[0] != 255:
        if len(b) != 1 + 2 * b[0]:
            raise InvariantViolation('damaged body: a list that does not match its count')
        return BitMap(_from_u16(b[1:], bits))
    try:
        members = BitMap.deserialize(b[1:])
    except (ValueError, IndexError) as exc:
        raise InvariantViolation(f'damaged body: {exc}') from exc
    # The bytes of a set are as long as the set says: a cut or a tail changes that.
    if len(members.serialize()) != len(b) - 1 or (members and members.max() >> bits):
        raise InvariantViolation('damaged body: a bitmap of the wrong length or past the chunk')
    return members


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
        """Set both counts of one member; path count 0 removes it. A count over
        ``MAX_PATH_COUNT`` is refused unless it does not grow: what is stored may shrink."""
        if not 0 <= direct <= paths or paths > max(core.MAX_PATH_COUNT, self.get(x)[1]):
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


def _parts_of_in(body: bytes) -> tuple[int, list[bytes], bytes]:
    """A body of ``encode_in`` cut into its head byte, its sets and its members, none of them
    decoded."""
    if not body or body[0] & 128 and len(body) < 2:
        raise InvariantViolation('damaged body: no head')
    head, at, n_direct = body[0], 1, 0
    if head & 128:
        n_direct, at = body[1], 2
    mode, n_paths = head & 3, head >> 2 & 31
    sets = []
    for _ in range((mode == 2) + n_paths + n_direct):
        length = int.from_bytes(body[at:at + 2], 'little')
        if at + 2 + length > len(body):
            raise InvariantViolation('damaged body: cut inside a set')
        sets.append(body[at + 2:at + 2 + length])
        at += 2 + length
    return head, sets, body[at:]


def members_in(body: bytes, layout: Layout = LAYOUT) -> BitMap:
    """The members of the row of ``encode_in``, decoding nothing else."""
    return _decode_set(_parts_of_in(bytes(body))[2], layout.in_bits)


def direct_count_in(body: bytes, layout: Layout = LAYOUT) -> int:
    """How many members of the row of ``encode_in`` are direct, decoding one set at most."""
    head, sets, members = _parts_of_in(bytes(body))
    mode = head & 3
    if mode == 3:
        raise InvariantViolation('damaged body: sets that do not fit each other')
    if mode == 0:
        return 0
    return len(_decode_set(members if mode == 1 else sets[0], layout.in_bits))


def decode_in(body: bytes, layout: Layout = LAYOUT) -> InRow:
    """The row of ``encode_in``. A body that is cut, too long, or whose sets do not fit each
    other raises ``InvariantViolation``."""
    head, packed, last = _parts_of_in(bytes(body))
    mode, n_paths = head & 3, head >> 2 & 31
    sets = [_decode_set(b, layout.in_bits) for b in packed]
    members = _decode_set(last, layout.in_bits)
    direct = sets.pop(0) if mode == 2 else members.copy() if mode == 1 else BitMap()
    paths, directs = sets[:n_paths], sets[n_paths:]
    if (mode == 3 or not members or not direct <= members
            or not all(p <= members for p in paths) or not all(q <= direct for q in directs)):
        raise InvariantViolation('damaged body: sets that do not fit each other')
    return InRow(members, direct, paths, directs)


# --------------------------------------------------------------------------- #
# The tables
# --------------------------------------------------------------------------- #

def _is_leaf(predicate: str) -> bool:
    """A leaf relation of a boolean rule, ``<relation>.<index>``: ``.`` is refused in a
    declared name, and ``...`` is the bare subject's predicate (invariant I4)."""
    return '.' in predicate and predicate != '...'


#: The tables that hold rows for a node id, with the column of that id.
_BY_NODE: tuple[tuple[Any, Any], ...] = ((_OUT, _OUT.c.subject_id), (_IN, _IN.c.object_id),
                                         (_WHERE, _WHERE.c.subject_id),
                                         (_REF_SUBJECT, _REF_SUBJECT.c.subject_id))


def _no_node(column: Any) -> Any:
    return ~sa_select(_NODE.c.id).where(_NODE.c.id == column).exists()

class PairSets:
    """Every read and write of one store's pairs, in the caller's session and transaction.

    ``reach_where`` leaves out the leaf relations of boolean rules (``_is_leaf``): no lookup
    answers them. ``_test_layout`` is for tests; no code of the library passes it."""

    def __init__(self, session: Session, store_id: str, *,
                 _test_layout: Layout | None = None) -> None:
        self.session, self.store_id = session, store_id
        self.layout = LAYOUT if _test_layout is None else _test_layout

    def lock(self) -> None:
        """The store's write lock, until the transaction ends (the one every graph write takes).
        A read that a later write rests on must come after it. A store with no row in
        ``zanzibar_store_v2`` has nothing to lock and is refused."""
        core.take_row_write_lock(self.session, *core.store_lock_statements(self.store_id))
        if self.session.connection().execute(
                sa_select(_STORE.c.id).where(_STORE.c.id == self.store_id)).first() is None:
            raise InvariantViolation(f'no store {self.store_id!r}: its lock holds nothing')

    # ---- reads -------------------------------------------------------------

    def _split_out(self, object_id: int) -> tuple[int, int]:
        return object_id >> self.layout.out_bits, object_id & (1 << self.layout.out_bits) - 1

    def _split_in(self, subject_id: int) -> tuple[int, int]:
        return subject_id >> self.layout.in_bits, subject_id & (1 << self.layout.in_bits) - 1

    def has(self, pairs: Collection[tuple[int, int]]) -> bool:
        """Whether any of these ``(subject, object)`` pairs is stored: a read of ``reach_out``."""
        keys = sorted({(s, self._split_out(o)[0]) for s, o in pairs})
        got = {(s, c): decode_bits(body, self.layout) for s, c, body in core.rows_by_key(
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
        rows = {(o, c): decode_in(body, self.layout) for o, c, body in core.rows_by_key(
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
                for x in bits_of(decode_bits(body, self.layout))]

    def subjects_of(self, object_id: int) -> dict[int, tuple[int, int]]:
        """``{subject: (direct count, path count)}`` of everything that reaches the object, in
        ascending order. Reads all the object's rows."""
        query = (sa_select(_IN.c.chunk, _IN.c.body)
                 .where(_IN.c.object_id == object_id).order_by(_IN.c.chunk))
        out = {}
        for chunk, body in self.session.connection().execute(query):
            row = decode_in(body, self.layout)
            base = chunk << self.layout.in_bits
            for x in row.members:
                out[base + x] = row.get(x)
        return out

    def reached(self, subject_id: int, type: str, predicate: str) -> list[int]:
        """The concrete ``(type, predicate)`` nodes the subject reaches, ascending, reading only
        chunks that ``reach_where`` names. Empty for a leaf relation. One statement."""
        width = self.layout.where_chunks
        # The bits of a block as rows; each chunk named is then fetched by its whole key.
        bits = ','.join(f'({i})' for i in range(width))
        rows = self.session.connection().execute(text(
            'select c.chunk,'
            f' (select body from {_OUT.name} where subject_id = :s and chunk = c.chunk),'
            f' (select body from {_FAMILY.name} where store_id = :store and chunk = c.chunk'
            ' and type = :t and predicate = :p)'
            f' from (select w.block * {width} + i.column1 as chunk'
            f' from {_WHERE.name} as w cross join (values {bits}) as i'
            ' where w.subject_id = :s and w.type = :t and w.predicate = :p'
            ' and (w.chunks >> i.column1) & 1 = 1) as c order by c.chunk'),
            {'s': subject_id, 'store': self.store_id, 't': type, 'p': predicate})
        out: list[int] = []
        for chunk, body, family in rows:
            if body is None or family is None:
                raise InvariantViolation(
                    f'reach_where names chunk {chunk} of {subject_id}, which holds nothing')
            out += [(chunk << self.layout.out_bits) + x for x in bits_of(
                decode_bits(body, self.layout) & decode_bits(family, self.layout))]
        return out

    def iter_pairs(self) -> Iterator[tuple[int, int, int, int]]:
        """``(subject, object, direct count, path count)`` of the store's pairs, streamed from
        ``reach_in`` by object id, then subject. For audits: it reads the whole store.

        A row whose object has no row in ``zanzibar_node_v2`` belongs to no store and is NOT
        listed: an audit asks ``orphans`` too."""
        query = (sa_select(_IN.c.object_id, _IN.c.chunk, _IN.c.body)
                 .select_from(_IN.join(_NODE, _NODE.c.id == _IN.c.object_id))
                 .where(_NODE.c.store_id == self.store_id)
                 # By the node's id, which the walk of the nodes gives: SQLite then sorts
                 # nothing, so the rows stream.
                 .order_by(_NODE.c.id, _IN.c.chunk))
        rows = self.session.connection().execute(
            query.execution_options(yield_per=ROWS_PER_BATCH))
        for object_id, chunk, body in rows:
            row = decode_in(body, self.layout)
            base = chunk << self.layout.in_bits
            for x in row.members:
                yield (base + x, object_id, *row.get(x))

    def orphans(self) -> dict[str, list[int]]:
        """``{table: ids}`` of the rows kept for a node id that ``zanzibar_node_v2`` does not
        hold, in ANY store (such a row no longer says whose it was). Reads whole tables."""
        out = {}
        for table, column in _BY_NODE:
            found = sa_select(column).where(_no_node(column)).distinct().order_by(column)
            ids = [i for i, in self.session.connection().execute(found)]
            if ids:
                out[table.name] = ids
        return out

    # ---- writes ------------------------------------------------------------

    def apply(self, changes: Mapping[tuple[int, int], tuple[int, int]],
              born: Iterable[tuple[int, str, str]] = (),
              died: Iterable[tuple[int, str, str]] = (), *,
              locked: bool = False) -> dict[tuple[int, int], int]:
        """Change pairs in all four tables; the pairs that appeared (``+1``) or went (``-1``).

        ``changes``: ``{(subject, object): (change of direct count, change of path count)}``,
        each the net change. ``born`` and ``died``: ``(id, type, predicate)`` of CONCRETE
        nodes created and deleted. A node is born in this call or an earlier one than its first
        pair, and dies in this call or a later one than its last: ``reach_where`` is kept from
        the families as they are here. A birth after a pair INTO the node, and a death with a
        pair left on either side, raise, as does an id listed twice in ``born`` or in
        ``died``; a concrete node never born cannot be told from a
        wildcard and is not caught.

        Takes the store's lock, unless ``locked`` says the transaction holds it already (a
        write call does, ``core.py::ReachabilityIndex._write_call``). A change that does not
        fit what is stored raises ``InvariantViolation``. A raise leaves the transaction half
        written: roll it back.

        Memory: what grows with ``changes`` is ``changes`` grouped by row and the result.
        Of the stored rows at most ``ROWS_PER_BATCH`` of one table are held at a time, with
        the family and ``reach_where`` rows of those; a whole subject's or object's rows are
        never read."""
        if not locked:
            self.lock()
        born, died = list(born), list(died)
        for nodes, what in ((born, 'born'), (died, 'dead')):
            if len({i for i, _, _ in nodes}) != len(nodes):
                raise InvariantViolation(f'a node is listed as {what} twice in one call')
        self._refuse_pairs(born, (_IN.c.object_id,), 'born after a pair into it')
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
        self._refuse_pairs(died, (_IN.c.object_id, _OUT.c.subject_id), 'dead with a pair left')
        return flips

    def _refuse_pairs(self, nodes: Sequence[tuple[int, str, str]], columns: Sequence[Any],
                      what: str) -> None:
        ids = [i for i, _, _ in nodes]
        for column in columns:
            found = core.rows_by_id(self.session, (column,), column, ids, limit=1)
            if found:
                raise InvariantViolation(f'node {found[0][0]} is {what}')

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
            old = {(o, c): body for o, c, body in core.rows_by_key(
                self.session, (*key, _IN.c.body), key, batch)}
            kept, gone = [], []
            for k in batch:
                row = decode_in(old[k], self.layout) if k in old else InRow()
                for s, x, d_direct, d_paths in per[k]:
                    direct, paths = row.get(x)
                    row.put(x, direct + d_direct, paths + d_paths)
                    if bool(paths) != bool(paths + d_paths):
                        flips[(s, k[0])] = 1 if paths + d_paths else -1
                if row.members:
                    kept.append((*k, encode_in(row)))
                else:
                    gone.append(k)
            core.upsert_rows(self.session, _IN, ('object_id', 'chunk', 'body'),
                        ('object_id', 'chunk'), kept)
            core.delete_by_key(self.session, _IN, ('object_id', 'chunk'), gone)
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
        return {(c, type, predicate): decode_bits(body, self.layout)
                for c, type, predicate, body in rows}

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
                if not _is_leaf(predicate):
                    here[c].append((type, predicate, mask))
            old = {(s, c): body for s, c, body in core.rows_by_key(
                self.session, (*key, _OUT.c.body), key, batch)}
            up: dict[tuple, int] = defaultdict(int)
            down: dict[tuple, int] = defaultdict(int)
            kept, gone = [], []
            for k in batch:
                s, chunk = k
                was = decode_bits(old[k], self.layout) if k in old else 0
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
            core.upsert_rows(self.session, _OUT, ('subject_id', 'chunk', 'body'),
                        ('subject_id', 'chunk'), kept)
            core.delete_by_key(self.session, _OUT, ('subject_id', 'chunk'), gone)
            self._apply_where(up, down)

    def _apply_where(self, up: Mapping[tuple, int], down: Mapping[tuple, int]) -> None:
        names = ('subject_id', 'type', 'predicate', 'block')
        key = tuple(_WHERE.c[n] for n in names)
        for batch in itertools.batched(sorted(up.keys() | down.keys()), ROWS_PER_BATCH,
                                       strict=False):
            old = {tuple(row[:4]): row[4] for row in core.rows_by_key(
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
            core.upsert_rows(self.session, _WHERE, (*names, 'chunks'), names, kept)
            core.delete_by_key(self.session, _WHERE, names, gone)

    def _apply_family(self, born: Mapping[tuple[int, str, str], int],
                      died: Mapping[tuple[int, str, str], int]) -> None:
        names = ('store_id', 'chunk', 'type', 'predicate')
        key = tuple(_FAMILY.c[n] for n in names)
        keys = sorted(born.keys() | died.keys())
        for batch in itertools.batched(keys, ROWS_PER_BATCH, strict=False):
            old = {tuple(row[1:4]): row[4] for row in core.rows_by_key(
                self.session, (*key, _FAMILY.c.body), key,
                [(self.store_id, *k) for k in batch])}
            kept, gone = [], []
            for k in batch:
                was = decode_bits(old[k], self.layout) if k in old else 0
                plus, minus = born.get(k, 0), died.get(k, 0)
                # A node born and dead in one call leaves nothing: deaths come after births.
                if was & plus or minus & ~(was | plus):
                    raise InvariantViolation(f'reach_family {k}: a node born or dead twice')
                now = (was | plus) & ~minus
                if now:
                    kept.append((self.store_id, *k, encode_bits(now, self.layout)))
                else:
                    gone.append((self.store_id, *k))
            core.upsert_rows(self.session, _FAMILY, (*names, 'body'), names, kept)
            core.delete_by_key(self.session, _FAMILY, names, gone)

    def clear(self) -> None:
        """Delete every row of the store (before a rebuild), the sets over its residues too
        (``residuesets.py``). Call it while the store's rows of ``zanzibar_node_v2`` are still
        there: four of the tables know a store only by its nodes.

        It touches no row of another store: the ids it deletes for are the store's nodes and the
        ids its family rows name. Rows of other ids are ``clear_orphans``'s."""
        self.lock()
        for ids in self._own_ids():
            for table, column in _BY_NODE:
                self._delete_of(table, column, ids)
        for table in (_FAMILY, _REF_STAR):
            self.session.connection().execute(
                delete(table).where(table.c.store_id == self.store_id))

    def clear_orphans(self) -> None:
        """Delete the rows of ids that are no node at all (``orphans``), WHOEVER wrote them:
        such a row no longer says whose it was. Reads whole tables. Nothing calls it by
        itself; the caller makes sure that no store has pairs before their node rows."""
        self.lock()
        for table, column in _BY_NODE:
            self.session.connection().execute(delete(table).where(_no_node(column)))

    def _own_ids(self) -> Iterator[list[int]]:
        """The ids that can hold rows of this store, in batches: its nodes, then the concrete
        ids its family rows name (a node deleted without its pairs is still named there)."""
        conn = self.session.connection()
        after = None
        while True:
            query = sa_select(_NODE.c.id).where(_NODE.c.store_id == self.store_id)
            if after is not None:
                query = query.where(_NODE.c.id > after)
            ids = [i for i, in conn.execute(query.order_by(_NODE.c.id).limit(IDS_PER_DELETE))]
            if not ids:
                break
            yield ids
            after = ids[-1]
        t = _FAMILY.c
        chunks = [c for c, in conn.execute(
            sa_select(t.chunk).where(t.store_id == self.store_id).distinct().order_by(t.chunk))]
        for chunk in chunks:
            named = 0
            for mask in self._family_rows([chunk]).values():
                named |= mask
            base = chunk << self.layout.out_bits
            ids = [base + x for x in bits_of(named)]
            ids = sorted(set(ids) - {i for i, in core.rows_by_id(
                self.session, (_NODE.c.id,), _NODE.c.id, ids)})
            yield from (list(part) for part in
                        itertools.batched(ids, IDS_PER_DELETE, strict=False))

    def _delete_of(self, table: Any, column: Any, ids: Sequence[int]) -> None:
        """Delete the rows of ``table`` whose ``column`` is one of ``ids``, by its key."""
        conn = self.session.connection()
        if core.is_sqlite(self.session):
            conn.execute(delete(table).where(column.in_(ids)))
            return
        # One index probe for each id (``offset 0`` keeps the planner from turning the list
        # into a read of the whole table), then the delete by row address.
        conn.exec_driver_sql(
            f'delete from {table.name} where ctid = any(array('
            f'select f.at from unnest(%(ids)s::bigint[]) as g(id), lateral '
            f'(select ctid as at from {table.name} where {column.name} = g.id offset 0) as f))',
            {'ids': list(ids)})
