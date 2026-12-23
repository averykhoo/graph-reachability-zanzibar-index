"""
The pluggable set-representation seam.

All set state and algebra in the engine go through ``SetOps`` -- a factory pair, not a
class hierarchy, because ``pyroaring`` bitmaps and builtin ``set`` already share the
operator surface the engine needs (``in``, ``|``, ``&``, ``-``, ``add``, ``discard``,
iteration, ``len``, ``bool``). Never write ``isinstance`` checks against either type.

Rationale: builtin ``set`` is typically faster for small, membership-heavy
work (no C-boundary crossing, no bitmap construction); roaring wins on large
populations and bulk union/intersection/difference -- exactly the ``expand`` path. Ship
both, default roaring, and let the benchmark inform the per-deployment choice.
"""
# Provenance (moved out of the docstring, TK123 item 14): spec §1.1; spec §1.1.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True, repr=False)
class SetOps:
    """A factory pair selecting the concrete set representation.

    ``new`` builds a mutable set, ``freeze`` an immutable one, each from an optional
    iterable of int32 ids (the intern table issues sequential int32s, so 32-bit roaring
    is sufficient). ``update`` unions an arbitrary iterable INTO an existing mutable set
    in place, without materialising a full intermediate copy -- both backends' native
    ``.update`` normalises any iterable (bare tuples, generators, or a peer set/bitmap),
    so it is a copy-free normaliser.
    """
    name: str
    new: Callable[..., Any]         # (Iterable[int] = ()) -> MutSet
    freeze: Callable[..., Any]      # (Iterable[int] = ()) -> FrozSet
    update: Callable[[Any, Any], None]  # (MutSet, Iterable[int]) -> None, in place
    # TK-332 stage 1: the on-disk form of ONE set of uint32 values, in the portable roaring
    # format for BOTH implementations, so a blob written under one SetOps reads under the
    # other. ``serialize`` takes a mutable or frozen set; ``deserialize`` returns a MUTABLE
    # set. The bytes are NOT canonical across implementations (roaring may pick run
    # containers; PySets never does): a caller that compares bytes canonicalises first.
    serialize: Callable[[Any], bytes]       # (MutSet | FrozSet) -> bytes
    deserialize: Callable[[bytes], Any]     # (bytes) -> MutSet

    def __repr__(self) -> str:
        # Short on purpose: the generated dataclass repr printed three lambda addresses,
        # which is what ``help(Store)`` showed for the ``ops=`` default.
        return f'SetOps({self.name!r})'

    def __call__(self, *args, **kwargs):
        # TK173 F12: the CapWords names read as classes, so ``ops=PySets()`` is the natural
        # first try; it used to fail as "'SetOps' object is not callable".
        exported = {'py': 'PySets', 'roaring': 'RoaringSets'}.get(self.name, 'it')
        raise TypeError(f'{exported} is already a SetOps object, not a class: pass '
                        f'ops={exported}, without the parentheses')


_ROARING_COOKIE_NO_RUN = 12346      # portable format, no run containers (what PySets writes)
_ROARING_COOKIE_RUN = 12347         # portable format, run-container flag bitmap follows
_ROARING_ARRAY_MAX = 4096           # an array container holds at most this many values


def _py_serialize(values) -> bytes:
    """Portable roaring bytes of a set of uint32 values, array and bitset containers only.

    The layout is the no-run-container form of the portable format (roaring spec: cookie,
    container count, a (key, cardinality-1) pair per container, a byte offset per
    container, then the containers), so ``pyroaring.BitMap.deserialize`` reads it."""
    import struct
    ordered = sorted(values)
    if ordered and not (0 <= ordered[0] and ordered[-1] <= 0xFFFFFFFF):
        raise ValueError('PySets.serialize: values must be uint32')
    blocks: list[tuple[int, list[int]]] = []
    for v in ordered:
        if blocks and blocks[-1][0] == v >> 16:
            blocks[-1][1].append(v & 0xFFFF)
        else:
            blocks.append((v >> 16, [v & 0xFFFF]))
    head = struct.pack('<II', _ROARING_COOKIE_NO_RUN, len(blocks))
    desc = b''.join(struct.pack('<HH', key, len(lows) - 1) for key, lows in blocks)
    bodies: list[bytes] = []
    for _, lows in blocks:
        if len(lows) > _ROARING_ARRAY_MAX:
            words = [0] * 1024
            for low in lows:
                words[low >> 6] |= 1 << (low & 63)
            bodies.append(struct.pack('<1024Q', *words))
        else:
            bodies.append(struct.pack(f'<{len(lows)}H', *lows))
    offset = len(head) + len(desc) + 4 * len(blocks)
    offsets = []
    for body in bodies:
        offsets.append(offset)
        offset += len(body)
    return head + desc + struct.pack(f'<{len(offsets)}I', *offsets) + b''.join(bodies)


def _py_deserialize(data: bytes) -> set:
    """Read portable roaring bytes (array, bitset AND run containers, either cookie) into
    a builtin ``set``. Raises ``ValueError`` on a cookie it does not know or on bytes that
    end early; it does not validate offsets (it reads the containers in order)."""
    import struct
    view = memoryview(data)
    try:
        (cookie,) = struct.unpack_from('<I', view, 0)
        pos = 4
        has_run = (cookie & 0xFFFF) == _ROARING_COOKIE_RUN
        if has_run:
            size = (cookie >> 16) + 1
            flag_bytes = (size + 7) // 8
            flags = bytes(view[pos:pos + flag_bytes])
            if len(flags) != flag_bytes:
                raise struct.error('short run flags')
            pos += flag_bytes
        elif cookie == _ROARING_COOKIE_NO_RUN:
            (size,) = struct.unpack_from('<I', view, pos)
            pos += 4
            flags = b''
        else:
            raise ValueError(f'unknown roaring cookie {cookie:#x}')
        desc = struct.unpack_from(f'<{2 * size}H', view, pos)
        pos += 4 * size
        if (not has_run) or size >= 4:      # NO_OFFSET_THRESHOLD: offsets are omitted below 4
            pos += 4 * size
        out: set[int] = set()
        for i in range(size):
            high = desc[2 * i] << 16
            card = desc[2 * i + 1] + 1
            if has_run and flags[i >> 3] & (1 << (i & 7)):
                (nruns,) = struct.unpack_from('<H', view, pos)
                pos += 2
                runs = struct.unpack_from(f'<{2 * nruns}H', view, pos)
                pos += 4 * nruns
                for j in range(nruns):
                    start, extra = runs[2 * j], runs[2 * j + 1]
                    out.update(range(high | start, (high | start) + extra + 1))
            elif card > _ROARING_ARRAY_MAX:
                words = struct.unpack_from('<1024Q', view, pos)
                pos += 8192
                for w, word in enumerate(words):
                    while word:
                        low = (word & -word).bit_length() - 1
                        out.add(high | (w << 6) | low)
                        word &= word - 1
            else:
                out.update(high | low for low in struct.unpack_from(f'<{card}H', view, pos))
                pos += 2 * card
        return out
    except struct.error as exc:
        raise ValueError(f'truncated roaring bytes: {exc}') from None


PySets = SetOps(
    name='py',
    new=lambda it=(): set(it),
    freeze=lambda it=(): frozenset(it),
    update=lambda acc, it: acc.update(it),      # builtin set.update: any iterable
    serialize=_py_serialize,
    deserialize=_py_deserialize,
)

try:
    from pyroaring import BitMap, FrozenBitMap
    RoaringSets: SetOps | None = SetOps(
        name='roaring',
        new=lambda it=(): BitMap(it),
        freeze=lambda it=(): FrozenBitMap(it),
        update=lambda acc, it: acc.update(it),  # BitMap.update: iterables + peer BitMaps
        serialize=lambda s: s.serialize(),      # portable format (BitMap and FrozenBitMap)
        deserialize=lambda b: BitMap.deserialize(b),
    )
except ImportError:                 # pyroaring is a declared dependency; guard only for dev envs
    RoaringSets = None

def require_setops(ops: object) -> None:
    """Refuse an ``ops=`` argument that is not a ``SetOps`` object (``ops="pysets"`` used to
    fail later as ``'str' object has no attribute 'new'``)."""
    if not isinstance(ops, SetOps):
        raise TypeError(f'ops must be a SetOps (PySets or RoaringSets, from '
                        f'zanzibar.setengine), not {ops!r}')


# Default is roaring (spec §1); PySets is the always-available fallback.
DEFAULT_SETOPS = RoaringSets if RoaringSets is not None else PySets

# For tests/benchmarks that parametrize over every available implementation.
ALL_SETOPS = [PySets] + ([RoaringSets] if RoaringSets is not None else [])
