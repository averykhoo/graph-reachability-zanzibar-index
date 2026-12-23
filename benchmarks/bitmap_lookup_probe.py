"""TK-332 stage 0: the bitmap-lookup probe (benchmark-only, nothing in ``src/`` changes).

Plan: ``docs/tk332-bitmap-engine-design-2026-12-12.md`` section 9. It opens the EXISTING
``SetEngine`` on an ``atlassian_scale_gen`` world, builds the design's "L0" (one roaring bitmap
row per stored (relation key, subject shape, subject ordinal), plus a STAR row per shape, plus
the transposed object-major rows) IN MEMORY from ``SetEngine.node_sets`` / ``interner``, and
runs a SUBJECT-BOUND, SET-AT-A-TIME evaluator of the schema: for subject ``s`` it computes, per
relation key ``(T, r)``, the bitmap of objects of type ``T`` on which ``s`` has ``r``
(``F[s][(T, r)]``), bottom-up over the strongly connected components of the key dependency
graph, a recursive SCC by least-fixpoint iteration from empty.

Scope, stated plainly (an unsupported feature RAISES; it is never approximated):
  * the subject is a concrete bare entity (``user:u``, or a ghost no tuple mentions);
  * supported: ``Direct`` with bare / ``T:*`` / ``T#p`` restrictions, ``Computed``, ``TTU``,
    ``Union`` / ``Intersection`` / ``Exclusion``, recursion through stored tuples (nested
    ``group#member``, ``page.can_view from parent``);
  * NOT supported (raises ``NotImplementedError``): wildcard usersets ``[T:*#p]``, star
    tuplesets, object wildcards, userset subjects. Neither jira.fga nor confluence.fga uses them.

Measurements (design section 9; the numbers the coordinator takes on an IDLE laptop):
  m1  wall time of one subject-bound lookup, in memory, names NOT resolved (median of --reps). Live BitMaps: NO blob
      deserialization is in it. The Plan is built once (it used to be rebuilt on every call).
  m2  L0 size: rows and serialized bytes, both tables, whole-row vs the design's segmentation
  m3  what one lookup asks the store for: keys FOUND (rows), keys looked up with NO row (point probes and image
      candidates; candidates into a family with no row at all are counted apart), store QUERIES issued per round of
      the evaluation (a recursive family is queried once per round, so ``families_touched`` is not a scan count), and
      RANGE RUNS (maximal runs of consecutive ordinals = the range scans that fetch exactly those keys). With m7 in the
      same process the row also carries the predicted fetch time = counts x m7 costs.
  m4  distinct object-side L0 keys / object nodes one pointwise ``check`` touches (the cone); x m7 point cost if m7 ran
  m5  pin cost of every routine write of tk314 table 3.3 that applies (jira: add issue, set security level, add project
      role member; confluence: restrict a leaf page, restrict the root of the largest subtree, remove a space role
      group, add a user to a top / leaf group), with the top relation pinned: the design's affected set S_aff (6.3,
      computed object-bound BEFORE and AFTER the write) beside the subjects whose pin actually changed, the containers
      and bytes rewritten, and the time to find S_aff, re-evaluate ALL of S_aff (or a stated random sample, mean
      extrapolated and labelled) and compare/serialize: ``write_total_s``
  m6  total bytes of the pin ``F[s][top relation]`` over the subjects, run-optimised
  m7  the SQLite cost the m3 counts are multiplied by: point get that finds a row, point get that finds none, range scan
      fixed + per-row (OLS fit), BitMap.deserialize per blob (OLS on size)
Controls (a control that cannot fail proves nothing: each new one was seen red, output below):
  c1  answers equal ``SetEngine.lookup`` (every lookup subject) and the oracle (a sample); the pointwise ``check`` over
      the object-side rows equals membership in the subject-bound answer
  c2  deliberately broken evaluators are seen to DIFFER (a sabotage with nothing to break says why and is not counted)
  c3  timer control THROUGH the real M1 path (``timed_once``): a 10 ms sleep injected inside ``Evaluator.run`` reads >= 10 ms
  c4  container splitting, which needs > 65,536 ordinals: a synthetic world of 140,001 doc ordinals and three star writes
      (65535, 65536, 140000) must cost 3 containers, equal to roaring's own count and to an independent per-block size
  c5  the M3 counters: a hand-derived synthetic world (hits 4, no-row 4, queries per round [1, 2, 2, 2], range runs 6) and
      a dict-level recount of the rows found on the real world
  c6  the converse lemma of design 6.3 on every routine write: every subject whose pin changed is inside S_aff
  c7  the m7 instrument: rows fetched through the m7 function decode to the L0 bitmaps; an injected delay is seen

Decision rules, as this probe now reads them (``decision_rules`` row; a verdict only at f=1.0 with the modes it reads):
  R1 unpinned is enough: M1 + predicted M3 fetch < 0.25 s for the typical and heavy subjects.
  R2 a pin is affordable: EVERY routine write (apply + find S_aff + re-evaluate S_aff + compare) under MAX_WRITE_S = 5 s,
     the COORDINATOR'S PROVISIONAL choice (2026-12-23), and M6 under 4 GB. The old "under about 20,000 containers"
     half is retired (it cannot fire: dense ordinals give about 10 containers per pin row); containers are still reported.
  R3 THE KILL NUMBER: confluence f=1.0, typical user, page#can_view, M1 + predicted M3 > 0.5 s AND the write
     restrict_largest_subtree_root takes more than 5 s (provisional).
  R4 softer kill: jira heavy user M1 > 0.5 s.   R5: predicted check time above 2 ms means pin the userset layer (not a kill).

Memory (REASONED from tk314 3.1 per-tuple peak / steady and the probe L0, +/- 30%; the probe prints ``memory_estimate`` and
its own ``peak_rss_mb``, and ``--min-free-gb G`` stops it cleanly with exit 3 and a ``stopped_memory_floor`` row):
  f=0.1: jira ~1.0 GB peak, confluence ~1.1 GB; f=1.0: jira ~9.5 GB, confluence ~10.1 GB (the engine's seed replay peak
  dominates; steady state with both L0 sides ~7 GB). If the allocator keeps the seed pages, add up to the L0 (~1.2-1.4 GB per side).

Observed red (f=0.001, literal; the control run with the sabotage named in --break, rc=1):
  c3 --break m1-timer-after:      [c3_timer] {"pass_": false, "injected_reads_at_least_10ms": false, "delta_reads_about_10ms": false, ...}
  c4 --break m5-container-shift:  [c4_container_split] {"pass_": false, "containers": 2, "expected_containers": 3, "containers_roaring": 3, "bits": 3, "bytes": 50, "expected_bytes": 58, ...}
  c5 --break m3-miss-uncounted:   got {"keys_hit": 4, "keys_looked_up_no_row": 0, ... "range_runs": 4, "families_touched": 3} expected no_row 4, runs 6, families 4
  c5 --break m3-rounds-merged:    got "queries_per_round": [7] expected [1, 2, 2, 2]
  c5 --break m3-hit-uncounted:    synthetic keys_hit 1 (expected 4); [c5_real_world] {"pass_": false, "subjects_recounted": 8, "subjects_disagreeing": 7, ...}
  c6 --break m5-saff-drop-star (confluence):    restrict_leaf_page {"containment_ok": false, "s_aff_total": 2, "changed": 84, "violations": 84}
  c6 --break m5-saff-drop-userset (confluence): remove_space_role_group {"containment_ok": false, "s_aff_total": 0, "changed": 34, "violations": 34}
  c6 --break m5-saff-drop-tupleset (jira):      add_issue {"containment_ok": false, "s_aff_total": 2, "changed": 1000, "violations": 998}
  c7 --break m7-deser-skipped:    [c7_m7_instrument] {"pass_": false, "rows_checked": 300, "rows_decoding_wrong": 300, ...}
  --min-free-gb 9999:             [stopped_memory_floor] {"phase": "before_world", "free_gb": 6.03, "floor_gb": 9999.0, "clean": true} rc=3
  ... --break memfloor-ignored:   no stop, [done] rc=0 (the guard is what stopped it)

Every row of the ``--out`` jsonl carries the date, the world's tuple count and the result size
beside any time. Run at f=0.001 / 0.01 for controls on a busy laptop; ``m1`` / ``m3`` timings are
only meaningful on an idle one.

    python -m benchmarks.bitmap_lookup_probe --world jira --scale 0.001 --run c1,c2,c3 --out <jsonl>
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import os
import random
import sqlite3
import statistics
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pyroaring import BitMap
from sqlalchemy import text

from zanzibar.schema import TTU, Computed, Direct, Exclusion, Intersection, Union

from benchmarks import atlassian_scale_gen as gen
from benchmarks.atlassian_scale_bench import build_cell
from benchmarks._harness import rss_mb

STAR = -1                       # the ordinal slot of a star subject row in a fetch key
SEG_THRESHOLD = 8192            # design 4.2: whole-row below, per-container rows above
EMPTY = BitMap()
BLOCK_SHIFT = 16                # a roaring container holds 2**16 ordinals (design 4.2, 6.3)
MAX_WRITE_S = 5.0               # COORDINATOR'S PROVISIONAL CHOICE (2026-12-23): a routine write stays under 5 s
BREAK: set = set()              # instrument sabotages (--break NAME): each one must turn a control red


def broken(name: str) -> bool:
    return name in BREAK


# ---------------------------------------------------------------------------
# Memory: the probe reports its own peak and stops cleanly under a free-memory floor
# ---------------------------------------------------------------------------

class MemoryFloorStop(Exception):
    def __init__(self, phase: str, free_gb: float, floor_gb: float):
        super().__init__(f'free memory {free_gb:.2f} GB under the floor {floor_gb:.2f} GB at {phase}')
        self.phase, self.free_gb, self.floor_gb = phase, free_gb, floor_gb


def free_gb() -> float | None:
    """Available physical memory in GB (Windows GlobalMemoryStatusEx; POSIX /proc/meminfo), None if unknown."""
    try:
        class MS(ctypes.Structure):
            _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                        ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                        ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                        ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                        ('sullAvailExtendedVirtual', ctypes.c_ulonglong)]
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.ullAvailPhys / 2 ** 30
    except Exception:
        pass
    try:
        with open('/proc/meminfo') as fh:
            for line in fh:
                if line.startswith('MemAvailable:'):
                    return int(line.split()[1]) / 2 ** 20
    except Exception:
        pass
    return None


class MemGuard:
    """``check(phase)`` raises MemoryFloorStop when free memory is under ``floor_gb`` (0 = off). It is called
    at every phase boundary, once per subject in every measuring loop, and every 20,000 nodes of the L0 build.
    It cannot interrupt the seeding inside ``build_cell`` (one call), so ``check`` also runs before it."""

    def __init__(self, floor_gb: float = 0.0):
        self.floor_gb = floor_gb
        self.checks = 0
        self.min_free_gb: float | None = None

    def check(self, phase: str) -> None:
        self.checks += 1
        if self.floor_gb <= 0:
            return
        f = free_gb()
        if f is None:
            return
        self.min_free_gb = f if self.min_free_gb is None else min(self.min_free_gb, f)
        if f < self.floor_gb and not broken('memfloor-ignored'):
            raise MemoryFloorStop(phase, f, self.floor_gb)


GUARD = MemGuard()

TARGETS = {                     # the top relation first; the others are what it rests on
    'jira': [('ticket', 'can_view'), ('ticket', 'browse')],
    'confluence': [('page', 'can_view')],
}
SABOTAGES = ('drop-and', 'drop-but-not', 'drop-star', 'one-round')


# ---------------------------------------------------------------------------
# L0: ordinals and rows, built in memory from the set engine's own state
# ---------------------------------------------------------------------------

class Ords:
    """Per-type dense ordinals, allocated on first mention, never reused (design 4.1)."""

    def __init__(self) -> None:
        self.of: dict[str, dict[str, int]] = {}
        self.names: dict[str, list[str]] = {}

    def get(self, t: str, n: str) -> int:
        m = self.of.setdefault(t, {})
        o = m.get(n)
        if o is None:
            o = m[n] = len(m)
            self.names.setdefault(t, []).append(n)
        return o

    def find(self, t: str, n: str):
        return self.of.get(t, {}).get(n)

    def release(self, t: str, n: str) -> None:
        """Undo the most recent ``get`` that allocated (M5 puts a write back exactly)."""
        assert self.names[t][-1] == n and self.of[t][n] == len(self.of[t]) - 1, 'release: not the last ordinal'
        self.names[t].pop()
        del self.of[t][n]


class RowMap:
    """subject ordinal -> bitmap of object ordinals, for one (T, r, subject shape)."""
    __slots__ = ('rows', 'keys')

    def __init__(self) -> None:
        self.rows: dict[int, BitMap] = {}
        self.keys = BitMap()

    def add(self, sord: int, oord: int) -> None:
        bm = self.rows.get(sord)
        if bm is None:
            bm = self.rows[sord] = BitMap()
            self.keys.add(sord)
        bm.add(oord)


class ObjRow:
    """One object-side row: the subject ordinals of one shape stored on one object node."""
    __slots__ = ('bm', 'star')

    def __init__(self) -> None:
        self.bm = BitMap()
        self.star = False


class L0:
    def __init__(self) -> None:
        self.ords = Ords()
        self.subj: dict[tuple, dict[tuple, RowMap]] = {}       # (T,r) -> (st,sp) -> RowMap
        self.star: dict[tuple, dict[tuple, BitMap]] = {}       # (T,r) -> (st,sp) -> objects holding the star subject
        self.obj: dict[tuple, dict[int, dict[tuple, ObjRow]]] | None = None   # (T,r) -> oord -> (st,sp) -> ObjRow
        self.tuples = 0

    @classmethod
    def from_engine(cls, eng, with_obj: bool) -> 'L0':
        l0 = cls()
        if with_obj:
            l0.obj = {}
        key_of = eng.interner.key_of
        for i, (oid, ns) in enumerate(eng.node_sets.items()):
            if i % 20000 == 0:
                GUARD.check('l0_build')
            ot, on, rel = key_of[oid]
            if on == '*':
                raise NotImplementedError(f'object wildcard node {(ot, on, rel)}: not supported by the probe')
            oord = l0.ords.get(ot, on)
            for sids in (ns.entities, ns.usersets):
                for sid in sids:
                    st, sn, sp = key_of[sid]
                    l0.tuples += 1
                    shape = (st, sp)
                    if sn == '*':
                        l0.star.setdefault((ot, rel), {}).setdefault(shape, BitMap()).add(oord)
                        if with_obj:
                            l0.obj.setdefault((ot, rel), {}).setdefault(oord, {}).setdefault(shape, ObjRow()).star = True
                    else:
                        sord = l0.ords.get(st, sn)
                        rm = l0.subj.setdefault((ot, rel), {}).get(shape)
                        if rm is None:
                            rm = l0.subj[(ot, rel)][shape] = RowMap()
                        rm.add(sord, oord)
                        if with_obj:
                            l0.obj.setdefault((ot, rel), {}).setdefault(oord, {}).setdefault(shape, ObjRow()).bm.add(sord)
        return l0


def l0_apply(l0: L0, op: str, raw: tuple) -> bool:
    """Apply one write (``add`` / ``remove`` of a raw tuple ``(sp, st, sn, rel, ot, on)``) to every L0 side, as
    ``L0.from_engine`` would have built it. Returns whether anything changed (a duplicate add or an absent remove
    is a no-op, and M5 refuses to measure a no-op)."""
    sp, st, sn, rel, ot, on = raw
    shape = (st, sp)
    key = (ot, rel)
    if op == 'add':
        oord = l0.ords.get(ot, on)
        if sn == '*':
            bm = l0.star.setdefault(key, {}).setdefault(shape, BitMap())
            if oord in bm:
                return False
            bm.add(oord)
            if l0.obj is not None:
                l0.obj.setdefault(key, {}).setdefault(oord, {}).setdefault(shape, ObjRow()).star = True
        else:
            sord = l0.ords.get(st, sn)
            rm = l0.subj.setdefault(key, {}).setdefault(shape, RowMap())
            if sord in rm.rows and oord in rm.rows[sord]:
                return False
            rm.add(sord, oord)
            if l0.obj is not None:
                l0.obj.setdefault(key, {}).setdefault(oord, {}).setdefault(shape, ObjRow()).bm.add(sord)
        l0.tuples += 1
        return True
    assert op == 'remove', op
    oord = l0.ords.find(ot, on)
    if oord is None:
        return False
    if sn == '*':
        bm = l0.star.get(key, {}).get(shape)
        if bm is None or oord not in bm:
            return False
        bm.discard(oord)
        if l0.obj is not None:
            row = l0.obj[key][oord][shape]
            row.star = False
            if not row.bm:
                del l0.obj[key][oord][shape]
                if not l0.obj[key][oord]:
                    del l0.obj[key][oord]
    else:
        sord = l0.ords.find(st, sn)
        rm = l0.subj.get(key, {}).get(shape)
        if sord is None or rm is None or sord not in rm.rows or oord not in rm.rows[sord]:
            return False
        rm.rows[sord].discard(oord)
        if not rm.rows[sord]:
            del rm.rows[sord]
            rm.keys.discard(sord)
        if l0.obj is not None:
            row = l0.obj[key][oord][shape]
            row.bm.discard(sord)
            if not row.bm and not row.star:
                del l0.obj[key][oord][shape]
                if not l0.obj[key][oord]:
                    del l0.obj[key][oord]
    l0.tuples -= 1
    return True


# ---------------------------------------------------------------------------
# The subject-bound evaluator
# ---------------------------------------------------------------------------

def _directs(expr):
    if isinstance(expr, Direct):
        yield expr
    elif isinstance(expr, (Union, Intersection)):
        for c in expr.children:
            yield from _directs(c)
    elif isinstance(expr, Exclusion):
        yield from _directs(expr.base)
        yield from _directs(expr.subtract)


def _has(exprs, cls) -> bool:
    stack = list(exprs)
    while stack:
        e = stack.pop()
        if isinstance(e, cls):
            return True
        if isinstance(e, (Union, Intersection)):
            stack.extend(e.children)
        elif isinstance(e, Exclusion):
            stack.extend((e.base, e.subtract))
    return False


def _restr(direct) -> frozenset:
    return frozenset((r.type, r.predicate, r.wildcard) for r in direct.restrictions)


class Plan:
    """Schema analysis for a set of target keys: the dependency closure and its SCCs, dependencies first."""

    def __init__(self, ast: dict, targets: list):
        self.ast = ast
        self.ts_types: dict = {}
        self.deps: dict = {}
        stack = list(targets)
        while stack:
            k = stack.pop()
            if k in self.deps or k not in ast:
                continue
            self.deps[k] = sorted(self._deps_of(k, ast[k]))
            stack.extend(self.deps[k])
        self.sccs = self._tarjan()
        self.recursive = {tuple(c): (len(c) > 1 or c[0] in self.deps[c[0]]) for c in self.sccs}

    def parent_types(self, T: str, ts: str) -> list:
        k = (T, ts)
        if k not in self.ts_types:
            ts_ = {r.type for d in _directs(self.ast[k]) for r in d.restrictions if r.predicate == '...' and not r.wildcard}
            self.ts_types[k] = sorted(ts_)
        return self.ts_types[k]

    def _deps_of(self, k, expr) -> set:
        T = k[0]
        out: set = set()

        def walk(e):
            if isinstance(e, Direct):
                for r in e.restrictions:
                    if r.predicate != '...' and not r.wildcard:
                        out.add((r.type, r.predicate))
            elif isinstance(e, Computed):
                out.add((T, e.relation))
            elif isinstance(e, TTU):
                for pt in self.parent_types(T, e.tupleset_rel):
                    if (pt, e.target_rel) in self.ast:
                        out.add((pt, e.target_rel))
            elif isinstance(e, (Union, Intersection)):
                for c in e.children:
                    walk(c)
            elif isinstance(e, Exclusion):
                walk(e.base)
                walk(e.subtract)
        walk(expr)
        return out

    def _tarjan(self) -> list:
        index, low, onstack, st, out, n = {}, {}, set(), [], [], [0]

        def sc(v):
            index[v] = low[v] = n[0]
            n[0] += 1
            st.append(v)
            onstack.add(v)
            for w in self.deps[v]:
                if w not in self.deps:
                    continue
                if w not in index:
                    sc(w)
                    low[v] = min(low[v], low[w])
                elif w in onstack:
                    low[v] = min(low[v], index[w])
            if low[v] == index[v]:
                comp = []
                while True:
                    w = st.pop()
                    onstack.discard(w)
                    comp.append(w)
                    if w == v:
                        break
                out.append(sorted(comp))
        for v in sorted(self.deps):
            if v not in index:
                sc(v)
        return out                       # a component is emitted after everything it depends on


def check_supported(ast: dict, l0: L0) -> None:
    for (T, r), expr in ast.items():
        for d in _directs(expr):
            for q in d.restrictions:
                if q.wildcard and q.predicate != '...':
                    raise NotImplementedError(f'wildcard userset [{q.type}:*#{q.predicate}] at {(T, r)}')
        stack = [expr]
        while stack:
            e = stack.pop()
            if isinstance(e, TTU) and l0.star.get((T, e.tupleset_rel)):
                raise NotImplementedError(f'star tupleset parent at {(T, e.tupleset_rel)}')
            if isinstance(e, (Union, Intersection)):
                stack.extend(e.children)
            elif isinstance(e, Exclusion):
                stack.extend((e.base, e.subtract))


class Evaluator:
    """Subject-bound evaluation of F[s][(T, r)] over L0. ``track`` (a Track or None) records the
    L0 rows it reads; ``sabotage`` installs a deliberately wrong evaluator (control c2)."""

    def __init__(self, l0: L0, plan: Plan, s_type: str, s_name: str, track=None, sabotage: str | None = None,
                 inject_delay: float = 0.0):
        self.l0, self.plan, self.ast = l0, plan, plan.ast
        self.inject_delay = inject_delay          # control c3: slept INSIDE run(), i.e. inside the timed region
        self.st, self.sn = s_type, s_name
        self.sord = l0.ords.find(s_type, s_name)          # None for a ghost: a subject no tuple mentions
        self.track = track
        self.sab = sabotage
        self.F: dict = {}
        self._img: dict = {}
        self.rounds = 0
        self.row_reads = 0

    # -- row access -------------------------------------------------------
    def _row(self, T, r, st, sp, sord):
        """One point lookup of the key (T, r, st, sp, sord). A key with no row is a lookup that finds nothing:
        the Track counts it (M3 'keys looked up with no row'), not only the rows found."""
        rm = self.l0.subj.get((T, r), {}).get((st, sp))
        if rm is None:
            if self.track is not None:
                self.track.point(T, r, st, sp, sord, None, family_absent=True)
            return None
        bm = rm.rows.get(sord)
        if bm is not None:
            self.row_reads += 1
        if self.track is not None:
            self.track.point(T, r, st, sp, sord, bm)
        return bm

    def _star(self, T, r, st, sp):
        bm = self.l0.star.get((T, r), {}).get((st, sp))
        if bm is not None:
            self.row_reads += 1
        if self.track is not None:
            self.track.point(T, r, st, sp, STAR, bm, family_absent=bm is None and not self.l0.star.get((T, r)))
        return bm

    def _image(self, T, r, st, sp, Fset: BitMap) -> BitMap:
        """Union of the rows of (T, r, st, sp) whose subject ordinal is in Fset. Incremental across the
        fixpoint rounds: only the ordinals new since the last call are fetched (the image is a union
        homomorphism, so image(F u D) = image(F) u image(D))."""
        rm = self.l0.subj.get((T, r), {}).get((st, sp))
        if not Fset:
            return EMPTY
        if rm is None:
            if self.track is not None:          # a query into a family with no row at all: every candidate misses
                self.track.image(T, r, st, sp, Fset, EMPTY, absent=True)
            return EMPTY
        ck = (T, r, st, sp)
        seen, acc = self._img.get(ck, (EMPTY, EMPTY))
        if not seen <= Fset:
            seen, acc = EMPTY, EMPTY
        cand = Fset - seen                      # the keys the store would be asked for (it cannot know which exist)
        delta = cand & rm.keys
        if self.track is not None and cand:
            self.track.image(T, r, st, sp, cand, delta, absent=False)
        if delta:
            bms = []
            for o in delta:
                bm = rm.rows[o]
                bms.append(bm)
                if self.track is not None and not broken('m3-hit-uncounted'):
                    self.track.note(T, r, st, sp, o, bm)
            self.row_reads += len(bms)
            acc = acc.union(*bms) if len(bms) > 1 else acc | bms[0]
        self._img[ck] = (Fset.copy(), acc)
        return acc

    # -- expression evaluation -------------------------------------------
    def _eval(self, expr, T: str, r: str) -> BitMap:
        if isinstance(expr, Union):
            out = EMPTY
            for c in expr.children:
                v = self._eval(c, T, r)
                out = v if not out else (out | v)
            return out
        if isinstance(expr, Intersection):
            if self.sab == 'drop-and':                   # c2: the `and` forgets every arm but the first
                return self._eval(expr.children[0], T, r)
            out = None
            for c in expr.children:
                v = self._eval(c, T, r)
                out = v if out is None else (out & v)
                if not out:
                    return EMPTY
            return out
        if isinstance(expr, Exclusion):
            base = self._eval(expr.base, T, r)
            if self.sab == 'drop-but-not' or not base:   # c2: `but not` subtracts nothing
                return base
            return base - self._eval(expr.subtract, T, r)
        if isinstance(expr, Direct):
            return self._direct(expr, T, r)
        if isinstance(expr, Computed):
            return self.F.get((T, expr.relation), EMPTY)
        if isinstance(expr, TTU):
            out = EMPTY
            for pt in self.plan.parent_types(T, expr.tupleset_rel):
                Fp = self.F.get((pt, expr.target_rel))
                if Fp:
                    out = out | self._image(T, expr.tupleset_rel, pt, '...', Fp)
            return out
        raise TypeError(f'unknown AST node {expr!r}')

    def _direct(self, d: Direct, T: str, r: str) -> BitMap:
        restr = _restr(d)
        out = EMPTY
        if (self.st, '...', False) in restr and self.sord is not None:
            bm = self._row(T, r, self.st, '...', self.sord)
            if bm is not None:
                out = out | bm
        if (self.st, '...', True) in restr and self.sab != 'drop-star':   # c2: the star row is forgotten
            bm = self._star(T, r, self.st, '...')
            if bm is not None:
                out = out | bm
        for (ut, up, w) in restr:
            if up != '...' and not w:
                out = out | self._image(T, r, ut, up, self.F.get((ut, up), EMPTY))
        return out

    # -- fixpoint over the SCCs -------------------------------------------
    def run(self) -> dict:
        if self.inject_delay:
            time.sleep(self.inject_delay)
        tr = self.track
        for comp in self.plan.sccs:
            for k in comp:
                self.F[k] = BitMap()
            if not self.plan.recursive[tuple(comp)]:
                (k,) = comp
                if tr is not None:
                    tr.begin_round()
                self.F[k] = self._eval(self.ast[k], *k)
                continue
            for _ in range(1_000_000):
                self.rounds += 1
                if tr is not None:
                    tr.begin_round()
                changed = False
                for k in comp:
                    new = self._eval(self.ast[k], *k)
                    if new != self.F[k]:
                        self.F[k] = new
                        changed = True
                if not changed or self.sab == 'one-round':   # c2: the recursion is cut after one round
                    break
            else:                                         # pragma: no cover
                raise RuntimeError(f'no fixpoint for {comp}')
        return self.F


class Track:
    """What one evaluation asks the store for. A KEY is (T, r, st, sp, sord); a FAMILY is (T, r, st, sp).
      * hits    : keys looked up that have a row (the rows M3 used to count, with bytes and bits)
      * misses  : keys looked up with NO row, in a family that has rows (a point probe, or an image candidate)
      * absent  : candidates looked up in a family with no row at all (a store with a family catalogue skips these)
      * queries : store round trips per ROUND (one pass over an SCC; a recursive SCC has one per fixpoint round):
                  point (one key), star (one key), image (one batched fetch of all new candidates of a family)
      * runs    : maximal runs of CONSECUTIVE ordinals looked up (hits and misses) per family: the number of range
                  scans needed to fetch exactly the looked-up keys and nothing else
    A recursive family is queried once per round, so queries are NOT the number of families touched."""

    def __init__(self) -> None:
        self.keys: dict = {}                 # hit key -> BitMap
        self.hit_bm: dict = {}               # family -> BitMap of hit ordinals
        self.miss_bm: dict = {}              # family -> BitMap of miss ordinals (family present)
        self.absent_bm: dict = {}            # family -> BitMap of candidate ordinals (family has no row)
        self.star_miss = 0
        self.rounds: list = [[0, 0, 0]]      # per round: [point, star, image] queries issued
        self.point_q = self.image_q = 0

    def begin_round(self) -> None:
        if not broken('m3-rounds-merged'):   # c5 sabotage: every round's queries pile into one bucket
            self.rounds.append([0, 0, 0])

    def note(self, T, r, st, sp, sord, bm) -> None:
        self.keys[(T, r, st, sp, sord)] = bm
        if sord != STAR:
            self.hit_bm.setdefault((T, r, st, sp), BitMap()).add(sord)

    def point(self, T, r, st, sp, sord, bm, family_absent: bool = False) -> None:
        if sord == STAR:
            self.rounds[-1][1] += 1
        else:
            self.rounds[-1][0] += 1
        self.point_q += 1
        if bm is not None:
            self.note(T, r, st, sp, sord, bm)
        elif sord == STAR:
            self.star_miss += 1
        elif not broken('m3-miss-uncounted'):
            (self.absent_bm if family_absent else self.miss_bm).setdefault((T, r, st, sp), BitMap()).add(sord)

    def image(self, T, r, st, sp, cand: BitMap, hits: BitMap, absent: bool) -> None:
        self.rounds[-1][2] += 1
        self.image_q += 1
        if absent:
            self.absent_bm.setdefault((T, r, st, sp), BitMap()).update(cand)
            return
        miss = cand - hits
        if miss and not broken('m3-miss-uncounted'):
            self.miss_bm.setdefault((T, r, st, sp), BitMap()).update(miss)

    def runs(self) -> int:
        """Range scans for the looked-up keys of families that have rows: runs of consecutive ordinals."""
        fams = set(self.hit_bm) | set(self.miss_bm)
        n = 0
        for f in fams:
            ords = self.hit_bm.get(f, BitMap()) | self.miss_bm.get(f, BitMap())
            prev = None
            for o in ords:
                if prev is None or o != prev + 1:
                    n += 1
                prev = o
        return n

    def summary(self) -> dict:
        fams = {k[:4] for k in self.keys} | set(self.miss_bm)
        miss = sum(len(b) for b in self.miss_bm.values())
        absent = sum(len(b) for b in self.absent_bm.values())
        per_round = [sum(x) for x in self.rounds if sum(x)]
        hits = len(self.keys)
        return dict(distinct_keys=hits, keys_hit=hits, keys_looked_up_no_row=miss + self.star_miss,
                    keys_looked_up_family_absent=absent,
                    keys_looked_up_total=hits + miss + self.star_miss + absent,
                    families_touched=len(fams),            # NOT the number of range scans: see range_runs
                    range_runs=self.runs(),
                    queries_total=self.point_q + self.image_q, point_queries=self.point_q, image_queries=self.image_q,
                    queries_per_round=per_round, rounds_with_queries=len(per_round),
                    star_rows=sum(1 for k in self.keys if k[4] == STAR),
                    fetched_bytes=sum(len(bm.serialize()) for bm in self.keys.values()),
                    fetched_bits=sum(len(bm) for bm in self.keys.values()))


# ---------------------------------------------------------------------------
# The pointwise check over the object-side rows (m4, and the c1 cross-direction control)
# ---------------------------------------------------------------------------

class PointCheck:
    def __init__(self, l0: L0, ast: dict, s_type: str, s_name: str, track: dict | None = None):
        assert l0.obj is not None
        self.l0, self.ast = l0, ast
        self.st, self.sn = s_type, s_name
        self.sord = l0.ords.find(s_type, s_name)
        self.track = track               # key -> None, object-side keys (T, r, oord, st, sp)
        self.nodes: set = set()          # distinct (T, r, oord)

    def check(self, T: str, r: str, oord: int) -> bool:
        memo: dict = {}
        stack: dict = {}
        INF = float('inf')
        low = [INF]
        l0, ast = self.l0, self.ast

        def sat(T, o, r):
            key = (T, o, r)
            c = memo.get(key)
            if c is not None:
                return c
            if key in stack:
                low[0] = min(low[0], stack[key])
                return False
            expr = ast.get((T, r))
            if expr is None:
                memo[key] = False
                return False
            self.nodes.add(key)
            depth = len(stack)
            stack[key] = depth
            outer, low[0] = low[0], INF
            res = ev(expr, T, o, r)
            mine = low[0]
            del stack[key]
            if mine >= depth:
                memo[key] = res
                low[0] = outer
            else:
                low[0] = min(outer, mine)
            return res

        def rows(T, r, o):
            row = l0.obj.get((T, r), {}).get(o, {})
            if self.track is not None:
                for shape in row:
                    self.track[(T, r, o) + shape] = None
            return row

        def ev(expr, T, o, r):
            if isinstance(expr, Union):
                return any(ev(c, T, o, r) for c in expr.children)
            if isinstance(expr, Intersection):
                return all(ev(c, T, o, r) for c in expr.children)
            if isinstance(expr, Exclusion):
                return ev(expr.base, T, o, r) and not ev(expr.subtract, T, o, r)
            if isinstance(expr, Computed):
                return sat(T, o, expr.relation)
            if isinstance(expr, TTU):
                for (pt, pp), row in rows(T, expr.tupleset_rel, o).items():
                    if pp != '...':
                        raise NotImplementedError('userset parent in a tupleset')
                    for p in row.bm:
                        if sat(pt, p, expr.target_rel):
                            return True
                return False
            if isinstance(expr, Direct):
                restr = _restr(expr)
                for (st, sp), row in rows(T, r, o).items():
                    if sp == '...':
                        if st == self.st:
                            if (st, '...', False) in restr and self.sord is not None and self.sord in row.bm:
                                return True
                            if (st, '...', True) in restr and row.star:
                                return True
                    elif (st, sp, False) in restr:
                        for u in row.bm:
                            if sat(st, u, sp):
                                return True
                return False
            raise TypeError(expr)
        return sat(T, oord, r)


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

class Out:
    def __init__(self, path: Path, ctx: dict):
        self.path, self.ctx = path, ctx
        path.parent.mkdir(parents=True, exist_ok=True)

    def row(self, measure: str, **kw) -> dict:
        rec = dict(date=date.today().isoformat(), measure=measure, **self.ctx, **kw)
        with self.path.open('a') as fh:
            fh.write(json.dumps(rec, default=str) + '\n')
        print(f'[{measure}] ' + json.dumps(kw, default=str)[:300], flush=True)
        return rec


class _Quiet:
    """Stands in for the bench's Log / Watchdog (build_cell only emits and sets phases)."""
    db_path = None
    build_cap = 3600.0

    def emit(self, phase, **kw):
        print(f'[build:{phase}] ' + json.dumps(kw, default=str)[:300], flush=True)

    def set_phase(self, *a, **k):
        return None


def names_of(l0: L0, T: str, bm: BitMap) -> set:
    nm = l0.ords.names.get(T, [])
    return {nm[o] for o in bm}


def engine_names(eng, res, T: str, r: str):
    """(object names with (T, r) in a SetEngine lookup result, its markers for that shape)."""
    f = eng.filter_result(res, T, r)
    keys = eng.result_keys(f)
    return {k[1] for k in keys}, sorted(f.markers)


# ---------------------------------------------------------------------------
# The runs
# ---------------------------------------------------------------------------

def get_plan(ast, plans: dict, targets) -> Plan:
    """The Plan is built ONCE per target tuple (the old ``setdefault(.., Plan(..))`` rebuilt it on every call)."""
    key = tuple(targets)
    plan = plans.get(key)
    if plan is None:
        plan = plans[key] = Plan(ast, list(targets))
    return plan


def evaluate(l0, ast, plans: dict, targets, s_type, s_name, **kw) -> Evaluator:
    ev = Evaluator(l0, get_plan(ast, plans, targets), s_type, s_name, **kw)
    ev.run()
    return ev


def timed_once(l0, ast, plans, targets, s_type, s_name, inject_delay: float = 0.0, **kw):
    """THE timed lookup: M1, the M5 re-evaluation and control c3 all call this one function (and the Plan is
    built before the clock starts). Returns (seconds, evaluator)."""
    get_plan(ast, plans, targets)
    t0 = time.perf_counter()
    ev = evaluate(l0, ast, plans, targets, s_type, s_name, inject_delay=inject_delay, **kw)
    if broken('m1-timer-after'):             # c3 sabotage: the clock starts after the work
        t0 = time.perf_counter()
    return time.perf_counter() - t0, ev


def run_c1(eng, sess, l0, ast, plans, subjects, out: Out, args) -> bool:
    """c1: the probe's bitmaps equal SetEngine.lookup for every lookup subject, and the oracle on a sample."""
    keys_all = sorted(ast) if args.c1_scope == 'all' else list(TARGETS[args.world])
    ok = True
    n_cmp = 0
    n_nonempty = 0
    mism: list = []
    t_start = time.monotonic()
    for label, u in subjects:
        res = eng.lookup('...', 'user', u)
        ev = evaluate(l0, ast, plans, keys_all, 'user', u)
        for (T, r) in keys_all:
            n_cmp += 1
            want, markers = engine_names(eng, res, T, r)
            got = names_of(l0, T, ev.F.get((T, r), EMPTY))
            n_nonempty += bool(want)
            if want != got or markers:
                ok = False
                mism.append(dict(subject=u, label=label, key=f'{T}#{r}', engine=len(want), probe=len(got),
                                 only_engine=sorted(want - got)[:5], only_probe=sorted(got - want)[:5], markers=markers))
    out.row('c1_engine_lookup', pass_=ok, subjects=len(subjects), keys=len(keys_all), comparisons=n_cmp,
            nonempty_engine_answers=n_nonempty, mismatches=len(mism), first_mismatches=mism[:5], scope=args.c1_scope,
            wall_note='not a result')
    # the oracle on a sample: half the queries are members of the probe's answer, half are not
    from tests.oracle import Oracle, OracleTuple
    rows = sess.execute(text('select subject_predicate, subject_type, subject_name, relation, object_type, object_name '
                             "from zanzibar_relation_tuple where store_id = 'sets'")).all()
    orc = Oracle(gen.schema_text(args.world), [OracleTuple(*x) for x in rows])
    rnd = random.Random(20261222)
    top_T, top_r = TARGETS[args.world][0]
    objs = l0.ords.names.get(top_T, [])
    sample: list = []
    for i in range(args.oracle_sample):
        label, u = subjects[rnd.randrange(len(subjects))]
        ev = evaluate(l0, ast, plans, [(top_T, top_r)], 'user', u)
        F = ev.F[(top_T, top_r)]
        if i % 2 == 0 and F:                                  # a member of the probe's answer
            fl = F.to_array()
            o = fl[rnd.randrange(len(fl))]
        else:                                                 # a NON-member where one exists (negatives must be real)
            o = rnd.randrange(len(objs))
            for _ in range(50):
                if o not in F:
                    break
                o = rnd.randrange(len(objs))
        sample.append((u, o, o in F))
    bad = []
    pos = 0
    for u, o, probe_says in sample:
        pos += probe_says
        want = orc.check('...', 'user', u, top_r, top_T, objs[o])
        if want != probe_says:
            bad.append((u, objs[o], want, probe_says))
    out.row('c1_oracle_sample', pass_=not bad, queries=len(sample), probe_true=pos, probe_false=len(sample) - pos,
            mismatches=len(bad),
            first_mismatches=bad[:5], key=f'{top_T}#{top_r}')
    ok = ok and not bad
    # cross-direction: the pointwise check over the object-side rows agrees with the subject-bound answer
    pc_bad = 0
    pc_n = 0
    for label, u in subjects:
        ev = evaluate(l0, ast, plans, [(top_T, top_r)], 'user', u)
        F = ev.F[(top_T, top_r)]
        pcheck = PointCheck(l0, ast, 'user', u)
        picks = [rnd.randrange(len(objs)) for _ in range(args.point_sample)]
        if F:
            fl = F.to_array()
            picks += [fl[rnd.randrange(len(fl))] for _ in range(args.point_sample)]
        for o in picks:
            pc_n += 1
            if pcheck.check(top_T, top_r, o) != (o in F):
                pc_bad += 1
    out.row('c1_pointcheck_vs_lookup', pass_=pc_bad == 0, queries=pc_n, mismatches=pc_bad, key=f'{top_T}#{top_r}')
    out.row('c1_summary', pass_=ok and pc_bad == 0, elapsed_note='not a result')
    return ok and pc_bad == 0


def run_c2(eng, l0, ast, plans, subjects, out: Out, args) -> bool:
    """c2: each deliberately broken evaluator must DIFFER from SetEngine.lookup on some subject."""
    keys = list(TARGETS[args.world])
    wants = {}
    for label, u in subjects:
        res = eng.lookup('...', 'user', u)
        wants[u] = {k: engine_names(eng, res, *k)[0] for k in keys}
    all_seen = True
    plan = get_plan(ast, plans, keys)
    exprs = [ast[k] for k in plan.deps]
    has = {'drop-and': _has(exprs, Intersection), 'drop-but-not': _has(exprs, Exclusion),
           'one-round': any(plan.recursive.values()) and (args.world == 'confluence' or args.group_depth > 0),   # flat groups need one round
           'drop-star': any(q.wildcard and q.predicate == '...' for e in exprs for d in _directs(e) for q in d.restrictions)}
    why_not = {'drop-and': 'the schema closure of the targets has no `and`',
               'drop-but-not': 'the schema closure of the targets has no `but not`',
               'drop-star': 'the schema closure of the targets has no subject star restriction',
               'one-round': ('the closure has no recursion' if not any(plan.recursive.values()) else
                             'the groups are FLAT in this world (--group-depth 0): the recursion reaches its fixpoint in one round, '
                             'so cutting it after one round cannot differ')}
    for sab in SABOTAGES:
        if not has[sab]:        # a sabotage that has nothing to break cannot differ: say why, do not fail
            out.row('c2_sabotage', sabotage=sab, applicable=False, note=why_not[sab] + ': nothing to sabotage, not counted')
            continue
        diff_subjects = 0
        diff_keys = 0
        first = None
        for label, u in subjects:
            ev = evaluate(l0, ast, plans, keys, 'user', u, sabotage=sab)
            d = [f'{k[0]}#{k[1]}' for k in keys if names_of(l0, k[0], ev.F.get(k, EMPTY)) != wants[u][k]]
            if d:
                diff_subjects += 1
                diff_keys += len(d)
                first = first or dict(subject=u, label=label, keys=d)
        seen = diff_subjects > 0
        all_seen = all_seen and seen
        out.row('c2_sabotage', sabotage=sab, seen_to_differ=seen, subjects_differing=diff_subjects,
                subjects=len(subjects), keys_differing=diff_keys, first=first,
                note=None if seen else 'NOT seen to differ at this world/scale: this sabotage is not a working control here')
    # the pointwise check's instrument: corrupt the OBJECT-side rows (clear every star flag) and the
    # cross-direction comparison against the subject-bound answer must go red
    T0, r0 = keys[0]
    objs_n = len(l0.ords.names.get(T0, []))
    rnd = random.Random(1)
    flagged = [row for per in l0.obj.values() for shapes in per.values() for row in shapes.values() if row.star]
    for row in flagged:
        row.star = False
    try:
        pc_diff = 0
        for label, u in subjects:
            F = evaluate(l0, ast, plans, [keys[0]], 'user', u).F[keys[0]]
            pc = PointCheck(l0, ast, 'user', u)
            picks = [int(x) for x in F.to_array()[:200]] + [rnd.randrange(objs_n) for _ in range(50)]
            pc_diff += sum(pc.check(T0, r0, o) != (o in F) for o in picks)
    finally:
        for row in flagged:
            row.star = True
    seen = pc_diff > 0
    all_seen = all_seen and seen
    out.row('c2_sabotage', sabotage='obj-side-star-flags-cleared', seen_to_differ=seen, star_rows_cleared=len(flagged),
            disagreements=pc_diff, note=None if seen else 'NOT seen to differ')
    # the unbroken evaluator, same code path, must NOT differ (the instrument is not just always-different)
    clean = 0
    for label, u in subjects:
        ev = evaluate(l0, ast, plans, keys, 'user', u)
        clean += sum(names_of(l0, k[0], ev.F.get(k, EMPTY)) != wants[u][k] for k in keys)
    out.row('c2_clean_baseline', pass_=clean == 0, keys_differing=clean)
    out.row('c2_summary', pass_=all_seen and clean == 0)
    return all_seen and clean == 0


RESULTS: dict = dict(m1={}, m3={}, m4={}, m5={}, m6={}, m7={})
COSTS: dict = {}                # filled by m7: the measured SQLite per-key / per-range / deserialize costs (microseconds)


def run_c3(l0, ast, plans, subjects, out: Out, args) -> bool:
    """c3: timer sanity THROUGH THE REAL M1 PATH. ``timed_once`` is the one function M1, the M5 re-evaluation and this
    control call; the 10 ms delay is slept inside ``Evaluator.run`` (inject_delay), i.e. inside the timed region of
    that function, so a timer that starts after the work (``--break m1-timer-after``) reads ~0 and the control
    goes red. Pass/fail only: no timing is a result."""
    label, u = subjects[0]
    targets = list(TARGETS[args.world])
    plain = min(timed_once(l0, ast, plans, targets, 'user', u)[0] for _ in range(3))
    slept = timed_once(l0, ast, plans, targets, 'user', u, inject_delay=0.01)[0]
    ok = (slept - plain) >= 0.009 and slept >= 0.01
    out.row('c3_timer', pass_=ok, injected_reads_at_least_10ms=slept >= 0.01, delta_reads_about_10ms=(slept - plain) >= 0.009,
            path='timed_once (the function run_m1 and the M5 re-evaluation call)', note='control only; no timing is a result')
    return ok


def run_m1(l0, ast, plans, subjects, out: Out, args) -> None:
    for T_r in TARGETS[args.world]:
        for label, u in subjects:
            GUARD.check('m1')
            reps = []
            ev = None
            for _ in range(args.reps):
                gc.collect()
                t, ev = timed_once(l0, ast, plans, [T_r], 'user', u)
                reps.append(t)
            med = statistics.median(reps)
            RESULTS['m1'].setdefault((f'{T_r[0]}#{T_r[1]}', label), []).append(med)
            out.row('m1', target=f'{T_r[0]}#{T_r[1]}', subject_class=label, subject=u,
                    result_size=len(ev.F[T_r]), time_s=round(med, 6),
                    reps_s=[round(x, 6) for x in reps], fixpoint_rounds=ev.rounds, row_reads=ev.row_reads,
                    names_resolved=False, plan_built_once=True,
                    note='live in-memory BitMaps: NO blob deserialization is in this time (m7 measures it; m3 predicts the I/O)')


def predict_fetch(tr: dict) -> dict:
    """The M3 counts times the m7 per-key / per-range costs (seconds). {} when m7 did not run in this process."""
    if not COSTS:
        return {}
    c = COSTS
    deser = (tr['keys_hit'] * c['deser_a_us'] + tr['fetched_bytes'] * c['deser_b_us_per_byte']) / 1e6
    point = (tr['keys_hit'] * c['point_hit_us'] + tr['keys_looked_up_no_row'] * c['point_miss_us']) / 1e6 + deser
    rng = (tr['range_runs'] * c['range_fixed_us'] + tr['keys_hit'] * c['range_row_us']) / 1e6 + deser
    return dict(pred_fetch_point_s=round(point, 6), pred_fetch_range_s=round(rng, 6), pred_deserialize_s=round(deser, 6),
                pred_basis='counts x m7 costs measured in THIS process (warm page cache); no measured time of the evaluation itself')


def run_m3(l0, ast, plans, subjects, out: Out, args) -> None:
    for T_r in TARGETS[args.world]:
        for label, u in subjects:
            GUARD.check('m3')
            tr = Track()
            ev = evaluate(l0, ast, plans, [T_r], 'user', u, track=tr)
            sm = tr.summary()
            pred = predict_fetch(sm)
            RESULTS['m3'].setdefault((f'{T_r[0]}#{T_r[1]}', label), []).append(pred)
            out.row('m3', target=f'{T_r[0]}#{T_r[1]}', subject_class=label, subject=u, result_size=len(ev.F[T_r]),
                    row_reads_with_multiplicity=ev.row_reads, fixpoint_rounds=ev.rounds, **sm, **pred)


def run_m4(l0, ast, plans, subjects, out: Out, args) -> None:
    rnd = random.Random(20261222)
    T, r = TARGETS[args.world][0]
    n_obj = len(l0.ords.names.get(T, []))
    for label, u in subjects:
        GUARD.check('m4')
        ev = evaluate(l0, ast, plans, [(T, r)], 'user', u)
        F = ev.F[(T, r)]
        fl = F.to_array()
        picks = [('in', int(fl[rnd.randrange(len(fl))])) for _ in range(args.m4_objects)] if len(fl) else []
        picks += [('any', rnd.randrange(n_obj)) for _ in range(args.m4_objects)]
        keys_n, nodes_n = [], []
        for kind, o in picks:
            tk: dict = {}
            pc = PointCheck(l0, ast, 'user', u, track=tk)
            res = pc.check(T, r, o)
            assert res == (o in F), f'pointwise check disagrees with the lookup for {u} {T}#{r} ord {o}'
            keys_n.append(len(tk))
            nodes_n.append(len(pc.nodes))
        if keys_n:
            row = dict(target=f'{T}#{r}', subject_class=label, subject=u, result_size=len(F), checks=len(keys_n),
                       keys_median=statistics.median(keys_n), keys_max=max(keys_n), keys_mean=round(statistics.mean(keys_n), 2),
                       nodes_median=statistics.median(nodes_n), nodes_max=max(nodes_n))
            if COSTS:        # one point get per distinct object-side key (a warm-cache prediction; not a measured check)
                row['pred_check_ms_median'] = round(statistics.median(keys_n) * (COSTS['point_hit_us'] + COSTS['deser_a_us']) / 1e3, 4)
            RESULTS['m4'].setdefault(f'{T}#{r}', []).append(row)
            out.row('m4', **row)


def run_m2(l0, out: Out, args) -> None:
    def tally(bms):
        rows = nbytes = nbytes_ro = seg_rows = big = 0
        for bm in bms:
            b = len(bm.serialize())
            rows += 1
            nbytes += b
            if b > SEG_THRESHOLD:
                big += 1
                seg_rows += bm.get_statistics()['n_containers']
            else:
                seg_rows += 1
            c = bm.copy()
            c.run_optimize()
            nbytes_ro += len(c.serialize())
        return dict(rows_whole=rows, bytes_whole=nbytes, bytes_run_optimized=nbytes_ro, rows_segmented=seg_rows,
                    rows_over_threshold=big)

    def subj_bms():
        for fam in l0.subj.values():
            for rm in fam.values():
                yield from rm.rows.values()
        for fam in l0.star.values():
            yield from fam.values()

    def obj_bms():
        for per_obj in l0.obj.values():
            for shapes in per_obj.values():
                for row in shapes.values():
                    yield row.bm
    out.row('m2_subj_table', stored_tuples=l0.tuples, **tally(subj_bms()), seg_threshold=SEG_THRESHOLD,
            note='bytes_segmented not modelled: segmented bytes ~ whole bytes plus per-row headers')
    if l0.obj is not None:
        out.row('m2_obj_table', stored_tuples=l0.tuples, **tally(obj_bms()), seg_threshold=SEG_THRESHOLD)


def pin_cost(before: BitMap, after: BitMap) -> dict:
    """What rewriting one subject's pin row costs: the containers (2**16 ordinals each) whose bits changed, and the
    serialized bytes of those containers in the new row. ``containers_roaring`` is roaring's own count of the
    non-empty containers of the XOR: an instrument independent of the shift used here (``--break m5-container-shift``
    makes the shift wrong, and the c4 control must then go red)."""
    diff = before ^ after
    if not diff:
        return dict(bits=0, containers=0, containers_roaring=0, bytes=0)
    shift = BLOCK_SHIFT + (1 if broken('m5-container-shift') else 0)
    blocks = {x >> shift for x in diff}
    nbytes = 0
    for b in blocks:
        rng = BitMap()
        rng.add_range(b << shift, (b + 1) << shift)
        nbytes += len((after & rng).serialize())
    return dict(bits=len(diff), containers=len(blocks), containers_roaring=diff.get_statistics()['n_containers'],
                bytes=nbytes)


class Expander:
    """OBJECT-bound expansion (design 6.3 'which side computes'): the users that hold ``(T, o, r)``, over the
    universe of every MENTIONED user ordinal plus ONE 'ghost' element standing for any unmentioned user (the design's
    GENERIC row). A set is (BitMap over mentioned users, ghost flag); a ``user:*`` grant is the whole universe. Used to
    find S_aff. It reads the object-side rows, so it needs L0 built with ``with_obj``."""

    def __init__(self, l0: L0, ast: dict, st: str = 'user'):
        assert l0.obj is not None, 'Expander needs the object-side rows (with_obj)'
        self.l0, self.ast, self.st = l0, ast, st
        n = len(l0.ords.of.get(st, {}))
        self.U = BitMap(range(n))
        self.memo: dict = {}
        self.busy: set = set()

    def members(self, T: str, o: int, r: str):
        key = (T, o, r)
        if key in self.memo:
            return self.memo[key]
        if key in self.busy:
            raise NotImplementedError(f'cycle in the expansion at {key}: not supported by the probe')
        expr = self.ast.get((T, r))
        if expr is None:
            return (EMPTY, False)
        self.busy.add(key)
        res = self._ev(expr, T, o, r)
        self.busy.discard(key)
        self.memo[key] = res
        return res

    def _ev(self, expr, T, o, r):
        if isinstance(expr, Union):
            bm, g = EMPTY, False
            for c in expr.children:
                m, mg = self._ev(c, T, o, r)
                bm, g = bm | m, g or mg
            return bm, g
        if isinstance(expr, Intersection):
            bm, g = None, True
            for c in expr.children:
                m, mg = self._ev(c, T, o, r)
                bm = m if bm is None else bm & m
                g = g and mg
            return bm, g
        if isinstance(expr, Exclusion):
            b, bg = self._ev(expr.base, T, o, r)
            s_, sg = self._ev(expr.subtract, T, o, r)
            return b - s_, bg and not sg
        if isinstance(expr, Computed):
            return self.members(T, o, expr.relation)
        if isinstance(expr, TTU):
            bm, g = EMPTY, False
            for (pt, pp), row in self.l0.obj.get((T, expr.tupleset_rel), {}).get(o, {}).items():
                if pp != '...':
                    raise NotImplementedError('userset parent in a tupleset')
                for p in row.bm:
                    m, mg = self.members(pt, p, expr.target_rel)
                    bm, g = bm | m, g or mg
            return bm, g
        if isinstance(expr, Direct):
            restr = _restr(expr)
            bm, g = EMPTY, False
            for (st, sp), row in self.l0.obj.get((T, r), {}).get(o, {}).items():
                if sp == '...':
                    if st == self.st:
                        if (st, '...', False) in restr:
                            bm = bm | row.bm
                        if (st, '...', True) in restr and row.star:
                            bm, g = self.U, True
                elif (st, sp, False) in restr:
                    for u in row.bm:
                        m, mg = self.members(st, u, sp)
                        bm, g = bm | m, g or mg
            return bm, g
        raise TypeError(expr)


def tuplesets_of(ast: dict, plan: Plan) -> dict:
    """(T, tupleset relation) -> {(parent type, target relation)} for every ``target from tupleset`` in the closure."""
    out: dict = {}
    for k in plan.deps:
        stack = [ast[k]]
        while stack:
            e = stack.pop()
            if isinstance(e, TTU):
                for pt in plan.parent_types(k[0], e.tupleset_rel):
                    if (pt, e.target_rel) in plan.deps:
                        out.setdefault((k[0], e.tupleset_rel), set()).add((pt, e.target_rel))
            elif isinstance(e, (Union, Intersection)):
                stack.extend(e.children)
            elif isinstance(e, Exclusion):
                stack.extend((e.base, e.subtract))
    return out


def s_aff_of(ex: Expander, plan: Plan, tsets: dict, ops: list):
    """The design's affected set S_aff (6.3 table) for a write, in ONE state of L0: (BitMap of mentioned users, ghost
    flag = the GENERIC row, count of other-shape subjects a star write touches). Sabotage knobs drop one table row."""
    l0 = ex.l0
    users, ghost, other = BitMap(), False, 0
    for op, raw in ops:
        sp, st, sn, rel, ot, on = raw
        if (ot, rel) not in plan.deps and (ot, rel) not in tsets:   # not a relation the pinned key reads: no pinned cell can change
            continue
        if sn == '*':                                  # a star sentinel: every mentioned subject of the shape + GENERIC
            if broken('m5-saff-drop-star'):
                continue
            ghost = True
            if st == ex.st:
                users |= ex.U
            else:
                other += len(l0.ords.of.get(st, {}))
            continue
        sord = l0.ords.find(st, sn)
        if sp != '...':                                # a userset subject: the members of (st, sn, sp)
            if broken('m5-saff-drop-userset') or sord is None:
                continue
            m, g = ex.members(st, sord, sp)
            users |= m
            ghost = ghost or g
            continue
        if (ot, rel) in tsets:                         # a tupleset edge: the members of (parent, target) per target
            if broken('m5-saff-drop-tupleset') or sord is None:
                continue
            for (pt, target) in sorted(tsets[(ot, rel)]):
                if pt == st:
                    m, g = ex.members(pt, sord, target)
                    users |= m
                    ghost = ghost or g
            continue
        if st == ex.st and sord is not None:           # a concrete entity on a leaf that is not a tupleset
            users.add(sord)
    return users, ghost, other


def routine_writes(w, l0: L0, args) -> list:
    """The routine single writes of tk314 table 3.3, as ``atlassian_scale_bench.py::phase_writes`` writes them, each
    on the target that reaches the most. Returns [(name, [(op, raw)], target note)]."""
    ix = w.index
    users = list(ix.users)
    out: list = []
    if w.world == 'jira':
        counts: dict = {}
        for p in ix.t_project:
            counts[p] = counts.get(p, 0) + 1
        P = f'P{max(counts, key=counts.get)}'
        out.append(('add_issue(3 tuples)', [
            ('add', ('...', 'project', P, 'project', 'ticket', 'TW0')),
            ('add', ('...', 'user', users[0], 'reporter', 'ticket', 'TW0')),
            ('add', ('...', 'user', users[1], 'assignee', 'ticket', 'TW0'))], f'new ticket TW0 under {P}, the project with most issues ({counts[max(counts, key=counts.get)]})'))
        t = next(t for t in range(ix.n_issues) if t not in ix.t_level)
        out.append(('set_security_level(3 tuples)', [
            ('add', ('...', 'security_level', 'L0', 'security_level', 'ticket', f'T{t}')),
            ('add', ('...', 'user', '*', 'has_level', 'ticket', f'T{t}')),
            ('add', ('...', 'anonymous', '*', 'has_level', 'ticket', f'T{t}'))], f'ticket T{t} (first without a level)'))
        rows = l0.subj.get(('project', 'role_developers'), {}).get(('user', '...'))
        poord = l0.ords.find('project', P)
        u = next(u for u in users if rows is None or poord not in rows.rows.get(l0.ords.find('user', u), EMPTY))
        out.append(('add_project_role_member(1 tuple)', [('add', ('...', 'user', u, 'role_developers', 'project', P))],
                    f'user {u} as developer of {P}'))
        return out
    children = set(x for x in ix.p_parent if x >= 0)
    leaves = [p for p in range(ix.n_pages) if p not in ix.p_list and p not in children]
    random.Random(args.seed + 7).shuffle(leaves)
    sp_count: dict = {}
    for s_ in ix.p_space:
        sp_count[s_] = sp_count.get(s_, 0) + 1
    big_space = max(sp_count, key=sp_count.get)
    leaves = [p for p in leaves if ix.p_space[p] == big_space] or leaves     # a leaf in the biggest space: the one a write can matter on

    def restrict(p):
        P = f'PG{p}'
        return [('remove', ('...', 'user', '*', 'view_open', 'page', P)),
                ('remove', ('...', 'anonymous', '*', 'view_open', 'page', P)),
                ('add', ('...', 'user', users[0], 'restricted_viewer', 'page', P)),
                ('add', ('...', 'user', users[1 % len(users)], 'restricted_viewer', 'page', P))]
    out.append(('restrict_leaf_page(2 del + 2 add)', restrict(leaves[0]), f'leaf page PG{leaves[0]}'))
    size = [1] * ix.n_pages
    for p in range(ix.n_pages - 1, -1, -1):
        par = ix.p_parent[p]
        if par >= 0:
            size[par] += size[p]
    root = max((p for p in range(ix.n_pages) if p not in ix.p_list), key=lambda p: size[p])
    out.append(('restrict_largest_subtree_root(2 del + 2 add)', restrict(root), f'page PG{root}, subtree of {size[root]} pages'))
    counts = {}
    for s_ in ix.p_space:
        counts[s_] = counts.get(s_, 0) + 1
    sp = max(counts, key=counts.get)
    g = ix.space_groups[sp][0]
    out.append(('remove_space_role_group(1 tuple)', [('remove', ('member', 'group', g, 'perm_view', 'space', f'SP{sp}'))],
                f'group {g} off SP{sp} ({counts[sp]} pages)'))
    top, leaf = ix.groups[0], ix.leaf_groups[-1]
    outsider = [u for u in ix.users if u not in ix.group_users[top]]
    out.append(('add_user_to_top_group(1 tuple)', [('add', ('...', 'user', outsider[0], 'member', 'group', top))], f'{outsider[0]} into {top}'))
    out.append(('add_user_to_leaf_group(1 tuple)', [('add', ('...', 'user', outsider[0], 'member', 'group', leaf))],
                f'{outsider[0]} into {leaf} (depth {w.group_depth})'))
    return out


def m5_measure(w, l0: L0, ast, plans, args, subject_cap: int, reeval_k: int, only=None) -> list:
    """M5: for each routine write, with the top relation pinned. Truth = subject-bound evaluation of the pin before and
    after for every user of the sample (+ the ghost); S_aff = the design's affected set (``s_aff_of``, before AND
    after the write); the pin cost = ``pin_cost`` per changed subject; the re-evaluation time = the time to evaluate
    the pin from L0 (``timed_once``, the M1 function) for the members of S_aff in the AFTER state, ALL of them or a
    random sample of ``reeval_k`` with the mean extrapolated and labelled. The control inside: every changed subject is
    in S_aff (the design's converse lemma)."""
    T_r = TARGETS[w.world][0]
    plan = get_plan(ast, plans, [T_r])
    tsets = tuplesets_of(ast, plan)
    ix = w.index
    users = list(ix.users)
    sample = users if subject_cap <= 0 else users[:subject_cap]
    subjects = sample + ['ghost0']
    assert l0.ords.find('user', 'ghost0') is None
    uord = l0.ords.of['user']
    unames = l0.ords.names['user']
    before = {}
    for u in subjects:
        GUARD.check('m5-before')
        before[u] = evaluate(l0, ast, plans, [T_r], 'user', u).F[T_r].copy()
    rnd = random.Random(args.seed + 5)
    res: list = []
    for name, ops, note in routine_writes(w, l0, args):
        if only and not any(name.startswith(x) for x in only):
            continue
        GUARD.check('m5-write')
        ords_len = {t: len(n) for t, n in l0.ords.names.items()}
        tuples0 = l0.tuples
        t0 = time.perf_counter()
        ex_b = Expander(l0, ast)
        sa_b = s_aff_of(ex_b, plan, tsets, ops)
        find_b = time.perf_counter() - t0
        applied = []
        t0 = time.perf_counter()
        try:
            for op, raw in ops:
                if not l0_apply(l0, op, raw):
                    raise RuntimeError(f'm5: {name}: {op} {raw} changed nothing (a no-op is not a measurement)')
                applied.append((op, raw))
            apply_s = time.perf_counter() - t0
            t0 = time.perf_counter()
            ex_a = Expander(l0, ast)
            sa_a = s_aff_of(ex_a, plan, tsets, ops)
            find_s = find_b + (time.perf_counter() - t0)
            aff = sa_b[0] | sa_a[0]
            ghost_aff = sa_b[1] or sa_a[1]
            other = max(sa_b[2], sa_a[2])
            aff_names = [unames[o] for o in aff]
            n_aff_total = len(aff) + (1 if ghost_aff else 0)
            # which S_aff members are timed: all, or a stated random sample
            tset = list(aff_names)
            if reeval_k > 0 and len(tset) > reeval_k:
                tset = sorted(rnd.sample(tset, reeval_k))
            if ghost_aff:
                tset.append('ghost0')
            after, times = {}, {}
            for u in subjects:
                GUARD.check('m5-after')
                t, ev = timed_once(l0, ast, plans, [T_r], 'user', u)
                after[u], times[u] = ev.F[T_r].copy(), t
            for u in tset:
                if u not in times:
                    GUARD.check('m5-after-extra')
                    t, ev = timed_once(l0, ast, plans, [T_r], 'user', u)
                    times[u] = t
        finally:
            for op, raw in reversed(applied):
                assert l0_apply(l0, 'remove' if op == 'add' else 'add', raw), 'm5: undo changed nothing'
            for t_, n_ in ords_len.items():
                while len(l0.ords.names[t_]) > n_:
                    l0.ords.release(t_, l0.ords.names[t_][-1])
            for t_ in list(l0.ords.names):
                if t_ not in ords_len:
                    while l0.ords.names[t_]:
                        l0.ords.release(t_, l0.ords.names[t_][-1])
        assert l0.tuples == tuples0, 'm5: L0 tuple count not restored'
        for u in subjects[:5]:
            assert evaluate(l0, ast, plans, [T_r], 'user', u).F[T_r] == before[u], 'm5: L0 not restored exactly'
        changed = [u for u in subjects if before[u] != after[u]]
        viol = [u for u in changed if (uord.get(u) is None and not ghost_aff) or (uord.get(u) is not None and uord[u] not in aff)]
        t0 = time.perf_counter()
        costs = [pin_cost(before[u], after[u]) for u in changed]
        pin_s = time.perf_counter() - t0
        tt = [times[u] for u in tset]
        full = len(tset) == n_aff_total
        reeval_s = sum(tt) if full else statistics.mean(tt) * n_aff_total if tt else 0.0
        total_s = apply_s + find_s + reeval_s + pin_s
        row = dict(write=name, target=note, ops=[f'{op} {r[1]}:{r[2]}' + ('#' + r[0] if r[0] != '...' else '') + f' {r[3]} {r[4]}:{r[5]}' for op, r in ops],
                   pinned_key=f'{T_r[0]}#{T_r[1]}',
                   s_aff_users=len(aff), s_aff_generic_row=ghost_aff, s_aff_total=n_aff_total, s_aff_other_shape_mentioned=other,
                   subjects_evaluated=len(subjects), subjects_in_sample_of=len(users) + 1,
                   s_aff_changed_observed=len(changed), s_aff_over_changed=(round(n_aff_total / len(changed), 2) if changed and len(subjects) == len(users) + 1 else None),
                   containment_ok=not viol, containment_violations=viol[:5], containment_violation_count=len(viol),
                   bits_changed=sum(c['bits'] for c in costs), containers_rewritten=sum(c['containers'] for c in costs),
                   containers_roaring_check=sum(c['containers_roaring'] for c in costs),
                   bytes_written_whole_containers=sum(c['bytes'] for c in costs),
                   max_containers_one_subject=max([c['containers'] for c in costs] or [0]),
                   apply_s=round(apply_s, 6), find_s_aff_s=round(find_s, 6), reeval_s=round(reeval_s, 6),
                   reeval_basis=('ALL of S_aff timed' if full else f'SAMPLE: {len(tt)} of {n_aff_total} timed, mean x {n_aff_total} (EXTRAPOLATED)'),
                   reeval_timed_n=len(tt), reeval_mean_s=round(statistics.mean(tt), 6) if tt else None,
                   pin_compare_write_s=round(pin_s, 6), write_total_s=round(total_s, 4),
                   under_5s_provisional_rule=total_s < MAX_WRITE_S,
                   note='counts are for the evaluated subjects; S_aff is for ALL mentioned users; the re-evaluation is the SUBJECT-bound '
                        'lookup of the pin per affected subject (an object-bound pass for a structural write could be cheaper: not measured)')
        res.append(row)
    return res


def run_m5(w, l0, ast, plans, out: Out, args) -> None:
    for row in m5_measure(w, l0, ast, plans, args, args.m5_users, args.m5_reeval_sample,
                          only=[x for x in args.m5_writes.split(',') if x] if args.m5_writes else None):
        RESULTS['m5'][row['write']] = row
        out.row('m5', **row)


def run_c6(w, l0, ast, plans, out: Out, args) -> bool:
    """c6: the converse lemma of design 6.3, on the real world, for every routine write: every subject whose pin changed
    is inside S_aff. Not vacuous: the writes must change some pins. The sabotages m5-saff-drop-star / -userset /
    -tupleset each drop one row of the design's table and the control must go red (where the write has that row)."""
    rows = m5_measure(w, l0, ast, plans, args, 0, 3)
    ok = all(r['containment_ok'] for r in rows)
    nonvac = sum(1 for r in rows if r['s_aff_changed_observed'] > 0)
    for r in rows:
        out.row('c6_write', write=r['write'], containment_ok=r['containment_ok'], s_aff_total=r['s_aff_total'],
                changed=r['s_aff_changed_observed'], violations=r['containment_violation_count'], first=r['containment_violations'])
    ok = ok and nonvac > 0
    out.row('c6_summary', pass_=ok, writes=len(rows), writes_with_changed_pins=nonvac, containment_all=all(r['containment_ok'] for r in rows),
            broken=sorted(BREAK))
    return ok


def run_c4(out: Out) -> bool:
    """c4: container splitting is only reached above 65,536 ordinals, so build a synthetic world that reaches it
    without a large one: a schema with `doc.viewer: [user, user:*]`, 140,001 doc ordinals (names only, no tuples),
    user u0 on docs 5 and 70000, and three star grants written through ``l0_apply`` on docs 65535, 65536 and 140000.
    The pin of u0 changes at 3 ordinals in 3 containers (blocks 0, 1, 2); ``pin_cost`` must say 3 containers, roaring
    must agree, and the bytes must equal an independent per-block serialization."""
    from zanzibar.schema.parser import _parse_schema_ast_checked
    ast, _ = _parse_schema_ast_checked('model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define viewer: [user, user:*]\n'
                                       '    define can_view: viewer\n')
    l0 = L0()
    for i in range(140_001):
        l0.ords.get('doc', f'd{i}')
    u0 = l0.ords.get('user', 'u0')
    for o in (5, 70000):
        l0_apply(l0, 'add', ('...', 'user', 'u0', 'viewer', 'doc', f'd{o}'))
    plans: dict = {}
    T_r = ('doc', 'can_view')
    b = evaluate(l0, ast, plans, [T_r], 'user', 'u0').F[T_r].copy()
    for o in (65535, 65536, 140000):
        assert l0_apply(l0, 'add', ('...', 'user', '*', 'viewer', 'doc', f'd{o}'))
    a = evaluate(l0, ast, plans, [T_r], 'user', 'u0').F[T_r].copy()
    c = pin_cost(b, a)
    exp_bytes = sum(len(BitMap([x for x in a if x >> 16 == blk]).serialize()) for blk in {x >> 16 for x in (a ^ b)})
    ok = (c['containers'] == 3 and c['containers_roaring'] == 3 and c['bits'] == 3 and c['bytes'] == exp_bytes and
          sorted(a ^ b) == [65535, 65536, 140000] and u0 == 0)
    out.row('c4_container_split', pass_=ok, containers=c['containers'], expected_containers=3, containers_roaring=c['containers_roaring'],
            bits=c['bits'], bytes=c['bytes'], expected_bytes=exp_bytes, doc_ordinals=140_001, broken=sorted(BREAK))
    return ok


def run_c5(l0, ast, plans, subjects, out: Out, args) -> bool:
    """c5: the M3 counters (keys with no row, queries per round, range runs) on a synthetic world whose answers are
    derived by hand, plus a dict-level recount of the rows found on the real world. Synthetic: u0 is in g0 and g3;
    g0 is a member of g1; g2 is in g3; doc d1 is viewed by g1, d0 by g3 (and u1 views d0). Rounds: [1, 2, 2, 2] queries
    (one point lookup per round of the group recursion, plus one image fetch from the second round, then the doc pass);
    keys found 4 = u0 row, g0 row, doc g1 row, doc g3 row; keys with no row 4 = g3 and g1 in the group family, u0 and
    g0 in the doc family; range runs 6 (families {0}, {0,1,3}, {0}, {0,1,3})."""
    from zanzibar.schema.parser import _parse_schema_ast_checked
    sast, _ = _parse_schema_ast_checked(
        'model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user, group#member]\n'
        'type doc\n  relations\n    define viewer: [user, group#member]\n    define can_view: viewer\n')
    sl = L0()
    for n in ('u0', 'u1'):
        sl.ords.get('user', n)
    for n in ('g0', 'g1', 'g2', 'g3'):
        sl.ords.get('group', n)
    for n in ('d0', 'd1'):
        sl.ords.get('doc', n)
    for sp_, st_, sn_, rel, ot, on in [('...', 'user', 'u0', 'member', 'group', 'g0'), ('...', 'user', 'u0', 'member', 'group', 'g3'),
                                       ('...', 'user', 'u1', 'member', 'group', 'g1'), ('member', 'group', 'g0', 'member', 'group', 'g1'),
                                       ('member', 'group', 'g2', 'member', 'group', 'g3'), ('...', 'user', 'u1', 'viewer', 'doc', 'd0'),
                                       ('member', 'group', 'g1', 'viewer', 'doc', 'd1'), ('member', 'group', 'g3', 'viewer', 'doc', 'd0')]:
        assert l0_apply(sl, 'add', (sp_, st_, sn_, rel, ot, on))
    tr = Track()
    ev = evaluate(sl, sast, {}, [('doc', 'can_view')], 'user', 'u0', track=tr)
    sm = tr.summary()
    exp = dict(keys_hit=4, keys_looked_up_no_row=4, keys_looked_up_family_absent=0, queries_total=7, queries_per_round=[1, 2, 2, 2],
               range_runs=6, families_touched=4)
    got = {k: sm[k] for k in exp}
    syn_ok = got == exp and sorted(ev.F[('doc', 'can_view')]) == [0, 1]
    out.row('c5_synthetic', pass_=syn_ok, got=got, expected=exp, broken=sorted(BREAK))

    # real world: the rows found must equal the keys read from the row dicts (an independent recount)
    class Spy(dict):
        log: set

        def get(self, k, d=None):
            v = dict.get(self, k, d)
            if v is not None:
                self.log.add((self.fam, k))
            return v

        def __getitem__(self, k):
            self.log.add((self.fam, k))
            return dict.__getitem__(self, k)
    log: set = set()
    saved = []
    for key, fams in l0.subj.items():
        for shape, rm in fams.items():
            sp_ = Spy(rm.rows)
            sp_.log, sp_.fam = log, key + shape
            saved.append((rm, rm.rows))
            rm.rows = sp_
    T_r = TARGETS[args.world][0]
    bad = 0
    hits = misses = 0
    try:
        for label, u in subjects[:8]:
            log.clear()
            tr = Track()
            evaluate(l0, ast, plans, [T_r], 'user', u, track=tr)
            seen = {k[:4] + (k[4],) for k in tr.keys if k[4] != STAR}
            spied = {f + (o,) for f, o in log}
            if seen != spied:
                bad += 1
            sm2 = tr.summary()
            hits += sm2['keys_hit']
            misses += sm2['keys_looked_up_no_row']
    finally:
        for rm, rows in saved:
            rm.rows = rows
    real_ok = bad == 0 and hits > 0 and misses > 0
    out.row('c5_real_world', pass_=real_ok, subjects_recounted=min(8, len(subjects)), subjects_disagreeing=bad, keys_hit=hits,
            keys_no_row=misses, note='non-vacuous: both counts must be > 0; broken=' + ','.join(sorted(BREAK)))
    return syn_ok and real_ok


# ---------------------------------------------------------------------------
# m7: the per-key and per-range cost on SQLite, blob deserialization included (the numbers M3's counts multiply)
# ---------------------------------------------------------------------------

def _ols(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return my - b * mx, b


def build_cost_db(l0: L0, path: Path, max_rows: int):
    """An on-disk SQLite table of L0 subject rows: (fam, sord) -> serialized BitMap, WITHOUT ROWID so the primary
    key is the table, as a store of (family, ordinal) rows would be. Returns (con, [(fam, sord, nbytes, bm)])."""
    if path.exists():
        path.unlink()
    con = sqlite3.connect(str(path))
    con.execute('PRAGMA synchronous=OFF')
    con.execute('PRAGMA journal_mode=MEMORY')
    con.execute('CREATE TABLE l0row (fam INTEGER NOT NULL, sord INTEGER NOT NULL, v BLOB NOT NULL, PRIMARY KEY (fam, sord)) WITHOUT ROWID')
    items, batch, fam = [], [], 0
    for key in sorted(l0.subj):
        for shape in sorted(l0.subj[key]):
            fam += 1
            for sord, bm in sorted(l0.subj[key][shape].rows.items()):
                blob = bm.serialize()
                batch.append((fam, sord, blob))
                items.append((fam, sord, len(blob), bm))
                if len(items) >= max_rows:
                    break
            if len(items) >= max_rows:
                break
        if len(items) >= max_rows:
            break
    con.executemany('INSERT INTO l0row VALUES (?,?,?)', batch)
    con.commit()
    return con, items


def fetch_decode(con, fam: int, sord: int):
    row = con.execute('SELECT v FROM l0row WHERE fam=? AND sord=?', (fam, sord)).fetchone()
    if row is None:
        return None
    if broken('m7-deser-skipped'):               # c7 sabotage: the blob is fetched but never deserialized
        return EMPTY
    return BitMap.deserialize(row[0])


def m7_costs(con, items, args, inject: float = 0.0) -> dict:
    rnd = random.Random(args.seed + 7)
    n = min(args.m7_ops, len(items))
    pick = rnd.sample(items, n)
    sql = 'SELECT v FROM l0row WHERE fam=? AND sord=?'
    cur = con.cursor()

    def per_op(fn, seq):
        best = []
        for _ in range(args.m7_reps):
            t0 = time.perf_counter()
            for x in seq:
                fn(x)
            if inject:
                time.sleep(inject)
            best.append((time.perf_counter() - t0) / len(seq))
        return statistics.median(best) * 1e6
    blobs = [r[0] for r in (cur.execute(sql, (f, o)).fetchone() for f, o, _, _ in pick)]
    point_hit = per_op(lambda k: cur.execute(sql, (k[0], k[1])).fetchone(), pick)
    present = {(f, o) for f, o, _, _ in items}
    miss_keys = []
    for f, o, _, _ in pick:
        k = (f, o + 1)
        while k in present:
            k = (k[0], k[1] + 1)
        miss_keys.append(k)
    point_miss = per_op(lambda k: cur.execute(sql, k).fetchone(), miss_keys)
    deser = per_op(lambda b: BitMap.deserialize(b), blobs)
    sizes = [x[2] for x in pick]
    dx, dy = [], []
    for b in blobs[:min(len(blobs), 2000)]:
        t0 = time.perf_counter()
        for _ in range(5):
            BitMap.deserialize(b)
        dx.append(len(b))
        dy.append((time.perf_counter() - t0) / 5 * 1e6)
    da, db = _ols(dx, dy)
    # range scans: L consecutive stored rows of the biggest family
    byfam: dict = {}
    for f, o, nb, _ in items:
        byfam.setdefault(f, []).append(o)
    bigf = max(byfam, key=lambda f: len(byfam[f]))
    ords = sorted(byfam[bigf])
    rx, ry = [], []
    rsql = 'SELECT sord, v FROM l0row WHERE fam=? AND sord BETWEEN ? AND ?'
    for L in (1, 4, 16, 64, 256):
        if L > len(ords):
            continue
        starts = [rnd.randrange(0, len(ords) - L + 1) for _ in range(min(60, max(5, 3000 // L)))]
        for s0 in starts:
            t0 = time.perf_counter()
            got = cur.execute(rsql, (bigf, ords[s0], ords[s0 + L - 1])).fetchall()
            ry.append((time.perf_counter() - t0) * 1e6)
            rx.append(len(got))
    ra, rb = _ols(rx, ry) if len(set(rx)) > 1 else (statistics.mean(ry), 0.0)
    return dict(point_hit_us=point_hit, point_miss_us=point_miss, deser_a_us=da, deser_b_us_per_byte=db, deser_mean_us=deser,
                range_fixed_us=ra, range_row_us=rb, rows_in_db=len(items), ops=n, mean_blob_bytes=statistics.mean(sizes),
                max_blob_bytes=max(sizes), range_family_rows=len(ords), range_samples=len(rx))


def run_m7(l0, out: Out, args) -> None:
    """m7: measured on SQLite (a file under --dbdir, warm page cache, the whole table sampled up to --m7-rows rows):
    a point get that finds a row, a point get that finds none, the range-scan fixed cost and per-row cost (an OLS
    fit of scan time on rows returned), and BitMap.deserialize per blob (fit on size). M3's counts are multiplied by these."""
    GUARD.check('m7')
    path = Path(args.dbdir) / f'm7-cost-{os.getpid()}.sqlite'
    con, items = build_cost_db(l0, path, args.m7_rows)
    try:
        c = m7_costs(con, items, args)
    finally:
        con.close()
        try:
            path.unlink()
        except OSError:
            pass
    COSTS.update({k: v for k, v in c.items()})
    RESULTS['m7'].update(c)
    out.row('m7_sqlite_costs', **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in c.items()},
            units='microseconds per key / per range / per blob (deser_b is per byte)', cache='warm (the table was just written)',
            note='a store with PostgreSQL costs more per round trip: NOT measured here (scripts/pg_local.sh is the leg for it)')


def run_c7(l0, out: Out, args) -> bool:
    """c7: the m7 instrument. Rows fetched through the SAME ``fetch_decode`` m7 uses decode to exactly the L0 bitmaps,
    and an injected sleep is seen in ``m7_costs`` (a cost of 0 would multiply every count to nothing)."""
    path = Path(args.dbdir) / f'c7-cost-{os.getpid()}.sqlite'
    con, items = build_cost_db(l0, path, 3000)
    try:
        rnd = random.Random(7)
        sample = rnd.sample(items, min(300, len(items)))
        bad = sum(1 for f, o, _, bm in sample if fetch_decode(con, f, o) != bm)
        a = types_ns(m7_ops=min(200, len(items)), m7_reps=1, seed=1)
        base = min(m7_costs(con, items, a)['point_hit_us'] for _ in range(3))
        slept = min(m7_costs(con, items, a, inject=0.2)['point_hit_us'] for _ in range(2))
        timer_ok = (slept - base) * a.m7_ops / 1e6 >= 0.16            # 200 ms slept once per pass over a.m7_ops ops; min of several passes (robust to load)
        miss_ok = fetch_decode(con, 10 ** 6, 10 ** 6) is None
    finally:
        con.close()
        try:
            path.unlink()
        except OSError:
            pass
    ok = bad == 0 and timer_ok and miss_ok and len(sample) > 0
    out.row('c7_m7_instrument', pass_=ok, rows_checked=len(sample), rows_decoding_wrong=bad, injected_delay_seen=timer_ok,
            absent_key_returns_none=miss_ok, broken=sorted(BREAK))
    return ok


class types_ns:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _blocks(diff: BitMap) -> set:
    return {x >> BLOCK_SHIFT for x in diff}


def estimate_memory(world: str, f: float, tuples: int | None = None, obj: bool = True, l0_bytes_per_tuple: float = 400.0) -> dict:
    """Peak / steady memory (GB) from what tk314 measured (docs/tk314-scale-results-2026-12-06.md 3.1: peak 9,648 /
    4,743 MB steady at jira f=1.0 3.08M tuples, 1,042 / 549 at f=0.1; confluence 10,214 / 4,341 at f=1.0 3.67M, 1,054 / 468 at f=0.1)
    plus the probe's own L0 (``l0_bytes_per_tuple``, measured by the probe's l0_built row) and, with the object side, a
    second copy. The seed replay peak is the engine's; the probe cannot lower it."""
    n = tuples if tuples is not None else (3.08e6 if world == 'jira' else 3.67e6) * f
    peak_kb = 3.2 if world == 'jira' else 2.85
    steady_kb = 1.6 if world == 'jira' else 1.25
    l0 = n * l0_bytes_per_tuple / 2 ** 30
    seed_peak = n * peak_kb * 1024 / 2 ** 30
    steady = n * steady_kb * 1024 / 2 ** 30 + 0.07
    probe_steady = steady + l0 * (2 if obj else 1)
    return dict(tuples=int(n), seed_peak_gb=round(seed_peak, 2), engine_steady_gb=round(steady, 2), l0_gb=round(l0, 2),
                probe_steady_gb=round(probe_steady, 2), expected_peak_gb=round(max(seed_peak, probe_steady) + 0.1, 2),
                basis='REASONED from tk314 per-tuple peaks/steady states (+/- 30%) and the probe L0 bytes per tuple')


def emit_rules(out: Out, args) -> None:
    """Say what each decision rule now reads, with the values THIS run produced. A verdict is given only where the run
    has what the rule reads (f = 1.0 and the modes it needs); otherwise it says NOT EVALUABLE and names what is missing."""
    R = RESULTS
    full = args.scale >= 1.0

    def cls_max(d, label, key):
        vals = [x for (t, c), xs in d.items() if c == label for x in xs]
        return vals
    rules = []
    # R1 unpinned is enough
    r1 = dict(rule='R1 unpinned is enough for a world', reads='M1 + M3 (predicted fetch, m7 costs x m3 counts) < 0.25 s for the typical and heavy subjects at f=1.0')
    vals = {}
    for (tgt, lab), xs in R['m1'].items():
        if lab in ('typical', 'heavy'):
            m3 = R['m3'].get((tgt, lab), [])
            pr = [p.get('pred_fetch_range_s') for p in m3 if p]
            vals[f'{tgt}/{lab}'] = dict(m1_s=max(xs), m3_pred_range_s=max(pr) if pr else None)
    r1['values'] = vals
    r1['verdict'] = ('NOT EVALUABLE: needs f=1.0 and m1, m3, m7 in one run' if not (full and vals and COSTS and R['m3']) else
                     'MET' if all(v['m3_pred_range_s'] is not None and v['m1_s'] + v['m3_pred_range_s'] < 0.25 for v in vals.values()) else 'NOT MET')
    rules.append(r1)
    # R2 pin affordable (REPLACED)
    r2 = dict(rule='R2 a pin is affordable (affordability half REPLACED)',
              reads=f'time per routine write = apply + find S_aff + re-evaluate S_aff + compare/serialize < {MAX_WRITE_S} s for every routine write run '
                    '(the coordinator\'s PROVISIONAL choice, 2026-12-23), AND M6 under 4 GB at f=1.0. The old "under about 20,000 containers" '
                    'is RETIRED: it cannot fire (probe-verify finding 1); containers are still reported.')
    r2['values'] = {k: dict(write_total_s=v['write_total_s'], reeval_basis=v['reeval_basis'], containers=v['containers_rewritten'],
                            s_aff_total=v['s_aff_total']) for k, v in R['m5'].items()}
    m6 = R['m6']
    r2['m6_bytes_whole'] = m6.get('pin_bytes_whole')
    ok_w = bool(R['m5']) and all(v['write_total_s'] < MAX_WRITE_S for v in R['m5'].values())
    r2['verdict'] = ('NOT EVALUABLE: needs f=1.0, m5 and m6' if not (full and R['m5'] and m6) else
                     'AFFORDABLE' if ok_w and m6['pin_bytes_whole'] < 4e9 else 'NOT AFFORDABLE')
    rules.append(r2)
    # R3 the kill number
    r3 = dict(rule='R3 THE KILL NUMBER (confluence f=1.0, typical user, page#can_view)',
              reads=f'M1 + M3 (predicted) > 0.5 s AND the write restrict_largest_subtree_root, time per write incl. re-evaluation, > {MAX_WRITE_S} s (provisional)')
    tk = R['m1'].get(('page#can_view', 'typical'))
    p3 = [p.get('pred_fetch_range_s') for p in R['m3'].get(('page#can_view', 'typical'), []) if p]
    wr = R['m5'].get('restrict_largest_subtree_root(2 del + 2 add)')
    r3['values'] = dict(m1_typical_s=max(tk) if tk else None, m3_pred_range_s=max(p3) if p3 else None,
                        restrict_root_write_s=wr['write_total_s'] if wr else None, restrict_root_basis=wr['reeval_basis'] if wr else None)
    if not (full and args.world == 'confluence' and tk and p3 and wr):
        r3['verdict'] = 'NOT EVALUABLE: needs confluence, f=1.0 and m1, m3 (typical), m7, m5'
    else:
        slow = max(tk) + max(p3) > 0.5
        r3['verdict'] = 'KILL' if slow and wr['write_total_s'] > MAX_WRITE_S else ('not triggered: lookup under 0.5 s' if not slow else 'not triggered: the pin write is affordable')
    rules.append(r3)
    # R4 softer kill
    r4 = dict(rule='R4 softer kill (jira heavy user)', reads='M1 (in memory) for the heavy user at f=1.0 above 0.5 s')
    hv = [x for (t, c), xs in R['m1'].items() if c == 'heavy' and t.startswith('ticket') for x in xs]
    r4['values'] = dict(m1_heavy_s=max(hv) if hv else None)
    r4['verdict'] = 'NOT EVALUABLE: needs jira, f=1.0 and m1' if not (full and hv and args.world == 'jira') else ('KILL' if max(hv) > 0.5 else 'not triggered')
    rules.append(r4)
    # R5 M4
    r5 = dict(rule='R5 check cone (M4)', reads='predicted check time over the object-side keys one check touches (keys x m7 point cost) above 2 ms: pin the userset layer by default (an adjustment, not a kill)')
    ms = [x.get('pred_check_ms_median') for xs in R['m4'].values() for x in xs if x.get('pred_check_ms_median') is not None]
    r5['values'] = dict(pred_check_ms_median_max=max(ms) if ms else None)
    r5['verdict'] = 'NOT EVALUABLE: needs m4 and m7 in one run' if not ms else ('ADJUST' if max(ms) > 2.0 else 'not triggered')
    rules.append(r5)
    out.row('decision_rules', rules=rules,
            note='verdicts are only given at f=1.0 with the modes each rule reads; no timing from a busy laptop is a result')


def run_m6(l0, ast, plans, subjects_all, out: Out, args) -> None:
    T_r = TARGETS[args.world][0]
    tot_whole = tot_ro = tot_bits = n = 0
    for u in subjects_all:
        GUARD.check('m6')
        F = evaluate(l0, ast, plans, [T_r], 'user', u).F[T_r]
        tot_whole += len(F.serialize())
        c = F.copy()
        c.run_optimize()
        tot_ro += len(c.serialize())
        tot_bits += len(F)
        n += 1
    RESULTS['m6'].update(pin_bytes_whole=tot_whole, pin_bytes_run_optimized=tot_ro)
    out.row('m6', target=f'{T_r[0]}#{T_r[1]}', subjects=n, pin_bytes_whole=tot_whole, pin_bytes_run_optimized=tot_ro,
            pin_bits=tot_bits, rss_mb=round(rss_mb('current') or 0, 1))


# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--world', choices=['jira', 'confluence'], required=True)
    p.add_argument('--profile', choices=['open', 'scoped'], default='open')
    p.add_argument('--scale', type=float, required=True, help='scale factor f')
    p.add_argument('--group-depth', type=int, default=0, dest='group_depth', help='0 = flat groups, N = nested')
    p.add_argument('--seed', type=int, default=20261206)
    p.add_argument('--users', type=int, default=1000)
    p.add_argument('--n-checks', type=int, default=10, dest='n_checks', help='query-set size (the lookup subjects depend on it)')
    p.add_argument('--subject-class', default='all', dest='subject_class', help='all or one of ghost,groupless,typical,nested,heavy')
    p.add_argument('--per-class', type=int, default=0, dest='per_class', help='0 = every subject of a class')
    p.add_argument('--run', required=True, help='comma list of ' + ','.join(MODES))
    p.add_argument('--reps', type=int, default=3)
    p.add_argument('--c1-scope', choices=['targets', 'all'], default='all', dest='c1_scope',
                   help='all = every declared relation of the schema, targets = the top relations only')
    p.add_argument('--oracle-sample', type=int, default=400, dest='oracle_sample')
    p.add_argument('--point-sample', type=int, default=20, dest='point_sample', help='objects per subject for the c1 pointwise cross-check')
    p.add_argument('--m4-objects', type=int, default=30, dest='m4_objects')
    p.add_argument('--m5-users', type=int, default=0, dest='m5_users', help='users whose pin is evaluated before/after each write (0 = every user)')
    p.add_argument('--m5-reeval-sample', type=int, default=200, dest='m5_reeval_sample',
                   help='time the re-evaluation of this many random members of S_aff and extrapolate the mean (0 = time ALL of S_aff)')
    p.add_argument('--m5-writes', default='', dest='m5_writes', help='comma list of write-name prefixes (default: every routine write)')
    p.add_argument('--m6-users', type=int, default=0, dest='m6_users', help='0 = every user')
    p.add_argument('--m7-rows', type=int, default=200_000, dest='m7_rows', help='L0 rows loaded into the SQLite cost table')
    p.add_argument('--m7-ops', type=int, default=20_000, dest='m7_ops', help='point gets timed per pass')
    p.add_argument('--m7-reps', type=int, default=3, dest='m7_reps')
    p.add_argument('--min-free-gb', type=float, default=0.0, dest='min_free_gb',
                   help='stop cleanly (exit 3, a row says where) when free physical memory falls under this many GB; 0 = off')
    p.add_argument('--break', default='', dest='break_', help='comma list of instrument sabotages (a control must then go red): '
                   + ','.join(BREAKS))
    p.add_argument('--dbdir', default=str(ROOT / '.scratch' / 'tk332' / 'probe-db'))
    p.add_argument('--out', required=True, help='jsonl path (appended)')
    a = p.parse_args(argv)
    runs = set(a.run.split(','))
    bad = runs - set(MODES)
    if bad:
        p.error(f'unknown --run item(s): {sorted(bad)}')
    brk = {x for x in a.break_.split(',') if x}
    if brk - set(BREAKS):
        p.error(f'unknown --break item(s): {sorted(brk - set(BREAKS))}')
    BREAK.clear()
    BREAK.update(brk)
    GUARD.floor_gb = a.min_free_gb

    import zanzibar
    print('zanzibar from', zanzibar.__file__, flush=True)
    q = _Quiet()
    dbdir = Path(a.dbdir)
    dbdir.mkdir(parents=True, exist_ok=True)
    out = None
    sess = None
    try:
        GUARD.check('before_world')
        w = gen.make_world(a.world, a.scale, seed=a.seed, profile=a.profile, group_depth=a.group_depth, n_users=a.users)
        est0 = estimate_memory(a.world, a.scale, obj=bool(runs & OBJ_MODES))
        print('[memory_estimate_before_seed] ' + json.dumps(est0), flush=True)
        GUARD.check('before_seed')
        eng, sess, _rs, _proc, info = build_cell(w, 'set', dbdir, q, q, gen.schema_text(a.world))
        GUARD.check('after_seed')
        qs = (gen.jira_queries if a.world == 'jira' else gen.confluence_queries)(w, n_checks=a.n_checks)
        order = {'ghost': 0, 'groupless': 1, 'typical': 2, 'nested': 3, 'heavy': 4}
        ranked = sorted(qs['lookups'], key=lambda x: order[x[0]])
        subjects, seen = [], {}
        for label, u in ranked:
            seen[label] = seen.get(label, 0) + 1
            if a.subject_class != 'all' and label != a.subject_class:
                continue
            if a.per_class and seen[label] > a.per_class:
                continue
            subjects.append((label, u))
        ctx = dict(world=a.world, scale=a.scale, profile=a.profile, group_depth=a.group_depth, seed=a.seed,
                   world_tuples=info['tuples'], users=a.users, subject_class=a.subject_class)
        out = Out(Path(a.out), ctx)
        ctx.pop('subject_class')                      # rows carry their own per-subject class
        ast = eng.ast
        rss0 = rss_mb('current') or 0
        l0 = L0.from_engine(eng, with_obj=bool(runs & OBJ_MODES))
        check_supported(ast, l0)
        l0_bpt = (((rss_mb('current') or 0) - rss0) * 2 ** 20) / max(1, l0.tuples)
        out.row('l0_built', build_note='not a result', stored_tuples=l0.tuples,
                ordinals={t: len(n) for t, n in l0.ords.names.items()},
                subj_row_maps=sum(len(f) for f in l0.subj.values()), rss_mb=round(rss_mb('current') or 0, 1),
                peak_rss_mb=round(rss_mb('peak') or 0, 1), free_gb=free_gb(), with_obj_side=l0.obj is not None,
                l0_bytes_per_tuple_rss_delta=round(l0_bpt, 1), subjects=len(subjects), engine_tuples=info['tuples'],
                memory_estimate=estimate_memory(a.world, a.scale, info['tuples'], l0.obj is not None, max(l0_bpt, 1.0)),
                min_free_gb_floor=a.min_free_gb)
        plans: dict = {}
        verdicts = {}
        if 'c1' in runs:
            verdicts['c1'] = run_c1(eng, sess, l0, ast, plans, subjects, out, a)
        if 'c2' in runs:
            verdicts['c2'] = run_c2(eng, l0, ast, plans, subjects, out, a)
        if 'c3' in runs:
            verdicts['c3'] = run_c3(l0, ast, plans, subjects, out, a)
        if 'c4' in runs:
            verdicts['c4'] = run_c4(out)
        if 'c5' in runs:
            verdicts['c5'] = run_c5(l0, ast, plans, subjects, out, a)
        if 'c6' in runs:
            verdicts['c6'] = run_c6(w, l0, ast, plans, out, a)
        if 'c7' in runs:
            verdicts['c7'] = run_c7(l0, out, a)
        if 'm7' in runs:
            run_m7(l0, out, a)
        if 'm1' in runs:
            run_m1(l0, ast, plans, subjects, out, a)
        if 'm2' in runs:
            run_m2(l0, out, a)
        if 'm3' in runs:
            run_m3(l0, ast, plans, subjects, out, a)
        if 'm4' in runs:
            run_m4(l0, ast, plans, subjects, out, a)
        if 'm5' in runs:
            run_m5(w, l0, ast, plans, out, a)
        if 'm6' in runs:
            users = list(w.index.users)
            run_m6(l0, ast, plans, users if a.m6_users <= 0 else users[:a.m6_users], out, a)
        if runs & {'m1', 'm3', 'm4', 'm5', 'm6', 'm7'}:
            emit_rules(out, a)
        out.row('done', verdicts=verdicts, peak_rss_mb=round(rss_mb('peak') or 0, 1), min_free_gb_seen=GUARD.min_free_gb,
                guard_checks=GUARD.checks, broken=sorted(BREAK))
        return 0 if all(verdicts.values()) else 1
    except MemoryFloorStop as e:
        row = dict(phase=e.phase, free_gb=round(e.free_gb, 2), floor_gb=e.floor_gb, peak_rss_mb=round(rss_mb('peak') or 0, 1),
                   rss_mb=round(rss_mb('current') or 0, 1), clean=True, message=str(e))
        if out is not None:
            out.row('stopped_memory_floor', **row)
        else:
            Out(Path(a.out), dict(world=a.world, scale=a.scale)).row('stopped_memory_floor', **row)
        return 3
    finally:
        if sess is not None:
            sess.close()


MODES = ('c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'm1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7')
OBJ_MODES = {'c1', 'c2', 'c6', 'm2', 'm4', 'm5'}       # modes that need the object-major rows (they roughly double L0)
BREAKS = ('m1-timer-after', 'm3-miss-uncounted', 'm3-rounds-merged', 'm3-hit-uncounted', 'm5-container-shift',
          'm5-saff-drop-star', 'm5-saff-drop-userset', 'm5-saff-drop-tupleset', 'm7-deser-skipped', 'memfloor-ignored')


if __name__ == '__main__':
    raise SystemExit(main())
