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
      same process the row also carries the predicted fetch time = counts x m7 costs. RANGE RUNS ARE COUNTED PER ROUND (a
      round's keys are not known until the previous round answered), never merged across rounds. Two bounds go beside it:
      ``range_runs_first_asked`` (a row read once is kept for the rest of the lookup) and ``range_runs_per_query`` (nothing is
      reused or merged between queries, not even inside a round), and they give ``pred_fetch_low_s`` / ``pred_fetch_high_s``.
  m4  distinct object-side L0 keys / object nodes one pointwise ``check`` touches (the cone); x m7 point cost if m7 ran
  m5  pin cost of every routine write of tk314 table 3.3 that applies (jira: add issue, set security level, add project
      role member; confluence: restrict a leaf page, restrict the root of the largest subtree, remove a space role
      group, add a user to a top / leaf group), with the top relation pinned: the design's affected set S_aff (6.3,
      computed object-bound BEFORE and AFTER the write) beside the subjects whose pin actually changed, the containers
      and bytes rewritten, and the time to find S_aff, re-evaluate ALL of S_aff (or a stated random sample, mean
      extrapolated and labelled) and compare/serialize: ``write_in_memory_s``. ``write_total_low_s`` / ``_high_s`` ADD the
      PREDICTED storage work, each part its own field: the L0 reads of every re-evaluated subject, the object-side rows read to
      find S_aff, the stored pins compared with, the tuple's L0 rows (design 6.2: 2 bitmap, 2 entity, 1 store row) read and written, the changed pin rows, one
      commit. None without m7 in the process. ``design_side`` says which side the design evaluates the write on; for 'object'
      the probe's time is an UPPER BOUND and there is no low bound.
      ``--m5-users N`` is a SEEDED RANDOM sample: every row carries ``pin_population`` and the ``*_est_all_users`` figures
      (user part x U/N, the ghost exact); a verdict is refused from any sample (``--m5-reeval-sample``, ``--m6-users`` too).
  m6  total bytes of the pin ``F[s][top relation]`` over the subjects, run-optimised
  m7  the SQLite cost the m3 counts are multiplied by: point get that finds a row, point get that finds none, range scan
      fixed + per-row (OLS fit), BitMap.deserialize per blob (OLS on size), INSERT OR REPLACE per row (OLS on size) and the
      commit. The table is a seeded sample across ALL families, every star row included; the blob sizes of the sample are
      reported beside those of the FULL population (``population_*`` vs ``sample_*``).
Controls (a control that cannot fail proves nothing: each new one was seen red, output below):
  c1  answers equal ``SetEngine.lookup`` (every lookup subject) and the oracle (a sample); the pointwise ``check`` over
      the object-side rows equals membership in the subject-bound answer
  c2  deliberately broken evaluators are seen to DIFFER (a sabotage with nothing to break says why and is not counted)
  c3  timer control THROUGH the real M1 path (``timed_once``): a 10 ms sleep injected inside ``Evaluator.run`` reads >= 10 ms
  c4  container splitting, which needs > 65,536 ordinals: a synthetic world of 140,001 doc ordinals and three star writes
      (65535, 65536, 140000) must cost 3 containers, equal to roaring's own count and to an independent per-block size
  c5  the M3 counters: a hand-derived synthetic world (hits 4, no-row 4, queries per round [1, 2, 2, 2], range runs per
      round [1, 3, 2, 3] = 9, first-asked 7, per query 9), a second one for star rows and absent families (star row found 1,
      star lookup with no row 1, lookups into families with no row 2: one point, one image) and a dict-level recount of the rows found on the real world
  c6  the converse lemma of design 6.3 on every routine write: every subject whose pin changed is inside S_aff
  c7  the m7 instrument: rows fetched through the m7 function decode to the L0 bitmaps; an injected delay is seen in the point
      get and in the write; the cost table (sampled to at most half the rows) still holds every family and every star row; a
      fitted cost is never negative
  c8  the decision rules (``decide``) and the memory fit check on 274 hand-made cases: from a complete fast f=1.0 run, one thing
      changed at a time, so that each rule is seen to fire, to refuse and to say NOT DECIDED
  c9  the memory watcher on a fake free-memory reading: trips during the seed AND after it, writes one row, interrupts a main
      thread that never checks memory, reaches the hard exit when that thread does not unwind, stays quiet with enough memory;
      and in this very run the fit was checked and the real watcher is alive
  c10 M5's price and sample: with a row write (then a point get) at 1 s and all else free, a write's storage part must be a count
      derived without the Track; a half-size user sample, scaled, must land within 35% of the count over all users; and one small write priced wholly by hand, part by part

Decision rules (``decide``; the ``decision_rules`` row). Every rule says NOT EVALUABLE, and why, unless f is exactly 1.0, the
world has the standard 1,000 users, no control of the run failed, no --break is on, and every mode, subject class and routine
write it reads was run in this process, unsampled; and unless every option the rule reads is at its default (OPTION_RULES: world
shape, reps, m7 and m4 effort), the machine was quiet in every mode whose times it reads (``mode_load`` rows: 1-minute load at the
start, at the end and the highest polled, at most MAX_LOAD = 1.5, PROVISIONAL, on 2 CPUs or more; unknown load, as on Windows, also
refuses), and, for R2 and R3, c6 ran and no changed pin fell outside S_aff. Every time enters as (low, high); a rule fires only when both are on the same
side of its limit, else NOT DECIDED. The predictions are SQLite, warm cache, no fsync: a favourable verdict says so.
  R1 unpinned is enough: M1 + predicted M3 fetch < 0.25 s for EVERY typical and heavy subject.
  R2 a pin is affordable: EVERY routine write (in memory + predicted storage) under MAX_WRITE_S = 5 s, the COORDINATOR'S
     PROVISIONAL choice (2026-12-23), and M6 (run-optimized) under 4 GB. An object-bound write has only an upper bound, so it can
     give AFFORDABLE or NOT DECIDED, never NOT AFFORDABLE. The old "under about 20,000 containers" half is retired (it cannot
     fire: dense ordinals give about 10 containers per pin row); containers are still reported.
  R3 THE KILL NUMBER: confluence, typical users, page#can_view: M1 + predicted M3 > 0.5 s AND the pin unaffordable on
     restrict_largest_subtree_root (over 5 s, provisional, or M6 over 4 GB). That write is object-bound, so by time alone this
     probe can say "not triggered" or NOT DECIDED, never KILL.
  R4 softer kill: jira, heavy users, M1 of ticket#can_view > 0.5 s.
  R5 predicted check time above 2 ms means pin the userset layer (an adjustment, not a kill).

Memory. Before the world is built the probe compares ``expected_peak_gb`` + ``--min-free-gb`` (default 1) with free memory and stops
(exit 3, ``stopped_memory_floor`` row, phase before_seed_fit). A watcher thread (``MemWatch``) then polls free memory every 0.2 s
until the process ends, the seed included, and under the floor writes the row, interrupts the main thread (exit 3) and ends the
process itself if it has not unwound in 10 s. ``estimate_memory`` is per mode, set at or above every peak seen (``PEAKS_SEEN``):
  measured at f=0.1 (2026-12-23, Linux container): jira 1,044 MB, confluence 1,145 MB, both the engine's seed replay, for any run without
  c1 / c2; with them 2,139 and 1,528 MB (the working set of ``SetEngine.lookup``).
  f=1.0, estimated: without c1 / c2 jira 9.9 GB, confluence 11.1 GB; with them about 23 and 18 GB, so run c1 / c2 at f=0.1 or below.

Observed red (2026-12-23, f=0.001, literal, "..." marks a cut; the control run with the sabotage named in --break, rc=1 each):
  c3 --break m1-timer-after:      [c3_timer] {"pass_": false, "injected_reads_at_least_10ms": false, "delta_reads_about_10ms": false, ...}
  c4 --break m5-container-shift:  [c4_container_split] {"pass_": false, "containers": 2, "expected_containers": 3, "containers_roaring": 3, "bits": 3, "bytes": 50, "expected_bytes": 58, ...}
 Problem 1, runs merged across rounds:
  c5 --break m3-rounds-merged:        [c5_synthetic] {"pass_": false, "got": {... "queries_per_round": [7], "range_runs": 6, "range_runs_per_round": [6], "range_runs_first_asked": 6, ...}, "expected": {... "queries_per_round": [1, 2, 2, 2], "range_runs": 9, "range_runs_per_round": [1, 3, 2, 3], "range_runs_first_asked": 7, ...}
  c5 --break m3-miss-uncounted:       [c5_synthetic] {"pass_": false, "got": {"keys_hit": 4, "keys_looked_up_no_row": 0, ... "range_runs": 6, "range_runs_per_round": [1, 2, 1, 2], "range_runs_first_asked": 4, ... "families_touched": 3}, ...}
  c5 --break m3-hit-uncounted:        [c5_synthetic] {"pass_": false, "got": {"keys_hit": 1, ...}} and [c5_real_world] {"pass_": false, "subjects_recounted": 8, "subjects_disagreeing": 7, "keys_hit": 30, "keys_no_row": 77}
 Problem 2, a write priced in memory only:
  c10 --break m5-storage-unpriced (confluence): [c10_m5_price_and_sample] {"pass_": false, "write": "add_user_to_leaf_group", "storage_writes": 0.0, "expected_writes": 6, "storage_reads": 0.0, "expected_reads_at_least": 77, ...}
  c10 --break m5-l0-two-rows:         {"pass_": false, ... "storage_writes": 3.0, "expected_writes": 6, ... "by_hand_wrong": [{"cost": "point_hit_us", "side": "subject", "got_low_high": [4, 12], "expected": [7, 15], "s_aff": 2}, ...]}
  c10 --break m5-find-unpriced:       {"pass_": false, ... "by_hand_wrong": [{"cost": "point_hit_us", "side": "subject", "got_low_high": [5, 13], "expected": [7, 15], "s_aff": 2}, ...]}
  c10 --break m5-old-pin-unpriced:    {"pass_": false, ... "by_hand_wrong": [{"cost": "point_hit_us", "side": "subject", "got_low_high": [7, 13], "expected": [7, 15], "s_aff": 2}, ...]}
  c10 --break m5-storage-unpriced (jira):       {"pass_": false, "write": "add_project_role_member", "storage_writes": 0.0, "expected_writes": 6, "storage_reads": 0.0, "expected_reads_at_least": 54, ...}
  c7 --break m7-write-timer-after:    [c7_m7_instrument] {"pass_": false, ... "injected_write_delay_seen": false, "write_mean_us_plain": 0.1, "write_mean_us_slept": 0.3, ...}
  c7 --break m7-fit-negative:         [c7_m7_instrument] {"pass_": false, ... "fits_never_negative": false, ...}
 Problem 3, an upper bound read as the time (and verdicts without what they read):
  c8 --break rule-bound-as-exact:     [c8_rules_and_fit] {"pass_": false, "cases": 274, "failing_n": 5, "failing": [{"case": "R2 subject-bound straddles", "got": "NOT AFFORDABLE", "expected": "NOT DECIDED"}, {"case": "R2 object-bound over", "got": "NOT AFFORDABLE", "expected": "NOT DECIDED"}, {"case": "R3 slow, object-bound write with a stray low bound", "got": "KILL", "expected": "NOT DECIDED"}, ...}
  c8 --break rule-containment-ignored: {"pass_": false, "cases": 274, "failing_n": 4, "failing": [{"case": "R2 a changed pin outside S_aff", "got": "AFFORDABLE", "expected": "NOT EVALUABLE"}, {"case": "R2 c6 not run", "got": "AFFORDABLE", ...}, {"case": "R3 slow, write over exact, c6 not run", "got": "KILL", ...}, {"case": "R3 slow, a changed pin outside S_aff", "got": "KILL", ...}]}
  c8 --break rule-load-ignored:       {"pass_": false, "cases": 274, "failing_n": 27, "failing": [{"case": "R1 busy in m7", "got": "MET", "expected": "NOT EVALUABLE"}, {"case": "R1 unknown load in m7", "got": "MET", ...}, {"case": "R1 one CPU in m7", "got": "MET", ...}, ...}
  c8 --break rule-options-ignored:    {"pass_": false, "cases": 274, "failing_n": 36, "failing": [{"case": "R1 --profile changed", "got": "MET", "expected": "NOT EVALUABLE"}, {"case": "R1 --group_depth changed", "got": "MET", ...}, ...}
  c8 with LIMIT set to "5 s":         {"pass_": false, "cases": 274, "failing_n": 24, "failing": [{"case": "R2 cheap confluence: says provisional", "got": false, "expected": true}, ...}
  c10 --break m5-low-bound-for-object: {"pass_": false, ... "by_hand_wrong": [{"cost": "point_hit_us", "side": "object", "got_low_high": [7, 15], "expected": [null, 15], "s_aff": 2}, ...]}
  c8 --break rule-f-ignored:          {"pass_": false, "cases": 274, "failing_n": 24, "failing": [{"case": "R1 f=0.1 confluence", "got": "MET", "expected": "NOT EVALUABLE"}, {"case": "R2 f=0.1 confluence", "got": "AFFORDABLE", "expected": "NOT EVALUABLE"}, ...}
  c8 --break rule-missing-ignored:    {"pass_": false, "cases": 274, "failing_n": 5, "failing": [{"case": "R1 no heavy", "got": "MET", ...}, {"case": "R1 no m3", "got": "MET", ...}, {"case": "R1 no m7", "got": "MET", ...}, {"case": "R1 part of a class", "got": "MET", ...}, {"case": "R2 a routine write not run", "got": "AFFORDABLE", "expected": "NOT EVALUABLE"}], ...}
 Problem 4a, a pin cost from a sample, unscaled and unlabelled:
  c10 --break m5-scale-ignored (confluence): {"pass_": false, ... "sampled_write": "restrict_leaf_page(2 del + 2 add)", "changed_all_users": 84, "changed_in_half_sample": 50, "changed_estimated": 50, ...}
  c10 --break m5-scale-ignored (jira):       {"pass_": false, ... "sampled_write": "add_issue(3 tuples)", "changed_all_users": 1000, "changed_in_half_sample": 500, "changed_estimated": 500, ...}
  c8 --break rule-sampled-ignored:    {"pass_": false, "cases": 274, "failing_n": 4, "failing": [{"case": "R2 sampled pins", "got": "AFFORDABLE", "expected": "NOT EVALUABLE"}, {"case": "R2 sampled re-evaluation", "got": "AFFORDABLE", ...}, {"case": "R2 sampled m6", "got": "AFFORDABLE", ...}, {"case": "R3 slow, sampled", "got": "KILL", ...}], ...}
 Problem 4b, the m7 table filled from the first families only:
  c7 --break m7-sample-first:         [c7_m7_instrument] {"pass_": false, ... "sample_covers_all_families": false, "non_vacuous": true, "population_rows": 2928, "sample_rows": 1464, "population_families": 27, "sample_families": 3, "population_star_rows": 11, "sample_star_rows": 0, ...}
  c7 --break m7-deser-skipped:        {"pass_": false, "rows_checked": 300, "rows_decoding_wrong": 300, ...}
 Problem 5, the memory floor blind at the peak:
  c9 --break memwatch-ignored:        [c9_memory_watch] {"pass_": false, "wrong": ["during_seed", "after_seed", "never_unwinds"], ...}
  c9 --break memwatch-seed-only:      {"pass_": false, "wrong": ["after_seed", "never_unwinds", "this_run"], ...}
  c9 --break memfit-not-called:       {"pass_": false, "wrong": ["this_run"], ... "this_run": {"fit_checked": false, "watcher_alive": true}}
  c9 --break memwatch-not-started:    {"pass_": false, "wrong": ["this_run"], ... "this_run": {"fit_checked": true, "watcher_alive": false}}
  c8 --break memfit-ignored:          {"pass_": false, "cases": 274, "failing_n": 2, "failing": [{"case": "fit: 7 free, 5 est + 3 floor", "got": false, "expected": true}, {"case": "fit: 4 free, 5 est, floor off", "got": false, "expected": true}], ...}
  c8 --break memest-seed-only:        {"pass_": false, "cases": 274, "failing_n": 4, "failing": [{"case": "estimate covers the peak seen: jira f=0.1 c2,c6,m5", "got": "1.05 GB", "expected": "covers"}, {"case": "estimate covers the peak seen: confluence f=0.1 c2,c6,m5", "got": "1.17 GB", "expected": "covers"}, ...}
  a real trip inside the seed (f=0.02, --min-free-gb 14.71, --break memfit-ignored so that the fit check lets it start), rc=3:
    [stopped_memory_floor] {"phase": "during_seed", "free_gb": 14.68, "floor_gb": 14.71, "estimate_gb": 0.3, "peak_rss_mb": 222.5, "rss_mb": 222.7, "clean": true, ...}
  --min-free-gb 9999, rc=3: [stopped_memory_floor] {"phase": "before_world", "free_gb": 14.77, "floor_gb": 9999.0, "peak_rss_mb": 59.6, "rss_mb": 59.7, "clean": true, ...}
 Problem 6, star rows and absent families without a control:
  c5 --break m3-star-hit-uncounted:   [c5_star_absent] {"pass_": false, "got": {"keys_hit": 2, "keys_looked_up_no_row": 1, "keys_looked_up_family_absent": 2, "star_rows": 0, ...}, "expected": {"keys_hit": 3, ... "star_rows": 1, ...}
  c5 --break m3-star-miss-uncounted:  [c5_star_absent] {"pass_": false, "got": {"keys_hit": 3, "keys_looked_up_no_row": 0, ...}, "expected": {... "keys_looked_up_no_row": 1, ...}
  c5 --break m3-absent-uncounted:     [c5_star_absent] {"pass_": false, "got": {... "keys_looked_up_family_absent": 0, ...}, "expected": {... "keys_looked_up_family_absent": 2, ...}
  c5 --break m3-absent-image-uncounted: the same with "got": {... "keys_looked_up_family_absent": 1, ...}
 The affected set (unchanged since the first fix round, seen red again):
  c6 --break m5-saff-drop-star (confluence):    [c6_write] {"write": "restrict_leaf_page(2 del + 2 add)", "containment_ok": false, "s_aff_total": 2, "changed": 84, "violations": 84, ...}
  c6 --break m5-saff-drop-userset (confluence): [c6_write] {"write": "remove_space_role_group(1 tuple)", "containment_ok": false, "s_aff_total": 0, "changed": 34, "violations": 34, ...}
  c6 --break m5-saff-drop-tupleset (jira):      [c6_write] {"write": "add_issue(3 tuples)", "containment_ok": false, "s_aff_total": 2, "changed": 1000, "violations": 998, ...}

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
import threading
import _thread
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
MAX_LOAD = 1.5                  # PROVISIONAL (2026-12-23): the probe is one busy thread, so an otherwise idle machine reads up to 1.0; 0.5 more is somebody else
BREAK: set = set()              # instrument sabotages (--break NAME): each one must turn a control red


def broken(name: str) -> bool:
    return name in BREAK


# ---------------------------------------------------------------------------
# Memory: the probe reports its own peak and stops cleanly under a free-memory floor
# ---------------------------------------------------------------------------

class MemoryFloorStop(Exception):
    def __init__(self, phase: str, free_gb: float, floor_gb: float, need_gb: float | None = None, estimate_gb: float | None = None):
        super().__init__(f'free memory {free_gb:.2f} GB under the floor {floor_gb:.2f} GB at {phase}'
                         + (f' (estimate {estimate_gb:.2f} GB + floor = need {need_gb:.2f} GB)' if need_gb is not None else ''))
        self.phase, self.free_gb, self.floor_gb, self.need_gb, self.estimate_gb = phase, free_gb, floor_gb, need_gb, estimate_gb


def load1() -> float | None:
    """The 1-minute load average (the probe's own thread is in it), None where the platform has none (Windows)."""
    try:
        return round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        return None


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
    It cannot interrupt the seeding inside ``build_cell`` (one call): ``check_fit`` runs before it and ``MemWatch`` during it."""

    def __init__(self, floor_gb: float = 0.0):
        self.floor_gb = floor_gb
        self.checks = 0
        self.min_free_gb: float | None = None
        self.fit_checks = 0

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

    def check_fit(self, phase: str, estimate_gb: float, free: float | None = None) -> None:
        """Before seeding: the memory ESTIMATE plus the floor must fit in the free memory now, else stop (the seed's peak is
        where the memory goes, and the watcher can only stop it after the pages are spent). Always on: with the floor
        off (0) the estimate alone must fit. ``free`` is injectable for the c8 control; ``--break memfit-ignored`` skips it."""
        self.fit_checks += 1
        f = free_gb() if free is None else free
        if f is None:
            return
        need = estimate_gb + self.floor_gb
        if f < need and not broken('memfit-ignored') and not broken('memfloor-ignored'):
            raise MemoryFloorStop(phase, f, self.floor_gb, need_gb=need, estimate_gb=estimate_gb)


GUARD = MemGuard()


def cur_rss_mb() -> float:
    """CURRENT resident set in MB. ``_harness.rss_mb('current')`` returns the PEAK on POSIX (rusage has nothing else), which
    makes every delta taken after the seed peak read 0; so on Linux this reads /proc/self/statm."""
    try:
        with open('/proc/self/statm') as fh:
            return int(fh.read().split()[1]) * os.sysconf('SC_PAGE_SIZE') / 2 ** 20
    except (OSError, ValueError, AttributeError):
        return rss_mb('current') or 0.0


class MemWatch(threading.Thread):
    """Watches free memory from a thread for the WHOLE run: the seed inside ``build_cell`` (one call, where the main thread
    cannot check and where the peak falls), the L0 build, the controls and the measurements. When free memory drops under the
    floor it writes the ``stopped_memory_floor`` row, interrupts the main thread (KeyboardInterrupt, caught in main, which
    returns 3 after closing its session), and if the main thread has not unwound in ``grace_s`` it ends the process with exit 3
    (the row is already written). ``free`` and ``hard_exit`` are injectable for the c9 control; ``--break memwatch-ignored``
    makes it never trip and ``--break memwatch-seed-only`` restores the version that stopped watching after the seed."""

    def __init__(self, guard: MemGuard, write_row, poll_s: float = 0.2, grace_s: float = 10.0, free=free_gb, hard_exit=os._exit):
        super().__init__(daemon=True)
        self.guard, self.write_row, self.poll_s, self.grace_s = guard, write_row, poll_s, grace_s
        self.free, self.hard_exit = free, hard_exit
        self.halt = threading.Event()
        self.done = threading.Event()
        self.phase = 'start'
        self.tripped: float | None = None
        self.min_free: float | None = None
        self.polls = 0
        self.max_load: float | None = None           # highest load average polled since the mode began (main resets it)

    def run(self) -> None:
        while not self.halt.wait(self.poll_s):
            ld = load1()
            if ld is not None:
                self.max_load = ld if self.max_load is None else max(self.max_load, ld)
            f = self.free()
            self.polls += 1
            if f is None:
                continue
            self.min_free = f if self.min_free is None else min(self.min_free, f)
            if self.guard.floor_gb > 0 and f < self.guard.floor_gb and not broken('memfloor-ignored') and not broken('memwatch-ignored'):
                self.tripped = f
                try:
                    self.write_row(f, self.phase)
                finally:
                    if not self.halt.is_set():
                        _thread.interrupt_main()
                if not self.done.wait(self.grace_s):
                    sys.stdout.flush()
                    self.hard_exit(3)
                return

    def seed_done(self) -> None:
        self.phase = 'after_seed'
        if broken('memwatch-seed-only'):
            self.halt.set()

    def stop(self) -> None:
        self.halt.set()
        self.done.set()


TARGETS = {                     # the top relation first; the others are what it rests on
    'jira': [('ticket', 'can_view'), ('ticket', 'browse')],
    'confluence': [('page', 'can_view')],
}
OBJ_MODES = {'c1', 'c2', 'c6', 'c10', 'm2', 'm4', 'm5'}       # modes that need the object-major rows (they roughly double L0)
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
      * runs    : maximal runs of CONSECUTIVE ordinals looked up (hits and misses) per family PER ROUND: the number of range
                  scans needed to fetch exactly the looked-up keys and nothing else. Beside it the two bounds a prediction
                  uses: ``range_runs_first_asked`` (rows kept for the rest of the lookup) and ``range_runs_per_query``
    A recursive family is queried once per round, so queries are NOT the number of families touched."""

    def __init__(self) -> None:
        self.keys: dict = {}                 # hit key -> BitMap
        self.hit_bm: dict = {}               # family -> BitMap of hit ordinals
        self.miss_bm: dict = {}              # family -> BitMap of miss ordinals (family present)
        self.absent_bm: dict = {}            # family -> BitMap of candidate ordinals (family has no row)
        self.star_miss = 0
        self.rounds: list = [[0, 0, 0]]      # per round: [point, star, image] queries issued
        self.r_ords: list = [{}]             # per round: family -> BitMap of the ordinals looked up THIS round (hit or miss, family has rows)
        self.r_hit: list = [{}]              # per round: family -> BitMap of those that had a row
        self.r_star: list = [[0, 0]]         # per round: [star rows found, star lookups with no row]
        self.r_new: list = [{}]              # per round: family -> BitMap of the ordinals looked up for the FIRST time in this evaluation
        self.asked: dict = {}                # family -> BitMap of every ordinal looked up so far
        self.query_runs = 0                  # range scans when every query issues its own and nothing is remembered between queries
        self.hits_repeated = self.misses_repeated = 0        # row lookups with multiplicity (the same key asked again counts again)
        self.point_q = self.image_q = 0

    def begin_round(self) -> None:
        if not broken('m3-rounds-merged'):   # c5 sabotage: every round's queries pile into one bucket
            self.rounds.append([0, 0, 0])
            self.r_ords.append({})
            self.r_hit.append({})
            self.r_star.append([0, 0])
            self.r_new.append({})

    def _look(self, fam, ords: BitMap, hits: BitMap) -> None:
        self.r_ords[-1].setdefault(fam, BitMap()).update(ords)
        self.r_hit[-1].setdefault(fam, BitMap()).update(hits)
        old = self.asked.setdefault(fam, BitMap())
        self.r_new[-1].setdefault(fam, BitMap()).update(ords - old)
        old.update(ords)
        self.query_runs += self._runs_of(ords)
        self.hits_repeated += len(hits)
        self.misses_repeated += len(ords) - len(hits)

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
        fam = (T, r, st, sp)
        if bm is not None:
            if sord == STAR:
                if not broken('m3-star-hit-uncounted'):          # c5 sabotage: a star row found is not counted
                    self.note(T, r, st, sp, sord, bm)
                    self.r_star[-1][0] += 1
            else:
                self.note(T, r, st, sp, sord, bm)
                self._look(fam, BitMap([sord]), BitMap([sord]))
        elif sord == STAR:
            if not broken('m3-star-miss-uncounted'):             # c5 sabotage: a star lookup with no row is not counted
                self.star_miss += 1
                self.r_star[-1][1] += 1
        elif family_absent:
            if not broken('m3-absent-uncounted'):                # c5 sabotage: a lookup into a family with no row is not counted
                self.absent_bm.setdefault(fam, BitMap()).add(sord)
        elif not broken('m3-miss-uncounted'):
            self.miss_bm.setdefault(fam, BitMap()).add(sord)
            self._look(fam, BitMap([sord]), EMPTY)

    def image(self, T, r, st, sp, cand: BitMap, hits: BitMap, absent: bool) -> None:
        self.rounds[-1][2] += 1
        self.image_q += 1
        if absent:
            if not broken('m3-absent-uncounted') and not broken('m3-absent-image-uncounted'):
                self.absent_bm.setdefault((T, r, st, sp), BitMap()).update(cand)
            return
        miss = cand - hits
        if miss and not broken('m3-miss-uncounted'):
            self.miss_bm.setdefault((T, r, st, sp), BitMap()).update(miss)
        self._look((T, r, st, sp), hits | (miss if not broken('m3-miss-uncounted') else EMPTY), hits)

    @staticmethod
    def _runs_of(ords: BitMap) -> int:
        n, prev = 0, None
        for o in ords:
            if prev is None or o != prev + 1:
                n += 1
            prev = o
        return n

    def runs_per_round(self) -> list:
        """Range scans needed in each round: per family, the maximal runs of consecutive ordinals looked up IN THAT ROUND.
        Ordinals asked in different rounds are never merged (a round's fetch needs the previous round's answer)."""
        return [sum(self._runs_of(b) for b in d.values()) for d in self.r_ords]

    def summary(self) -> dict:
        fams = {k[:4] for k in self.keys} | set(self.miss_bm)
        miss = sum(len(b) for b in self.miss_bm.values())
        absent = sum(len(b) for b in self.absent_bm.values())
        live = [i for i, x in enumerate(self.rounds) if sum(x)]
        per_round = [sum(self.rounds[i]) for i in live]
        rr = self.runs_per_round()
        rn = [sum(self._runs_of(b) for b in d.values()) for d in self.r_new]
        stars = sum(x[0] for x in self.r_star)
        hits = len(self.keys)
        return dict(distinct_keys=hits, keys_hit=hits, keys_looked_up_no_row=miss + self.star_miss,
                    keys_looked_up_family_absent=absent,
                    keys_looked_up_total=hits + miss + self.star_miss + absent,
                    families_touched=len(fams),            # NOT the number of range scans: see range_runs
                    range_runs=sum(rr[i] for i in live),
                    range_runs_per_round=[rr[i] for i in live],
                    range_runs_first_asked=sum(rn[i] for i in live),       # low bound: a row read once is kept for the rest of the lookup
                    range_runs_per_query=self.query_runs,                  # high bound: no query reuses or merges with another
                    keys_hit_repeated=self.hits_repeated + stars, keys_no_row_repeated=self.misses_repeated + sum(x[1] for x in self.r_star),
                    star_queries=sum(x[1] for x in self.rounds),
                    keys_hit_per_round=[sum(len(b) for b in self.r_hit[i].values()) + self.r_star[i][0] for i in live],
                    keys_no_row_per_round=[sum(len(b) - len(self.r_hit[i].get(f, EMPTY)) for f, b in self.r_ords[i].items()) + self.r_star[i][1] for i in live],
                    per_round_note='per-round figures let a prediction be recomputed later; a key asked again in a later round is a hit/miss again there, so these sum to more than keys_hit',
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
        self.row_nodes: set = set()      # distinct (T, r, oord) whose stored rows were asked for and exist
        self.miss_nodes: set = set()     # ... and have no row of any shape (a lookup that finds nothing still costs one)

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
                (self.row_nodes if row else self.miss_nodes).add((T, r, o))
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
        del res
        gc.collect()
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
    for _label, u in subjects:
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
    for _label, u in subjects:
        res = eng.lookup('...', 'user', u)
        wants[u] = {}
        for k in keys:      # kept as ordinals, not as 62 sets of names held at once
            nm = engine_names(eng, res, *k)[0]
            wants[u][k] = BitMap([l0.ords.of[k[0]][x] for x in nm])      # a KeyError here = an engine answer L0 has never heard of
        del res
        gc.collect()                    # a lookup leaves its working set in reference cycles (about 0.8 GB at f=0.1 until a full collection)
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
            d = [f'{k[0]}#{k[1]}' for k in keys if ev.F.get(k, EMPTY) != wants[u][k]]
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
        for _label, u in subjects:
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
    for _label, u in subjects:
        ev = evaluate(l0, ast, plans, keys, 'user', u)
        clean += sum(ev.F.get(k, EMPTY) != wants[u][k] for k in keys)
    out.row('c2_clean_baseline', pass_=clean == 0, keys_differing=clean)
    out.row('c2_summary', pass_=all_seen and clean == 0)
    return all_seen and clean == 0


RESULTS: dict = dict(m1={}, m3={}, m4={}, m5={}, m6={}, m7={}, load={})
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
            RESULTS['m1'].setdefault((f'{T_r[0]}#{T_r[1]}', label), {})[u] = med
            out.row('m1', target=f'{T_r[0]}#{T_r[1]}', subject_class=label, subject=u,
                    result_size=len(ev.F[T_r]), time_s=round(med, 6),
                    reps_s=[round(x, 6) for x in reps], fixpoint_rounds=ev.rounds, row_reads=ev.row_reads,
                    names_resolved=False, plan_built_once=True,
                    note='live in-memory BitMaps: NO blob deserialization is in this time (m7 measures it; m3 predicts the I/O)')


def predict_fetch(tr: dict) -> dict:
    """The M3 counts times the m7 per-key / per-range costs (seconds). {} when m7 did not run in this process.
    ``low`` = the cheaper of point gets and range scans, every row read once per lookup; ``high`` = the dearer of the two with
    nothing remembered between queries and families without a row probed too. A verdict needs both on the same side of its limit."""
    if not COSTS:
        return {}
    c = COSTS

    def deser(n, nbytes):
        return n * c['deser_a_us'] + nbytes * c['deser_b_us_per_byte']
    hit, miss, absent, nbytes = tr['keys_hit'], tr['keys_looked_up_no_row'], tr['keys_looked_up_family_absent'], tr['fetched_bytes']
    hit2, miss2 = tr['keys_hit_repeated'], tr['keys_no_row_repeated']
    d1 = deser(hit, nbytes)
    d2 = d1 * hit2 / hit if hit else 0.0
    point = hit * c['point_hit_us'] + miss * c['point_miss_us'] + d1
    rng = tr['range_runs'] * c['range_fixed_us'] + hit * c['range_row_us'] + d1
    low = min(point, tr['range_runs_first_asked'] * c['range_fixed_us'] + hit * c['range_row_us'] + d1)
    high = max(hit2 * c['point_hit_us'] + miss2 * c['point_miss_us'],
               (tr['range_runs_per_query'] + tr['star_queries']) * c['range_fixed_us'] + hit2 * c['range_row_us']) + absent * c['point_miss_us'] + d2
    return dict(pred_fetch_low_s=round(low / 1e6, 6), pred_fetch_high_s=round(high / 1e6, 6),
                pred_fetch_point_s=round(point / 1e6, 6), pred_fetch_range_s=round(rng / 1e6, 6), pred_deserialize_s=round(d1 / 1e6, 6),
                pred_basis='counts x m7 costs measured in THIS process (SQLite, warm page cache); no measured time of the evaluation itself')


def run_m3(l0, ast, plans, subjects, out: Out, args) -> None:
    for T_r in TARGETS[args.world]:
        for label, u in subjects:
            GUARD.check('m3')
            tr = Track()
            ev = evaluate(l0, ast, plans, [T_r], 'user', u, track=tr)
            sm = tr.summary()
            pred = predict_fetch(sm)
            RESULTS['m3'].setdefault((f'{T_r[0]}#{T_r[1]}', label), {})[u] = pred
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
        keys_n, nodes_n, miss_n, rown_n = [], [], [], []
        for _kind, o in picks:
            tk: dict = {}
            pc = PointCheck(l0, ast, 'user', u, track=tk)
            res = pc.check(T, r, o)
            assert res == (o in F), f'pointwise check disagrees with the lookup for {u} {T}#{r} ord {o}'
            keys_n.append(len(tk))
            nodes_n.append(len(pc.nodes))
            miss_n.append(len(pc.miss_nodes))
            rown_n.append(len(pc.row_nodes))
        if keys_n:
            row = dict(target=f'{T}#{r}', subject_class=label, subject=u, result_size=len(F), checks=len(keys_n),
                       keys_median=statistics.median(keys_n), keys_max=max(keys_n), keys_mean=round(statistics.mean(keys_n), 2),
                       nodes_median=statistics.median(nodes_n), nodes_max=max(nodes_n),
                       nodes_asked_no_row_median=statistics.median(miss_n), nodes_asked_with_row_median=statistics.median(rown_n))
            if COSTS:        # a warm-cache prediction, not a measured check. low: one fetch per node that has rows; high: one per key and one per node with no row
                c = COSTS
                row['pred_check_ms_low'] = round(statistics.median([rn * min(c['point_hit_us'], c['range_fixed_us']) + k * c['deser_a_us']
                                                                    for rn, k in zip(rown_n, keys_n, strict=True)]) / 1e3, 4)
                row['pred_check_ms_high'] = round(statistics.median([k * (c['point_hit_us'] + c['deser_a_us']) + m * c['point_miss_us']
                                                                     for m, k in zip(miss_n, keys_n, strict=True)]) / 1e3, 4)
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
        self.rows_read: list = []        # the object-side rows (ObjRow) read, for the storage-read prediction of 'find S_aff'
        self.nodes_no_row = 0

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

    def _rows(self, T, r, o) -> dict:
        row = self.l0.obj.get((T, r), {}).get(o, {})
        if row:
            self.rows_read.extend(row.values())
        else:
            self.nodes_no_row += 1
        return row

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
            for (pt, pp), row in self._rows(T, expr.tupleset_rel, o).items():
                if pp != '...':
                    raise NotImplementedError('userset parent in a tupleset')
                for p in row.bm:
                    m, mg = self.members(pt, p, expr.target_rel)
                    bm, g = bm | m, g or mg
            return bm, g
        if isinstance(expr, Direct):
            restr = _restr(expr)
            bm, g = EMPTY, False
            for (st, sp), row in self._rows(T, r, o).items():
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
    for _op, raw in ops:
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


ROUTINE = {                     # world -> {write-name prefix: the side design 6.3 evaluates it on}; R2 needs EVERY one of its world's writes
    'jira': {'add_issue': 'object', 'set_security_level': 'object', 'add_project_role_member': 'subject'},
    'confluence': {'restrict_leaf_page': 'object', 'restrict_largest_subtree_root': 'object', 'remove_space_role_group': 'object',
                   'add_user_to_top_group': 'subject', 'add_user_to_leaf_group': 'subject'},
}
SIDE = {k: v for d in ROUTINE.values() for k, v in d.items()}


def l0_row_sizes(l0: L0, raw: tuple) -> list:
    """Serialized bytes of the L0 rows one tuple lives in (subject-major, object-major); 0 for a row that does not exist."""
    sp, st, sn, rel, ot, on = raw
    shape, key = (st, sp), (ot, rel)
    oord, sord = l0.ords.find(ot, on), l0.ords.find(st, sn) if sn != '*' else None
    if sn == '*':
        a = l0.star.get(key, {}).get(shape)
    else:
        rm = l0.subj.get(key, {}).get(shape)
        a = rm.rows.get(sord) if rm is not None else None
    b = (l0.obj or {}).get(key, {}).get(oord, {}).get(shape)
    return [len(a.serialize()) if a is not None else 0, len(b.bm.serialize()) if b is not None else 0]


def design_side(name: str) -> str:
    """Which side design 6.3 evaluates a routine write on: a membership write (one subject, many objects) is SUBJECT-bound; a
    structural write (one object, many subjects) and a region large on both sides are OBJECT-bound. The probe times the
    subject-bound lookup for every write, so for an 'object' write its time is an UPPER bound. An unknown name is treated as
    'object' (the safe side: it can then never be called not affordable)."""
    for prefix, side in SIDE.items():
        if name.startswith(prefix):
            return side
    return 'object'


def m5_measure(w, l0: L0, ast, plans, args, subject_cap: int, reeval_k: int, only=None, writes=None, target=None) -> list:
    """M5: for each routine write, with the top relation pinned. Truth = subject-bound evaluation of the pin before and
    after for every user of the sample (+ the ghost); S_aff = the design's affected set (``s_aff_of``, before AND
    after the write); the pin cost = ``pin_cost`` per changed subject; the re-evaluation time = the time to evaluate
    the pin from L0 (``timed_once``, the M1 function) for the members of S_aff in the AFTER state, ALL of them or a
    random sample of ``reeval_k`` with the mean extrapolated and labelled (no verdict is given from one). The control inside: every changed subject is
    in S_aff (the design's converse lemma)."""
    T_r = target or TARGETS[w.world][0]
    plan = get_plan(ast, plans, [T_r])
    tsets = tuplesets_of(ast, plan)
    ix = w.index
    users = list(ix.users)
    if subject_cap <= 0 or subject_cap >= len(users):
        sample = users
    else:                                              # a SEEDED RANDOM sample (the old first-N was biased by family order)
        keep = set(random.Random(args.seed + 11).sample(users, subject_cap))
        sample = [u for u in users if u in keep]
    sampled = len(sample) < len(users)
    scale = 1.0 if broken('m5-scale-ignored') else len(users) / len(sample)      # what the per-user pin figures are multiplied by (the ghost is exact)
    population = (f'SAMPLE: {len(sample)} of {len(users)} users + ghost; the *_est_all figures are x{scale:.3f} (ghost exact)'
                  if sampled else f'ALL {len(users)} users + ghost')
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
    for name, ops, note in (routine_writes(w, l0, args) if writes is None else writes):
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
        reads_lo, reads_hi = [], []
        l0_sizes = [l0_row_sizes(l0, raw) for _, raw in ops]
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
            if COSTS:                                    # NOT timed: the L0 keys each re-evaluation would fetch, times the m7 costs
                for u in tset:
                    GUARD.check('m5-reads')
                    trk = Track()
                    evaluate(l0, ast, plans, [T_r], 'user', u, track=trk)
                    pf = predict_fetch(trk.summary())
                    reads_lo.append(pf['pred_fetch_low_s'])
                    reads_hi.append(pf['pred_fetch_high_s'])
            l0_sizes = [[max(x, y) for x, y in zip(old, l0_row_sizes(l0, raw), strict=True)] for old, (_, raw) in zip(l0_sizes, ops, strict=False)]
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
        ch_u = [u for u in changed if u != 'ghost0']
        ch_g = [u for u in changed if u == 'ghost0']
        t0 = time.perf_counter()
        costs_u = [pin_cost(before[u], after[u]) for u in ch_u]
        pin_u_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        costs_g = [pin_cost(before[u], after[u]) for u in ch_g]
        pin_g_s = time.perf_counter() - t0
        costs = costs_u + costs_g
        pin_s = pin_u_s + pin_g_s                                          # in the sample
        pin_est_s = pin_u_s * scale + pin_g_s                              # over ALL users (the user part scaled)

        containers_est, bytes_est, bits_est = (round(sum(x[k_] for x in costs_u) * scale + sum(x[k_] for x in costs_g)) for k_ in ('containers', 'bytes', 'bits'))
        changed_est = round(len(ch_u) * scale + len(ch_g))
        whole_bytes_est = round(sum(len(after[u].serialize()) for u in ch_u) * scale + sum(len(after[u].serialize()) for u in ch_g))
        tt = [times[u] for u in tset]
        full = len(tset) == n_aff_total
        reeval_s = sum(tt) if full else statistics.mean(tt) * n_aff_total if tt else 0.0
        in_mem_s = apply_s + find_s + reeval_s + pin_est_s
        # the storage parts, each labelled; None when m7 did not run in this process (no cost to multiply by)
        side = design_side(name)
        parts = dict(pred_reads_reeval_low_s=None, pred_reads_reeval_high_s=None, pred_reads_find_s_aff_s=None, pred_reads_old_pin_low_s=None,
                     pred_reads_old_pin_high_s=None, pred_l0_rows_low_s=None, pred_l0_rows_high_s=None, pred_writes_pin_low_s=None, pred_writes_pin_high_s=None)
        low_s = high_s = None
        if COSTS and len(reads_hi) == len(tset):
            c = COSTS

            def rd(n, nbytes, c=c):                             # n point gets of rows of nbytes in all
                return n * (c['point_hit_us'] + c['deser_a_us']) + nbytes * c['deser_b_us_per_byte']

            def wr(n, nbytes, c=c):
                return n * c['write_fixed_us'] + nbytes * c['write_per_byte_us']
            k = 1.0 if full else (n_aff_total / len(tset) if tset else 0.0)
            # finding S_aff walks the object-side rows, before and after the write
            find_rows = [x.bm for ex in (ex_b, ex_a) for x in ex.rows_read]
            p_find = rd(len(find_rows), sum(len(b.serialize()) for b in find_rows)) + (ex_b.nodes_no_row + ex_a.nodes_no_row) * c['point_miss_us']
            # each re-evaluated pin is compared with the stored one, which is read (one row, or one per container over the threshold)
            p_lo = p_hi = 0.0
            for u in subjects:
                if (uord[u] in aff) if u in uord else ghost_aff:
                    b_ = len(before[u].serialize())
                    nr = before[u].get_statistics()['n_containers'] if b_ > SEG_THRESHOLD else 1
                    pt, rg = rd(nr, b_), c['range_fixed_us'] + nr * c['range_row_us'] + nr * c['deser_a_us'] + b_ * c['deser_b_us_per_byte']
                    m = scale if u in uord else 1.0
                    p_lo, p_hi = p_lo + m * min(pt, rg), p_hi + m * max(pt, rg)
            # design 6.2: per tuple the two bitmap rows (whole) and the two entity rows (mentions; small, so no bytes are priced), and
            # the store row (epoch, watermark): once per write at least, once per tuple at most (6.5 says 15 rows for 3 tuples). Read, then written
            b_l0 = sum(sum(x) for x in l0_sizes)
            n_lo, n_hi = (2 * len(ops),) * 2 if broken('m5-l0-two-rows') else (4 * len(ops) + 1, 5 * len(ops))
            l0_lo, l0_hi = rd(n_lo, b_l0) + wr(n_lo, b_l0), rd(n_hi, b_l0) + wr(n_hi, b_l0)
            if broken('m5-find-unpriced'):
                p_find = 0.0
            if broken('m5-old-pin-unpriced'):
                p_lo = p_hi = 0.0
            # the changed pins: one row per changed container, or whole rows; the cheaper and the dearer of the two
            w_c, w_w = wr(containers_est, bytes_est), wr(changed_est, whole_bytes_est)
            r_lo, r_hi = sum(reads_lo) * k, sum(reads_hi) * k
            parts = dict(pred_reads_reeval_low_s=round(r_lo, 6), pred_reads_reeval_high_s=round(r_hi, 6), pred_reads_find_s_aff_s=round(p_find / 1e6, 6),
                         pred_reads_old_pin_low_s=round(p_lo / 1e6, 6), pred_reads_old_pin_high_s=round(p_hi / 1e6, 6),
                         pred_l0_rows_low_s=round(l0_lo / 1e6, 6), pred_l0_rows_high_s=round(l0_hi / 1e6, 6), pred_writes_pin_low_s=round(min(w_c, w_w) / 1e6, 6),
                         pred_writes_pin_high_s=round((max(w_c, w_w) + c['commit_us']) / 1e6, 6))
            low_s = in_mem_s + r_lo + (p_find + l0_lo + p_lo + min(w_c, w_w)) / 1e6
            high_s = in_mem_s + r_hi + (p_find + l0_hi + p_hi + max(w_c, w_w) + c['commit_us']) / 1e6
            if broken('m5-storage-unpriced'):              # c10 sabotage: the total is the in-memory time alone
                low_s = high_s = in_mem_s
        row = dict(write=name, target=note, ops=[f'{op} {r[1]}:{r[2]}' + ('#' + r[0] if r[0] != '...' else '') + f' {r[3]} {r[4]}:{r[5]}' for op, r in ops],
                   pinned_key=f'{T_r[0]}#{T_r[1]}',
                   s_aff_users=len(aff), s_aff_generic_row=ghost_aff, s_aff_total=n_aff_total, s_aff_other_shape_mentioned=other,
                   pin_population=population, pin_population_sampled=sampled, pin_scale_factor=round(scale, 4),
                   subjects_evaluated=len(subjects), subjects_in_sample_of=len(users) + 1,
                   s_aff_changed_observed=len(changed), s_aff_changed_est_all_users=changed_est,
                   s_aff_over_changed=(round(n_aff_total / len(changed), 2) if changed and not sampled else None),
                   containment_ok=not viol, containment_violations=viol[:5], containment_violation_count=len(viol),
                   bits_changed=sum(c['bits'] for c in costs), bits_changed_est_all_users=bits_est,
                   containers_rewritten=sum(c['containers'] for c in costs), containers_rewritten_est_all_users=containers_est,
                   containers_roaring_check=sum(c['containers_roaring'] for c in costs),
                   bytes_written_whole_containers=sum(c['bytes'] for c in costs), bytes_written_whole_containers_est_all_users=bytes_est,
                   max_containers_one_subject=max([c['containers'] for c in costs] or [0]),
                   apply_s=round(apply_s, 6), find_s_aff_s=round(find_s, 6), reeval_s=round(reeval_s, 6),
                   reeval_basis=('ALL of S_aff timed' if full else f'SAMPLE: {len(tt)} of {n_aff_total} timed, mean x {n_aff_total} (EXTRAPOLATED)'),
                   reeval_timed_n=len(tt), reeval_mean_s=round(statistics.mean(tt), 6) if tt else None,
                   pin_compare_write_s=round(pin_s, 6), pin_compare_write_est_all_users_s=round(pin_est_s, 6),
                   write_in_memory_s=round(in_mem_s, 4), **parts,
                   write_total_low_s=(None if low_s is None or (side == 'object' and not broken('m5-low-bound-for-object')) else round(low_s, 4)),
                   write_total_high_s=(round(high_s, 4) if high_s is not None else None),
                   write_total_basis=('in-memory parts + PREDICTED storage: L0 reads of the re-evaluations, of finding S_aff, the old pins, the L0 rows of design 6.2 (2 bitmap, 2 entity, 1 store row a tuple) read and written, the pin rows '
                                      'written, one commit. SQLite, warm cache, synchronous=OFF: a real store costs more' if high_s is not None else
                                      'NOT GIVEN: m7 did not run in this process, so the storage reads and writes cannot be priced; write_in_memory_s is in memory only'),
                   design_side=side, time_is_upper_bound=(side == 'object'), reeval_sampled=not full,
                   note='the figures marked est_all_users scale the sampled users to all users; the plain counts are for the evaluated subjects; S_aff is for ALL mentioned '
                        'users. Re-evaluation is the SUBJECT-bound lookup per affected subject: for a write the design evaluates OBJECT-bound (design_side=object) '
                        'every time here is an UPPER BOUND, and a verdict may only say affordable or not decided')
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
    g0 in the doc family; range runs per round 1 = {u0}, 3 = {u0} {g0} {g3}, 2 = {u0} {g1}, 3 = {u0} {g0,g1} {g3}, so 9; without
    the two repeats of u0's own row 7; rows found with multiplicity 6 (u0 three times, g0, g1, g3)."""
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
               range_runs=9, range_runs_per_round=[1, 3, 2, 3], range_runs_first_asked=7, range_runs_per_query=9,
               keys_hit_repeated=6, keys_no_row_repeated=4, families_touched=4)
    got = {k: sm[k] for k in exp}
    syn_ok = got == exp and sorted(ev.F[('doc', 'can_view')]) == [0, 1]
    out.row('c5_synthetic', pass_=syn_ok, got=got, expected=exp, broken=sorted(BREAK))

    # star rows and absent families: u0 is in g0; viewer has u0's row on d1 and a star row on d0; editor has NO row of any shape.
    # u0 on can_view = viewer or editor. member: point u0 -> hit. viewer: point u0 -> hit, star -> hit. editor: point u0 -> family
    # absent, star -> no row (a star miss), image {g0} -> family absent. Hand-derived: keys_hit 3, no_row 1, family_absent 2,
    # star_rows 1, queries 1 + 2 + 3 = 6, runs: member {0}, viewer {0}, editor none = 2 (the order of the rounds is the plan's: sorted).
    sast2, _ = _parse_schema_ast_checked(
        'model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\ntype doc\n  relations\n    define viewer: [user, user:*]\n'
        '    define editor: [user, user:*, group#member]\n    define can_view: viewer or editor\n')
    s2 = L0()
    s2.ords.get('user', 'u0')
    assert l0_apply(s2, 'add', ('...', 'user', 'u0', 'member', 'group', 'g0'))
    for n in ('d0', 'd1'):
        s2.ords.get('doc', n)
    assert l0_apply(s2, 'add', ('...', 'user', 'u0', 'viewer', 'doc', 'd1'))
    assert l0_apply(s2, 'add', ('...', 'user', '*', 'viewer', 'doc', 'd0'))
    tr2 = Track()
    ev2 = evaluate(s2, sast2, {}, [('doc', 'can_view')], 'user', 'u0', track=tr2)
    sm2_ = tr2.summary()
    exp2 = dict(keys_hit=3, keys_looked_up_no_row=1, keys_looked_up_family_absent=2, star_rows=1, queries_total=6, range_runs=2)
    got2 = {k: sm2_[k] for k in exp2}
    got2['queries_per_round_sorted'] = sorted(sm2_['queries_per_round'])
    got2['range_runs_per_round_sorted'] = sorted(sm2_['range_runs_per_round'])
    exp2['queries_per_round_sorted'] = [1, 2, 3]
    exp2['range_runs_per_round_sorted'] = [0, 1, 1]
    star_ok = got2 == exp2 and sorted(ev2.F[('doc', 'can_view')]) == [0, 1]
    out.row('c5_star_absent', pass_=star_ok, got=got2, expected=exp2, broken=sorted(BREAK))
    syn_ok = syn_ok and star_ok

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
        for _label, u in subjects[:8]:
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
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sxx if sxx else 0.0
    return my - b * mx, b


def _fit(xs, ys):
    """Fixed and per-unit cost, both >= 0. A least-squares line through noisy times can have a negative intercept or slope, and a
    negative cost times a large count would subtract time from a prediction: then the slope alone (through 0) or the mean alone."""
    if len(set(xs)) < 2:
        return statistics.mean(ys), 0.0
    a, b = _ols(xs, ys)
    if broken('m7-fit-negative') or (a >= 0 and b >= 0):
        return a, b
    if b < 0:
        return statistics.mean(ys), 0.0
    return 0.0, sum(x * y for x, y in zip(xs, ys, strict=True)) / sum(x * x for x in xs)


def cost_families(l0: L0) -> list:
    """Every L0 row family of the subject-side table, subject rows AND star rows: [(fam id, 'subj'|'star', {sord: BitMap})].
    A star family holds ONE row, keyed STAR. The ids are stable (sorted keys), so a sample and the population agree."""
    fams, fam = [], 0
    for key in sorted(l0.subj):
        for shape in sorted(l0.subj[key]):
            fam += 1
            fams.append((fam, 'subj', l0.subj[key][shape].rows))
    for key in sorted(l0.star):
        for shape in sorted(l0.star[key]):
            fam += 1
            fams.append((fam, 'star', {STAR: l0.star[key][shape]}))
    return fams


def cost_population(l0: L0) -> dict:
    """Blob sizes over the FULL population of rows (not the sample): rows, families, star rows, mean / p50 / p99 / max bytes."""
    from collections import Counter
    cnt: Counter = Counter()
    fams = cost_families(l0)
    for _f, _k, rows in fams:
        for bm in rows.values():
            cnt[len(bm.serialize())] += 1
    n = sum(cnt.values())
    acc, p50, p99 = 0, None, None
    for size in sorted(cnt):
        acc += cnt[size]
        if p50 is None and acc >= 0.5 * n:
            p50 = size
        if p99 is None and acc >= 0.99 * n:
            p99 = size
    return dict(population_rows=n, population_families=len(fams), population_star_rows=sum(1 for f in fams if f[1] == 'star'),
                population_mean_blob_bytes=round(sum(k * v for k, v in cnt.items()) / n, 1) if n else 0.0,
                population_p50_blob_bytes=p50, population_p99_blob_bytes=p99, population_max_blob_bytes=max(cnt) if cnt else 0)


def build_cost_db(l0: L0, path: Path, max_rows: int, seed: int = 0):
    """An on-disk SQLite table of L0 subject-side rows: (fam, sord) -> serialized BitMap, WITHOUT ROWID so the primary
    key is the table, as a store of (family, ordinal) rows would be. The rows are a SEEDED SAMPLE ACROSS ALL FAMILIES:
    every family gets at least one row, the rest in proportion to its size, and EVERY star row is in (a star family is
    one row). With ``max_rows`` at or above the population it is the whole table. ``--break m7-sample-first`` restores
    the old take-the-first-rows-in-family-order behaviour (it must turn c7 red). Returns (con, items, stats) where
    items = [(fam, sord, nbytes, bm)] and stats puts the blob sizes of the sample beside those of the FULL population."""
    if path.exists():
        path.unlink()
    con = sqlite3.connect(str(path))
    con.execute('PRAGMA synchronous=OFF')
    con.execute('PRAGMA journal_mode=MEMORY')
    con.execute('CREATE TABLE l0row (fam INTEGER NOT NULL, sord INTEGER NOT NULL, v BLOB NOT NULL, PRIMARY KEY (fam, sord)) WITHOUT ROWID')
    fams = cost_families(l0)
    total = sum(len(r) for _f, _k, r in fams)
    cap = max(max_rows, len(fams))
    rnd = random.Random(seed)
    items, batch = [], []
    if broken('m7-sample-first'):
        for fam, kind, rows in fams:
            if kind != 'subj':
                continue
            for sord, bm in sorted(rows.items()):
                if len(items) >= cap:
                    break
                blob = bm.serialize()
                batch.append((fam, sord, blob))
                items.append((fam, sord, len(blob), bm))
    else:
        for fam, _kind, rows in fams:
            quota = len(rows) if total <= cap else min(len(rows), max(1, round(cap * len(rows) / total)))
            picked = sorted(rows) if quota >= len(rows) else sorted(rnd.sample(list(rows), quota))
            for sord in picked:
                bm = rows[sord]
                blob = bm.serialize()
                batch.append((fam, sord, blob))
                items.append((fam, sord, len(blob), bm))
    con.executemany('INSERT INTO l0row VALUES (?,?,?)', batch)
    con.commit()
    sizes = [x[2] for x in items]
    star_fams = {f for f, k, _ in fams if k == 'star'}
    stats = cost_population(l0)
    stats.update(sample_rows=len(items), sample_families=len({x[0] for x in items}), sample_star_rows=sum(1 for x in items if x[0] in star_fams),
                 sample_mean_blob_bytes=round(statistics.mean(sizes), 1) if sizes else 0.0, sample_max_blob_bytes=max(sizes) if sizes else 0,
                 sample_method=('FIRST rows in family order (the old, broken way)' if broken('m7-sample-first') else
                                'seeded stratified sample: >= 1 row per family, the rest proportional, every star row'),
                 sample_seed=seed)
    return con, items, stats


def fetch_decode(con, fam: int, sord: int):
    row = con.execute('SELECT v FROM l0row WHERE fam=? AND sord=?', (fam, sord)).fetchone()
    if row is None:
        return None
    if broken('m7-deser-skipped'):               # c7 sabotage: the blob is fetched but never deserialized
        return EMPTY
    return BitMap.deserialize(row[0])


def m7_costs(con, items, args, inject: float = 0.0, inject_write: float = 0.0) -> dict:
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
    da, db = _fit(dx, dy)
    # range scans: L consecutive stored rows of the biggest family
    byfam: dict = {}
    for f, o, _nb, _ in items:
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
    ra, rb = _fit(rx, ry)
    # writes: INSERT OR REPLACE of an existing row with its own blob, one statement per row inside one transaction (each
    # timed alone, OLS on blob size), then the COMMIT of a one-row transaction apart. synchronous=OFF, journal in memory:
    # the commit is a LOWER bound for a real store (no fsync, no network).
    wsql = 'INSERT OR REPLACE INTO l0row VALUES (?,?,?)'
    wsz, wus = [], []
    wrows = [(f, o, blobs[i]) for i, (f, o, _, _) in enumerate(pick[:min(len(pick), 2000)])]
    for f, o, b_ in wrows:
        if broken('m7-write-timer-after'):       # c7 sabotage: the clock starts after the write
            if inject_write:
                time.sleep(inject_write)
            cur.execute(wsql, (f, o, b_))
            t0 = time.perf_counter()
        else:
            t0 = time.perf_counter()
            if inject_write:
                time.sleep(inject_write)
            cur.execute(wsql, (f, o, b_))
        wus.append((time.perf_counter() - t0) * 1e6)
        wsz.append(len(b_))
    con.commit()
    cms = []
    for f, o, b_ in wrows[:30]:
        cur.execute(wsql, (f, o, b_))
        t0 = time.perf_counter()
        con.commit()
        cms.append((time.perf_counter() - t0) * 1e6)
    wa, wb = _fit(wsz, wus)
    return dict(point_hit_us=point_hit, point_miss_us=point_miss, deser_a_us=da, deser_b_us_per_byte=db, deser_mean_us=deser,
                range_fixed_us=ra, range_row_us=rb, rows_in_db=len(items), ops=n, mean_blob_bytes_in_pick=statistics.mean(sizes),
                max_blob_bytes_in_pick=max(sizes), range_family_rows=len(ords), range_samples=len(rx),
                write_fixed_us=wa, write_per_byte_us=wb, write_mean_us=statistics.mean(wus),
                commit_us=statistics.median(cms) if cms else 0.0, write_rows_timed=len(wus))


def run_m7(l0, out: Out, args) -> None:
    """m7: measured on SQLite (a file under --dbdir, warm page cache, the whole table sampled up to --m7-rows rows):
    a point get that finds a row, a point get that finds none, the range-scan fixed cost and per-row cost (an OLS
    fit of scan time on rows returned), and BitMap.deserialize per blob (fit on size). M3's counts are multiplied by these."""
    GUARD.check('m7')
    path = Path(args.dbdir) / f'm7-cost-{os.getpid()}.sqlite'
    con, items, stats = build_cost_db(l0, path, args.m7_rows, seed=args.seed + 17)
    try:
        c = m7_costs(con, items, args)
    finally:
        con.close()
        try:
            path.unlink()
        except OSError:
            pass
    COSTS.update({k: v for k, v in c.items()})
    COSTS['population_mean_blob_bytes'] = stats['population_mean_blob_bytes']
    RESULTS['m7'].update(c)
    RESULTS['m7'].update(stats)
    out.row('m7_sqlite_costs', **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in c.items()}, **stats,
            blob_sizes_note='the costs were measured on the SAMPLE table; population_* are the blob sizes of EVERY row (judge the sample by them)',
            units='microseconds per key / per range / per blob (deser_b is per byte)', cache='warm (the table was just written)',
            note='a store with PostgreSQL costs more per round trip: NOT measured here (scripts/pg_local.sh is the leg for it)')


def run_c7(l0, out: Out, args) -> bool:
    """c7: the m7 instrument. Rows fetched through the SAME ``fetch_decode`` m7 uses decode to exactly the L0 bitmaps, an
    injected sleep is seen in the point-get cost AND in the write cost (a cost of 0 would multiply every count to nothing),
    and the cost table is a SAMPLE ACROSS ALL FAMILIES: sampled with at most half the population, it must still hold every
    family and every star row (``--break m7-sample-first`` takes the first rows in family order and must turn this red).
    Not vacuous: the world must have several families and at least one star row."""
    fams = cost_families(l0)
    total = sum(len(r) for _f, _k, r in fams)
    cap = max(total // 2, len(fams))
    path = Path(args.dbdir) / f'c7-cost-{os.getpid()}.sqlite'
    con, items, st = build_cost_db(l0, path, cap, seed=7)
    try:
        rnd = random.Random(7)
        sample = rnd.sample(items, min(300, len(items)))
        a = types_ns(m7_ops=min(200, len(items)), m7_reps=1, seed=1)
        base = min(m7_costs(con, items, a)['point_hit_us'] for _ in range(3))
        slept = min(m7_costs(con, items, a, inject=0.2)['point_hit_us'] for _ in range(2))
        timer_ok = (slept - base) * a.m7_ops / 1e6 >= 0.16            # 200 ms slept once per pass over a.m7_ops ops; min of several passes (robust to load)
        wbase = min(m7_costs(con, items, a)['write_mean_us'] for _ in range(3))
        wslept = min(m7_costs(con, items, a, inject_write=0.001)['write_mean_us'] for _ in range(2))
        write_ok = (wslept - wbase) >= 800.0                          # 1 ms slept inside every timed write
        bad = sum(1 for f, o, _, bm in sample if fetch_decode(con, f, o) != bm)      # after the writes: the replaced rows still decode
        miss_ok = fetch_decode(con, 10 ** 6, 10 ** 6) is None
    finally:
        con.close()
        try:
            path.unlink()
        except OSError:
            pass
    nonvac = len(fams) > 1 and st['population_star_rows'] > 0 and st['sample_rows'] < st['population_rows']
    sample_ok = st['sample_families'] == st['population_families'] and st['sample_star_rows'] == st['population_star_rows']
    fit_ok = _fit([1, 2, 3], [0, 1, 2]) == (0.0, 8 / 14) and _fit([1, 2, 3], [3, 2, 1]) == (2, 0.0) and _fit([1, 2, 3], [3, 5, 7]) == (1.0, 2.0)
    ok = bad == 0 and timer_ok and write_ok and miss_ok and len(sample) > 0 and nonvac and sample_ok and fit_ok
    out.row('c7_m7_instrument', pass_=ok, rows_checked=len(sample), rows_decoding_wrong=bad, injected_delay_seen=timer_ok,
            injected_write_delay_seen=write_ok, write_mean_us_plain=round(wbase, 1), write_mean_us_slept=round(wslept, 1),
            absent_key_returns_none=miss_ok, sample_covers_all_families=sample_ok, non_vacuous=nonvac,
            population_rows=st['population_rows'], sample_rows=st['sample_rows'], population_families=st['population_families'],
            sample_families=st['sample_families'], population_star_rows=st['population_star_rows'], sample_star_rows=st['sample_star_rows'],
            fits_never_negative=fit_ok, broken=sorted(BREAK))
    return ok


class types_ns:
    def __init__(self, **kw):
        self.__dict__.update(kw)


MEM = {      # bytes per stored tuple, by world. seed: the engine's replay peak; steady: the engine after it; lookup: what c1 / c2 add,
             # the working set of the heaviest SetEngine.lookup (every candidate is confirmed by a check). See estimate_memory.
    'jira': dict(tuples=3.12e6, seed=3.3 * 1024, steady=1.75 * 1024, lookup=5.3 * 1024),
    'confluence': dict(tuples=3.73e6, seed=3.1 * 1024, steady=1.5 * 1024, lookup=2.8 * 1024),
}
PEAKS_SEEN = (                  # (world, f, modes, stored tuples, peak RSS in MB): what the estimate must cover (c8)
    ('jira', 1.0, (), 3_080_000, 9648), ('confluence', 1.0, (), 3_672_056, 10214),               # tk314 3.1, Windows laptop, 2026-12-06, set engine alone
    ('jira', 0.1, (), 311_487, 1044), ('confluence', 0.1, (), 372_514, 1145),                    # the seed, Linux cloud container, 2026-12-23
    ('jira', 0.1, ('c2', 'c6', 'm5'), 311_487, 2126), ('confluence', 0.1, ('c2', 'c6', 'm5'), 372_514, 1496),        # the same, with c2
    ('jira', 0.1, ('c1',), 311_487, 2139), ('confluence', 0.1, ('c1',), 372_514, 1528),
)


def estimate_memory(world: str, f: float, tuples: int | None = None, modes=(), l0_bytes_per_tuple: float = 400.0,
                    users: int = 1000) -> dict:
    """The PEAK in GB = the larger of the engine's seed replay (which the probe cannot lower) and the measuring phase: engine
    steady state + L0 (a second copy with the object side) + the dearest mode of the run. c1 / c2 call ``SetEngine.lookup``, whose
    working set grows with the world and is dearer than everything else; c6 / c10 / m5 hold every user's pin before and after.
    Per-tuple costs: MEM, set at or above every peak in PEAKS_SEEN (c8 checks that they still are)."""
    k = MEM[world]
    n = tuples if tuples is not None else k['tuples'] * f
    gb = 2.0 ** 30
    l0 = n * l0_bytes_per_tuple / gb
    seed_peak, steady = n * k['seed'] / gb + 0.07, n * k['steady'] / gb + 0.07
    probe_steady = steady + l0 * (2 if set(modes) & OBJ_MODES else 1)
    extra = {}
    if set(modes) & {'c1', 'c2'}:
        extra['engine_lookup_gb'] = round(n * k['lookup'] / gb, 2)
    if set(modes) & {'c6', 'c10', 'm5'}:             # two bitmaps per user, at most 8 KB per 65,536 objects (1,000,000 tickets / 603,000 pages at f=1.0)
        blocks = int(f * (1_000_000 if world == 'jira' else 603_000)) // 65536 + 1
        extra['pins_before_after_gb'] = round(2 * (users + 1) * blocks * 8192 / gb, 2)
    if broken('memest-seed-only'):                   # c8 sabotage: the estimate that knew only the seed and the steady state
        extra = {}
    return dict(tuples=int(n), seed_peak_gb=round(seed_peak, 2), engine_steady_gb=round(steady, 2), l0_gb=round(l0, 2),
                probe_steady_gb=round(probe_steady, 2), **extra, expected_peak_gb=round(max(seed_peak, probe_steady + max(extra.values(), default=0.0)), 2),
                basis='per-tuple costs measured at f=0.1 (this probe) and f=1.0 (tk314, the engine alone); the c1 / c2 part at f=1.0 is extrapolated')


NE = 'NOT EVALUABLE: '
LIMIT = f'{MAX_WRITE_S:g} s (provisional limit)'
OPTION_RULES = {                # option -> the rules that read what it changes; any value but the parser's default makes them NOT EVALUABLE
    **dict.fromkeys(('profile', 'group_depth', 'seed', 'n_checks'), ('R1', 'R2', 'R3', 'R4', 'R5')),        # another world, or other subjects
    'reps': ('R1', 'R3', 'R4'), 'm4_objects': ('R5',),
    **dict.fromkeys(('m7_rows', 'm7_ops', 'm7_reps'), ('R1', 'R2', 'R3', 'R5')),
}
OPTIONS_JUDGED_ELSEWHERE = {'scale', 'users', 'world', 'subject_class', 'per_class', 'run', 'm5_users', 'm5_reeval_sample', 'm5_writes', 'm6_users', 'break_'}
OPTIONS_NOT_READ = {'help', 'c1_scope', 'oracle_sample', 'point_sample', 'min_free_gb', 'dbdir', 'out'}      # by no rule: c1's effort, paths, the floor
TIMED = {'R1': ('m7', 'm1'), 'R2': ('m7', 'm5'), 'R3': ('m7', 'm1', 'm5'), 'R4': ('m1',), 'R5': ('m7',)}       # the modes whose TIMES a rule reads
SQL = ' (SQLite, warm cache, no fsync; PostgreSQL not measured)'


def write_verdict(row: dict, limit: float = MAX_WRITE_S) -> str:
    """UNDER (even the high bound is under the limit) / OVER (even the low bound is over it) / STRADDLES / NO_TIME. An
    object-bound write has no low bound (the probe times the subject-bound lookup), so it is never OVER."""
    lo, hi = row.get('write_total_low_s'), row.get('write_total_high_s')
    if row.get('time_is_upper_bound'):
        lo = None
    if broken('rule-bound-as-exact'):              # c8 sabotage: an upper bound read as the time itself
        lo = hi
    if hi is None:
        return 'NO_TIME'
    if hi < limit:
        return 'UNDER'
    return 'OVER' if lo is not None and lo >= limit else 'STRADDLES'


def tri(pairs, limit: float) -> str:
    """Each (low, high) against the limit: OVER / UNDER when every one is, else MIXED (some differ, or one straddles)."""
    if all(lo > limit for lo, _ in pairs):
        return 'OVER'
    return 'UNDER' if all(hi < limit for _, hi in pairs) else 'MIXED'


def decide(R: dict, world: str, scale: float, users: int = 1000, per_class: int = 0, breaks=(), controls=None, options=None) -> dict:
    """THE decision rules, a pure function of what the run read (c8 calls it on hand-made inputs). Every rule says NOT EVALUABLE,
    and why, unless f is exactly 1.0, the world is the standard 1,000 users, no control of this run failed, no sabotage is on,
    and every mode, subject class and write it reads is there, unsampled. ``controls`` is {control: passed} of this run, ``options``
    the options given away from their defaults ({name: value}). A rule also refuses when an option it reads was changed
    (OPTION_RULES), when the machine was busy, or its load unknown, during a mode whose times it reads (TIMED, MAX_LOAD), and,
    where it judges a pin, when c6 did not run or a changed pin fell outside S_aff. A time enters as (low, high): a rule fires only when
    the bound that favours the other answer is past the limit too; otherwise it says NOT DECIDED."""
    top = [f'{T}#{r}' for T, r in TARGETS[world]]
    controls, options = controls or {}, options or {}
    failed = sorted(c for c, ok in controls.items() if not ok)
    base = None
    if scale != 1.0 and not broken('rule-f-ignored'):
        base = f'f={scale}, not 1.0'
    elif users != 1000:
        base = f'{users} users, not the 1,000 the rules are set for'
    elif breaks:
        base = f'sabotage installed: {sorted(breaks)}'
    elif failed:
        base = f'control failed in this run: {failed}'

    def lookups(tgt, label, need_m3=True):
        """[(low, high)] of M1 (+ predicted M3) per subject of a class, or the reason it cannot be had."""
        m1, m3 = R['m1'].get((tgt, label)), R['m3'].get((tgt, label), {})
        if per_class:
            return 'only part of each subject class was run (--per-class)'
        if not m1:
            return f'm1 not read for {tgt}, {label} subjects'
        if not need_m3:
            return [(t, t) for t in m1.values()]
        if any(not m3.get(u) for u in m1):
            return f'm3 with m7 costs not read for {tgt}, {label} subjects'
        return [(t + m3[u]['pred_fetch_low_s'], t + m3[u]['pred_fetch_high_s']) for u, t in m1.items()]
    out: dict = {}

    def unfit(name):
        """Why this run's conditions rule the verdict out: a changed option, or a machine too busy to time on."""
        for o, v in options.items():
            if name in OPTION_RULES.get(o, ()) and not broken('rule-options-ignored'):
                return f'--{o.replace("_", "-")} {v} is not the default this rule is set for'
        for m in TIMED[name]:
            if m not in R['load']:
                continue                               # the mode did not run: the rule itself says so
            ld = R['load'][m]
            if broken('rule-load-ignored'):
                continue
            if ld['max'] is None:
                return f'the machine load during {m} is unknown on this platform'
            if ld['max'] > MAX_LOAD or (ld['cpus'] or 0) < 2:
                return f'busy machine during {m}: load {ld["max"]} on {ld["cpus"]} CPUs (provisional threshold {MAX_LOAD}, at least 2 CPUs)'
        return None

    def rule(name, fn):
        why = base or unfit(name)
        out[name] = NE + why if why else fn()

    def pin_unsound(rows):
        if broken('rule-containment-ignored'):         # c8 sabotage: a pin judged on an affected set nobody checked
            return None
        if 'c6' not in controls:
            return 'c6 (every changed pin is inside S_aff) did not run in this process'
        out_ = sorted(k for k, v in rows.items() if not v.get('containment_ok'))
        return f'S_aff missed a changed pin on {", ".join(out_)}: its cost is not the real one' if out_ else None

    def r1():
        got = [lookups(t, c) for t in top for c in ('typical', 'heavy')]
        why = [g for g in got if isinstance(g, str)]
        if broken('rule-missing-ignored'):             # c8 sabotage: judge on whatever classes happen to be there
            got, why = [g for g in got if not isinstance(g, str)], []
        if why:
            return NE + why[0]
        pairs = [p for g in got for p in g]
        if all(hi < 0.25 for _, hi in pairs):
            return 'MET' + SQL
        return 'NOT MET' if any(lo >= 0.25 for lo, _ in pairs) else 'NOT DECIDED: 0.25 s lies between the low and the high fetch prediction'

    def sampled(rows):
        return not broken('rule-sampled-ignored') and any(v.get('pin_population_sampled') or v.get('reeval_sampled') for v in rows)

    def r2():
        m5, m6 = R['m5'], R['m6']
        missing = [w for w in ROUTINE[world] if not any(k.startswith(w) for k in m5)]
        if broken('rule-missing-ignored') and m5:
            missing = []
        if missing or not m6:
            return NE + ('m5 not read for ' + ', '.join(missing) if missing else 'm6 not read')
        if sampled(m5.values()) or (m6.get('sampled') and not broken('rule-sampled-ignored')):
            return NE + 'the pin figures come from a SAMPLE (--m5-users / --m5-reeval-sample / --m6-users); rerun with 0 = all'
        if pin_unsound(m5):
            return NE + pin_unsound(m5)
        if m6['pin_bytes_run_optimized'] >= 4e9:
            return 'NOT AFFORDABLE: M6 is over 4 GB'
        vs = {k: write_verdict(v) for k, v in m5.items()}
        by = {x: sorted(k for k, y in vs.items() if y == x) for x in ('NO_TIME', 'OVER', 'STRADDLES')}
        if by['NO_TIME']:
            return NE + 'm7 did not run before m5 in this process, so the storage reads and writes are not priced'
        if by['OVER']:
            return 'NOT AFFORDABLE: ' + ', '.join(by['OVER']) + f' over {LIMIT} even at the low bound'
        if by['STRADDLES']:
            return 'NOT DECIDED: ' + ', '.join(by['STRADDLES']) + f' over {LIMIT} only at an UPPER BOUND (an object-bound write is timed subject-bound here)'
        return f'AFFORDABLE: every routine write under {LIMIT}' + SQL

    def r3():
        if world != 'confluence':
            return NE + 'the kill number is Confluence\'s'
        look = lookups('page#can_view', 'typical')
        if isinstance(look, str):
            return NE + look
        wr = next((v for k, v in R['m5'].items() if k.startswith('restrict_largest_subtree_root')), None)
        if wr is None or not R['m6']:
            return NE + ('m5 not read for restrict_largest_subtree_root' if wr is None else 'm6 not read')
        if sampled([wr]) or (R['m6'].get('sampled') and not broken('rule-sampled-ignored')):
            return NE + 'the pin figures come from a SAMPLE'
        if pin_unsound({'restrict_largest_subtree_root': wr}):
            return NE + pin_unsound({'restrict_largest_subtree_root': wr})
        slow, v = tri(look, 0.5), write_verdict(wr)
        if v == 'NO_TIME':
            return NE + 'm7 did not run before m5 in this process'
        over = f'the write is over {LIMIT}'
        if R['m6']['pin_bytes_run_optimized'] >= 4e9:
            v, over = 'OVER', 'the pin is over 4 GB'    # it fails affordability by size, whatever the write takes
        if slow == 'UNDER':
            return 'not triggered: every typical lookup under 0.5 s' + SQL
        if v == 'UNDER':
            return f'not triggered: the pin write is under {LIMIT}' + SQL
        if slow == 'OVER' and v == 'OVER':
            return f'KILL: typical lookups over 0.5 s, and {over}'
        return 'NOT DECIDED: ' + ('typical lookups over 0.5 s' if slow == 'OVER' else 'typical lookups on both sides of 0.5 s') + (
            f'; {over}' if v == 'OVER' else f'; the write is over {LIMIT} only at an UPPER BOUND (object-bound evaluation not measured)')

    def r4():
        if world != 'jira':
            return NE + 'a Jira rule'
        look = lookups('ticket#can_view', 'heavy', need_m3=False)
        if isinstance(look, str):
            return NE + look
        return {'OVER': 'KILL', 'UNDER': 'not triggered', 'MIXED': 'NOT DECIDED: heavy users on both sides of 0.5 s'}[tri(look, 0.5)]

    def r5():
        rows = R['m4'].get(top[0], [])
        if per_class or not {'typical', 'heavy'} <= {x['subject_class'] for x in rows}:
            return NE + 'm4 not read for every typical and heavy subject'
        if any(x.get('pred_check_ms_high') is None for x in rows):
            return NE + 'm7 did not run before m4 in this process'
        if all(x['pred_check_ms_high'] <= 2.0 for x in rows):
            return 'not triggered' + SQL
        return 'ADJUST' if any(x['pred_check_ms_low'] > 2.0 for x in rows) else 'NOT DECIDED: 2 ms lies between the low and the high prediction'
    for name, fn in (('R1', r1), ('R2', r2), ('R3', r3), ('R4', r4), ('R5', r5)):
        rule(name, fn)
    return out


def _standard_run(world: str) -> dict:
    """A hand-made complete f=1.0 run on which every rule can speak: fast lookups, cheap writes, a small pin (for c8)."""
    top = [f'{T}#{r}' for T, r in TARGETS[world]]

    def fetch(lo, hi):
        return dict(pred_fetch_low_s=lo, pred_fetch_high_s=hi)
    R: dict = dict(m1={}, m3={}, m4={}, m5={}, m6=dict(pin_bytes_run_optimized=1e8, sampled=False), m7=dict(x=1),
                   load={m: dict(start=0.9, end=1.0, max=1.0, cpus=4) for m in ('m7', 'm1', 'm3', 'm4', 'm5', 'm6')})
    for t in top:
        for c in ('typical', 'heavy'):
            R['m1'][(t, c)] = {'u1': 0.01, 'u2': 0.02}
            R['m3'][(t, c)] = {'u1': fetch(0.01, 0.05), 'u2': fetch(0.02, 0.06)}
    for w, side in ROUTINE[world].items():
        R['m5'][w + '(n tuples)'] = dict(write_total_low_s=None if side == 'object' else 0.5, write_total_high_s=1.0, pin_population_sampled=False, reeval_sampled=False,
                                          time_is_upper_bound=side == 'object', containment_ok=True)
    R['m4'][top[0]] = [dict(subject_class=c, pred_check_ms_low=0.1, pred_check_ms_high=0.5) for c in ('ghost', 'typical', 'heavy')]
    return R


def run_c8(out: Out) -> bool:
    """c8: the decision rules (``decide``) and the memory fit check on hand-made inputs. A complete fast run speaks on every rule;
    then ONE thing is changed per case and the rule that reads it must change with it: over / under / straddling a limit, a
    missing mode, class or write, a sample, f = 0.3 and 2.0, a failed control. Both directions are there: each rule is seen to
    fire, and to refuse. The memory estimate must cover every peak actually seen (PEAKS_SEEN) and not by more than half.
    ``--break rule-*``, ``memfit-ignored`` and ``memest-seed-only`` each turn it red."""
    cases: list = []

    def case(label, rule, expected, world='confluence', change=None, **kw):
        R = _standard_run(world)
        if change:
            change(R)
        got = decide(R, world, kw.pop('scale', 1.0), **{'controls': {'c6': True}, **kw})[rule]
        cases.append((f'{rule} {label}', got.split(':')[0].split(' (')[0], expected))
        # a verdict that weighed a write against the 5 s limit calls the limit provisional in its own words
        weighed = rule in ('R2', 'R3') and expected != 'NOT EVALUABLE' and not any(x in got for x in ('4 GB', 'every typical lookup under'))
        if weighed:
            cases.append((f'{rule} {label}: says provisional', 'provisional' in got, True))

    def look(lo, hi, label='typical', which=('u1', 'u2'), tgt='page#can_view'):
        def f(R):
            for u in which:
                R['m1'][(tgt, label)][u] = 0.0
                R['m3'][(tgt, label)][u] = dict(pred_fetch_low_s=lo, pred_fetch_high_s=hi)
        return f

    def write(prefix, lo, hi, **more):
        def f(R):
            for k, v in R['m5'].items():
                if k.startswith(prefix):
                    v.update(write_total_low_s=lo, write_total_high_s=hi, **more)
        return f

    def drop(mode, key=None):
        def f(R):
            if key is None:
                R[mode] = {}
            else:
                for k in [k for k in R[mode] if key in (k if isinstance(k, tuple) else (k.split('(')[0],))]:
                    del R[mode][k]
        return f

    def both(*fs):
        return lambda R: [f(R) for f in fs]
    root, slow = 'restrict_largest_subtree_root', look(0.6, 0.9)
    ne = 'NOT EVALUABLE'
    for w in ('confluence', 'jira'):
        case(f'fast {w}', 'R1', 'MET', w)
        case(f'cheap {w}', 'R2', 'AFFORDABLE', w)
        case(f'cheap {w}', 'R5', 'not triggered', w)
        for f_ in (0.1, 0.3, 2.0):
            for rule in ('R1', 'R2', 'R3', 'R4', 'R5'):
                case(f'f={f_} {w}', rule, ne, w, scale=f_)
        for rule in ('R1', 'R2', 'R5'):
            case(f'control failed {w}', rule, ne, w, controls={'c1': False, 'c6': True})
            case(f'sabotage installed {w}', rule, ne, w, breaks=('x',))
            case(f'500 users {w}', rule, ne, w, users=500)
    case('one heavy over', 'R1', 'NOT MET', change=look(0.3, 0.4, 'heavy', ('u2',)))
    case('straddles', 'R1', 'NOT DECIDED', change=look(0.2, 0.4))
    case('no heavy', 'R1', ne, change=drop('m1', 'heavy'))
    case('no m3', 'R1', ne, change=drop('m3'))
    case('no m7', 'R1', ne, change=lambda R: R['m3'][('page#can_view', 'typical')].update(u1={}))
    case('part of a class', 'R1', ne, per_class=1)
    case('subject-bound over', 'R2', 'NOT AFFORDABLE', change=write('add_user_to_leaf_group', 9.0, 9.5))
    case('subject-bound straddles', 'R2', 'NOT DECIDED', change=write('add_user_to_leaf_group', 4.0, 6.0))
    case('object-bound over', 'R2', 'NOT DECIDED', change=write(root, None, 9.0))
    case('object over + subject over', 'R2', 'NOT AFFORDABLE', change=both(write(root, None, 9.0), write('add_user_to_top_group', 9.0, 9.0)))
    case('M6 over', 'R2', 'NOT AFFORDABLE', change=lambda R: R['m6'].update(pin_bytes_run_optimized=5e9))
    case('sampled pins', 'R2', ne, change=write(root, None, 1.0, pin_population_sampled=True))
    case('sampled re-evaluation', 'R2', ne, change=write(root, None, 1.0, reeval_sampled=True))
    case('sampled m6', 'R2', ne, change=lambda R: R['m6'].update(sampled=True))
    case('a routine write not run', 'R2', ne, change=drop('m5', root))
    case('no m6', 'R2', ne, change=drop('m6'))
    case('no m7', 'R2', ne, change=write(root, None, None))
    case('fast', 'R3', 'not triggered')
    case('slow, write under', 'R3', 'not triggered', change=slow)
    exact = dict(time_is_upper_bound=False)          # no such write today: "restrict root" is object-bound; the rule must still be able to fire
    case('slow, write over exact', 'R3', 'KILL', change=both(slow, write(root, 9.0, 9.0, **exact)))
    case('slow, object-bound write with a stray low bound', 'R3', 'NOT DECIDED', change=both(slow, write(root, 9.0, 9.0)))
    case('object-bound write with a stray low bound', 'R2', 'NOT DECIDED', change=write(root, 9.0, 9.0))
    case('a changed pin outside S_aff', 'R2', ne, change=write('add_user_to_leaf_group', 0.5, 1.0, containment_ok=False))
    case('c6 not run', 'R2', ne, controls={'c5': True})
    case('slow, write over exact, c6 not run', 'R3', ne, change=both(slow, write(root, 9.0, 9.0, **exact)), controls={})
    case('slow, a changed pin outside S_aff', 'R3', ne, change=both(slow, write(root, 9.0, 9.0, containment_ok=False, **exact)))
    speaks = {'confluence': {'R1': 'MET', 'R2': 'AFFORDABLE', 'R3': 'not triggered', 'R5': 'not triggered'}, 'jira': {'R4': 'not triggered'}}
    for w, by_rule in speaks.items():
        for rule, normal in by_rule.items():
            for o, rules_ in OPTION_RULES.items():
                case(f'--{o} changed', rule, ne if rule in rules_ else normal, w, options={o: 'x'})
            for m in ('m7', 'm1', 'm5', 'm6'):
                for what, ld, bad_ in (('busy', dict(max=1.6, cpus=4), True), ('unknown load', dict(max=None, cpus=4), True), ('one CPU', dict(max=1.0, cpus=1), True),
                                       ('at the threshold', dict(max=1.5, cpus=4), False)):
                    case(f'{what} in {m}', rule, ne if bad_ and m in TIMED[rule] else normal, w, lambda R, m=m, ld=ld: R['load'][m].update(ld))
    opts = {x.dest for x in make_parser()._actions}
    cases.append(('every option is judged or declared not read', sorted(opts ^ (set(OPTION_RULES) | OPTIONS_JUDGED_ELSEWHERE | OPTIONS_NOT_READ)), []))
    case('slow, write over as a bound', 'R3', 'NOT DECIDED', change=both(slow, write(root, None, 9.0)))
    case('one typical slow, write over exact', 'R3', 'NOT DECIDED', change=both(look(0.6, 0.9, which=('u1',)), write(root, 9.0, 9.0, **exact)))
    case('slow, pin over 4 GB', 'R3', 'KILL', change=both(slow, lambda R: R['m6'].update(pin_bytes_run_optimized=5e9)))
    case('slow, sampled', 'R3', ne, change=both(slow, write(root, 9.0, 9.0, pin_population_sampled=True, **exact)))
    case('slow, no m5', 'R3', ne, change=both(slow, drop('m5')))
    case('no m1', 'R3', ne, change=drop('m1'))
    case('on jira', 'R3', ne, 'jira')
    case('fast', 'R4', 'not triggered', 'jira')
    case('heavy slow', 'R4', 'KILL', 'jira', lambda R: R['m1'][('ticket#can_view', 'heavy')].update(u1=0.7, u2=0.6))
    case('one heavy slow', 'R4', 'NOT DECIDED', 'jira', lambda R: R['m1'][('ticket#can_view', 'heavy')].update(u1=0.7))
    case('no m1', 'R4', ne, 'jira', drop('m1'))
    case('over', 'R5', 'ADJUST', change=lambda R: R['m4']['page#can_view'][1].update(pred_check_ms_low=3.0, pred_check_ms_high=4.0))
    case('straddles', 'R5', 'NOT DECIDED', change=lambda R: R['m4']['page#can_view'][1].update(pred_check_ms_high=4.0))
    case('no m4', 'R5', ne, change=drop('m4'))
    case('no m7', 'R5', ne, change=lambda R: R['m4']['page#can_view'][1].update(pred_check_ms_high=None))
    # written out again from design 6.3, NOT read from ROUTINE: one subject and many objects = subject-bound, everything else object-bound
    for name, side in dict(add_issue='object', set_security_level='object', add_project_role_member='subject', restrict_leaf_page='object',
                           restrict_largest_subtree_root='object', remove_space_role_group='object', add_user_to_top_group='subject',
                           add_user_to_leaf_group='subject').items():
        cases.append((f'design_side {name}', design_side(name + '(x)'), side))
    cases.append(('design_side of an unknown write', design_side('zzz'), 'object'))
    for label, free, est, floor, stops in (('fit: 7 free, 5 est + 3 floor', 7.0, 5.0, 3.0, True), ('fit: 9 free, 5 est + 3 floor', 9.0, 5.0, 3.0, False),
                                           ('fit: 7 free, 5 est, floor off', 7.0, 5.0, 0.0, False), ('fit: 4 free, 5 est, floor off', 4.0, 5.0, 0.0, True)):
        try:
            MemGuard(floor).check_fit('c8', est, free=free)
            stopped = False
        except MemoryFloorStop:
            stopped = True
        cases.append((label, stopped, stops))
    for w, f_, modes, n, mb in PEAKS_SEEN:
        est = estimate_memory(w, f_, n, modes)['expected_peak_gb']
        cases.append((f'estimate covers the peak seen: {w} f={f_} {",".join(modes) or "seed"}', 'covers' if est >= mb / 1024 else f'{est} GB', 'covers'))
        cases.append((f'... and is not over it by half: {w} f={f_} {",".join(modes) or "seed"}', est <= 1.5 * mb / 1024, True))
    bad = [dict(case=c, got=g, expected=e) for c, g, e in cases if g != e]
    out.row('c8_rules_and_fit', pass_=not bad, cases=len(cases), failing_n=len(bad), failing=bad, broken=sorted(BREAK))
    return not bad


def run_c9(out: Out) -> bool:
    """c9: the memory watcher, driven by a fake free-memory reading (5 GB, then 2 GB) against a 3 GB floor. In the SEED phase and
    again AFTER it: the main thread, busy in a loop that never checks memory itself, is interrupted; one row is written; the
    process is not killed because the main thread unwound. A third watcher whose main thread never unwinds must reach the hard
    exit (injected). With 5 GB throughout it must not trip."""
    res = {}

    def drive(after_seed: bool, low: float, unwind: bool = True):
        t0 = time.monotonic()
        rows, exits = [], []
        w = MemWatch(MemGuard(3.0), lambda f, phase: rows.append((f, phase)), poll_s=0.01, grace_s=0.3,
                     free=lambda: 5.0 if time.monotonic() - t0 < 0.1 else low, hard_exit=exits.append)
        interrupted = False
        try:
            w.start()
            w.phase = 'during_seed'
            if after_seed:
                w.seed_done()
            while time.monotonic() - t0 < 0.6:
                time.sleep(0.005)
        except KeyboardInterrupt:
            interrupted = True
            if unwind:
                w.done.set()
        w.join(1.0)
        w.stop()
        return dict(interrupted=interrupted, rows=rows, hard_exit=exits)
    res['during_seed'] = drive(False, 2.0)
    res['after_seed'] = drive(True, 2.0)
    res['never_unwinds'] = drive(True, 2.0, unwind=False)
    res['enough_memory'] = drive(True, 5.0)
    exp = dict(during_seed=dict(interrupted=True, rows=[(2.0, 'during_seed')], hard_exit=[]),
               after_seed=dict(interrupted=True, rows=[(2.0, 'after_seed')], hard_exit=[]),
               never_unwinds=dict(interrupted=True, rows=[(2.0, 'after_seed')], hard_exit=[3]),
               enough_memory=dict(interrupted=False, rows=[], hard_exit=[]))
    # and in THIS process: the fit was checked before the seed, and the real watcher is alive and polling
    res['this_run'] = dict(fit_checked=GUARD.fit_checks > 0, watcher_alive=bool(WATCH) and WATCH[0].is_alive() and WATCH[0].polls > 0)
    exp['this_run'] = dict(fit_checked=True, watcher_alive=True)
    ok = res == exp
    out.row('c9_memory_watch', pass_=ok, wrong=[k for k in exp if res[k] != exp[k]], got=res, broken=sorted(BREAK))
    return ok


def _c10_by_hand(args) -> list:
    """u0 and u1 are in g0 and each views d1; the write lets g0 view d0. S_aff = {u0, u1}. With ONE cost at 1 s and the rest free:
      point gets: finding S_aff reads g0's member row before and after = 2; the old pins 2; each re-evaluation finds u0's member row,
                  u0's viewer row and g0's viewer row = 3, so 6; the L0 rows 5: total 15. Its low bound: a range scan is free here,
                  so 2 + 5 = 7
      row writes: L0 5 + one container for each of the two pins = 7 (both bounds).    commit: 1 (high bound only)
    An object-bound write has the same high figures and NO low bound. Returns what is wrong."""
    from zanzibar.schema.parser import _parse_schema_ast_checked
    ast, _ = _parse_schema_ast_checked('model\n  schema 1.1\ntype user\ntype group\n  relations\n    define member: [user]\n'
                                       'type doc\n  relations\n    define viewer: [user, group#member]\n    define can_view: viewer\n')
    l0 = L0()
    l0.obj = {}
    for raw in (('...', 'user', 'u0', 'member', 'group', 'g0'), ('...', 'user', 'u1', 'member', 'group', 'g0'), ('...', 'user', 'u2', 'viewer', 'doc', 'd0'),
                ('...', 'user', 'u0', 'viewer', 'doc', 'd1'), ('...', 'user', 'u1', 'viewer', 'doc', 'd1')):
        assert l0_apply(l0, 'add', raw)
    w = types_ns(world='synthetic', index=types_ns(users=['u0', 'u1', 'u2']))
    names = {'subject': 'add_user_to_leaf_group(by hand)', 'object': 'restrict_leaf_page(by hand)'}
    ops = [('add', ('member', 'group', 'g0', 'viewer', 'doc', 'd0'))]
    zero = dict.fromkeys(('point_hit_us', 'point_miss_us', 'deser_a_us', 'deser_b_us_per_byte', 'range_fixed_us', 'range_row_us',
                          'write_fixed_us', 'write_per_byte_us', 'commit_us'), 0.0)
    saved, bad = dict(COSTS), []
    try:
        for cost, low, high in (('point_hit_us', 7, 15), ('write_fixed_us', 7, 7), ('commit_us', 0, 1)):
            for side, name in names.items():
                COSTS.clear()
                COSTS.update(zero, **{cost: 1e6})
                x = m5_measure(w, l0, ast, {}, args, 0, 0, writes=[(name, ops, '')], target=('doc', 'can_view'))[0]
                lo, hi = x['write_total_low_s'], x['write_total_high_s']
                got = (None if lo is None else round(lo - x['write_in_memory_s']), round(hi - x['write_in_memory_s']))
                want = (low if side == 'subject' else None, high)
                if got != want or x['s_aff_total'] != 2:
                    bad.append(dict(cost=cost, side=side, got_low_high=got, expected=want, s_aff=x['s_aff_total']))
    finally:
        COSTS.clear()
        COSTS.update(saved)
    return bad


def run_c10(w, l0: L0, ast, plans, out: Out, args) -> bool:
    """c10: M5's price and M5's sample. (a) Priced with point gets at 1 s, and separately row writes at 1 s, and everything
    else free, the storage part of a write IS a count. The one-subject write (a user into a role / a leaf group: 1 tuple, S_aff 1):
    5 row writes for L0 (design 6.2) + 1 per pin container changed = the write price; the read price is at least the rows the evaluator
    itself counted (``row_reads``, not the Track) plus the 5 L0 rows and the old pin. (b) Half the users sampled: the scaled
    count of changed pins is within 35% of the count over all users, on the write that changes the most. (c) A synthetic
    write whose every price is derived by hand (``_c10_by_hand``)."""
    one = 'add_project_role_member' if w.world == 'jira' else 'add_user_to_leaf_group'
    zero = dict.fromkeys(('point_hit_us', 'point_miss_us', 'deser_a_us', 'deser_b_us_per_byte', 'range_fixed_us', 'range_row_us',
                          'write_fixed_us', 'write_per_byte_us', 'commit_us'), 0.0)
    saved = dict(COSTS)
    T_r = TARGETS[w.world][0]
    try:
        COSTS.clear()
        COSTS.update(zero, write_fixed_us=1e6)
        rw = m5_measure(w, l0, ast, plans, args, 0, 0, only=[one])[0]
        COSTS.update(zero, point_hit_us=1e6)
        rr = m5_measure(w, l0, ast, plans, args, 0, 0, only=[one])[0]
        COSTS.clear()
        full = m5_measure(w, l0, ast, plans, args, 0, 1)
        half = m5_measure(w, l0, ast, plans, args, len(w.index.users) // 2, 1)
    finally:
        COSTS.clear()
        COSTS.update(saved)
    writes = round(rw['write_total_high_s'] - rw['write_in_memory_s'], 2)
    reads = round(rr['write_total_high_s'] - rr['write_in_memory_s'], 2)
    exp_writes = 5 + rw['containers_roaring_check']             # one row per changed container (roaring's own count): 1 below 65,536 objects, up to 16 at f=1.0
    u = next(o for o in rr['ops'])[len('add user:'):].split(' ')[0]
    exp_reads = evaluate(l0, ast, plans, [T_r], 'user', u).row_reads + 5 + 1
    f = max(full, key=lambda x: x['s_aff_changed_observed'])
    h = next(x for x in half if x['write'] == f['write'])
    est_ok = abs(h['s_aff_changed_est_all_users'] - f['s_aff_changed_observed']) <= 0.35 * f['s_aff_changed_observed']
    label_ok = h['pin_population_sampled'] and h['pin_population'].startswith('SAMPLE') and not f['pin_population_sampled']
    ok = writes == exp_writes and reads >= exp_reads and rw['s_aff_total'] == 1 and est_ok and label_ok
    hand_bad = _c10_by_hand(args)
    ok = ok and not hand_bad
    out.row('c10_m5_price_and_sample', pass_=ok, write=one, storage_writes=writes, expected_writes=exp_writes, storage_reads=reads, expected_reads_at_least=exp_reads,
            sampled_write=f['write'], changed_all_users=f['s_aff_changed_observed'], changed_in_half_sample=h['s_aff_changed_observed'],
            changed_estimated=h['s_aff_changed_est_all_users'], sample_labelled=label_ok, by_hand_wrong=hand_bad, broken=sorted(BREAK))
    return ok


def emit_rules(out: Out, args, controls) -> None:
    """The ``decision_rules`` row: what each rule reads, the values THIS run produced, and ``decide``'s verdict."""
    R = RESULTS
    v = decide(R, args.world, args.scale, args.users, args.per_class, BREAK, controls, changed_options(args))
    lim = f'{MAX_WRITE_S} s (the coordinator\'s PROVISIONAL limit, 2026-12-23)'

    def lk(classes):
        return {f'{t}/{c}/{u}': dict(m1_s=x, **{k: (R['m3'].get((t, c), {}).get(u) or {}).get(k) for k in ('pred_fetch_low_s', 'pred_fetch_high_s')})
                for (t, c), d in R['m1'].items() if c in classes for u, x in d.items()}
    keys = ('write_in_memory_s', 'write_total_low_s', 'write_total_high_s', 'design_side', 'time_is_upper_bound', 'reeval_basis', 'pin_population',
            'containers_rewritten', 'containers_rewritten_est_all_users', 's_aff_total', 'containment_ok')
    rules = [
        dict(rule='R1 unpinned is enough for a world', verdict=v['R1'], values=lk(('typical', 'heavy')),
             reads='M1 + predicted M3 fetch < 0.25 s for every typical and heavy subject at f=1.0'),
        dict(rule='R2 a pin is affordable', verdict=v['R2'], values={k: {x: r[x] for x in keys} for k, r in R['m5'].items()}, m6=dict(R['m6']),
             reads=f'every routine write, re-evaluation and predicted storage reads and writes included, under {lim}, AND M6 (run-optimized) under 4 GB. An object-bound '
                   'write has only an upper bound here. The old "under about 20,000 containers" is RETIRED (it cannot fire)'),
        dict(rule='R3 THE KILL NUMBER', verdict=v['R3'], values=lk(('typical',)) if args.world == 'confluence' else {},
             reads=f'confluence f=1.0, typical, page#can_view: M1 + predicted M3 > 0.5 s AND the pin unaffordable on restrict_largest_subtree_root (over {lim}, or M6 over 4 GB)'),
        dict(rule='R4 softer kill (jira heavy user)', verdict=v['R4'], reads='M1 of ticket#can_view for the heavy users at f=1.0 above 0.5 s'),
        dict(rule='R5 check cone (an adjustment, not a kill)', verdict=v['R5'], reads='predicted check time over the rows one check asks for, above 2 ms: pin the userset layer by default',
             values={x['subject']: (x.get('pred_check_ms_low'), x.get('pred_check_ms_high')) for xs in R['m4'].values() for x in xs})]
    out.row('decision_rules', verdicts=v, rules=rules, load=R['load'], options_changed=changed_options(args), controls=controls, note='verdicts are given only at f=1.0 with everything a rule reads; no timing from a busy machine is a result')


def run_m6(l0, ast, plans, subjects_all, out: Out, args, n_population: int | None = None) -> None:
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
    pop = n_population or n
    sampled = n < pop
    scale = pop / n if n else 1.0
    population = f'SAMPLE: {n} of {pop} users (seeded random), bytes x{scale:.3f}' if sampled else f'ALL {pop} users'
    RESULTS['m6'].update(pin_bytes_whole=round(tot_whole * scale), pin_bytes_run_optimized=round(tot_ro * scale), sampled=sampled, pin_population=population)
    out.row('m6', target=f'{T_r[0]}#{T_r[1]}', subjects=n, pin_population=population, pin_population_sampled=sampled,
            pin_bytes_whole=tot_whole, pin_bytes_run_optimized=tot_ro, pin_bytes_whole_est_all_users=round(tot_whole * scale),
            pin_bytes_run_optimized_est_all_users=round(tot_ro * scale), pin_bits=tot_bits, rss_mb=round(cur_rss_mb(), 1))


# ---------------------------------------------------------------------------

def make_parser() -> argparse.ArgumentParser:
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
    p.add_argument('--m5-reeval-sample', type=int, default=0, dest='m5_reeval_sample',
                   help='time the re-evaluation of this many random members of S_aff and extrapolate the mean; no verdict is given from a sample (0 = ALL of S_aff)')
    p.add_argument('--m5-writes', default='', dest='m5_writes', help='comma list of write-name prefixes (default: every routine write)')
    p.add_argument('--m6-users', type=int, default=0, dest='m6_users', help='0 = every user')
    p.add_argument('--m7-rows', type=int, default=200_000, dest='m7_rows', help='L0 rows loaded into the SQLite cost table')
    p.add_argument('--m7-ops', type=int, default=20_000, dest='m7_ops', help='point gets timed per pass')
    p.add_argument('--m7-reps', type=int, default=3, dest='m7_reps')
    p.add_argument('--min-free-gb', type=float, default=1.0, dest='min_free_gb',
                   help='stop cleanly (exit 3, a row says where) when free physical memory falls under this many GB, or before the seed when estimate + floor does not fit; 0 = only the estimate must fit')
    p.add_argument('--break', default='', dest='break_', help='comma list of instrument sabotages (a control must then go red): '
                   + ','.join(BREAKS))
    p.add_argument('--dbdir', default=str(ROOT / '.scratch' / 'tk332' / 'probe-db'))
    p.add_argument('--out', required=True, help='jsonl path (appended)')
    return p


def changed_options(a) -> dict:
    """The options some rule reads that were given away from the parser's default."""
    p = make_parser()
    return {o: getattr(a, o) for o in OPTION_RULES if getattr(a, o) != p.get_default(o)}


def main(argv=None) -> int:
    p = make_parser()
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
        est0 = estimate_memory(a.world, a.scale, modes=runs, users=a.users)
        print('[memory_estimate_before_seed] ' + json.dumps(est0) + f' free_gb={free_gb()} floor_gb={a.min_free_gb}', flush=True)
        if not broken('memfit-not-called'):
            GUARD.check_fit('before_seed_fit', est0['expected_peak_gb'])      # estimate + floor against free memory, BEFORE the world is built
        w = gen.make_world(a.world, a.scale, seed=a.seed, profile=a.profile, group_depth=a.group_depth, n_users=a.users)
        GUARD.check('before_seed')

        def stopped_row(f, phase):
            Out(Path(a.out), dict(world=a.world, scale=a.scale)).row(
                'stopped_memory_floor', phase=phase, free_gb=round(f, 2), floor_gb=a.min_free_gb, estimate_gb=est0['expected_peak_gb'],
                peak_rss_mb=round(rss_mb('peak') or 0, 1), rss_mb=round(cur_rss_mb(), 1), clean=True,
                message='free memory fell under the floor; the watcher thread wrote this row and interrupted the main thread')
        watch = MemWatch(GUARD, stopped_row)
        WATCH.append(watch)
        watch.phase = 'during_seed'
        if not broken('memwatch-not-started'):
            watch.start()
        eng, sess, _rs, _proc, info = build_cell(w, 'set', dbdir, q, q, gen.schema_text(a.world))
        watch.seed_done()
        seed_peak_mb = rss_mb('peak') or 0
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
        rss0 = cur_rss_mb()
        l0 = L0.from_engine(eng, with_obj=bool(runs & OBJ_MODES))
        check_supported(ast, l0)
        l0_bpt = ((cur_rss_mb() - rss0) * 2 ** 20) / max(1, l0.tuples)
        out.row('l0_built', build_note='not a result', stored_tuples=l0.tuples,
                ordinals={t: len(n) for t, n in l0.ords.names.items()},
                subj_row_maps=sum(len(f) for f in l0.subj.values()), rss_mb=round(cur_rss_mb(), 1),
                peak_rss_mb=round(rss_mb('peak') or 0, 1), free_gb=free_gb(), with_obj_side=l0.obj is not None,
                engine_rss_mb=round(rss0, 1), seed_peak_rss_mb=round(seed_peak_mb, 1),
                l0_bytes_per_tuple_rss_delta=round(l0_bpt, 1), subjects=len(subjects), engine_tuples=info['tuples'],
                memory_estimate=estimate_memory(a.world, a.scale, info['tuples'], runs, max(l0_bpt, 1.0), a.users),
                min_free_gb_floor=a.min_free_gb, seed_min_free_gb=WATCH[0].min_free if WATCH else None, seed_watch_polls=WATCH[0].polls if WATCH else None)
        plans: dict = {}
        verdicts = {}
        def m6_run():
            users = list(w.index.users)
            keep = set(users) if a.m6_users <= 0 or a.m6_users >= len(users) else set(random.Random(a.seed + 13).sample(users, a.m6_users))
            run_m6(l0, ast, plans, [u for u in users if u in keep], out, a, len(users))
        steps = {                                     # in this order: m7 before every mode its costs price
            'c1': lambda: run_c1(eng, sess, l0, ast, plans, subjects, out, a), 'c2': lambda: run_c2(eng, l0, ast, plans, subjects, out, a),
            'c3': lambda: run_c3(l0, ast, plans, subjects, out, a), 'c4': lambda: run_c4(out),
            'c5': lambda: run_c5(l0, ast, plans, subjects, out, a), 'c6': lambda: run_c6(w, l0, ast, plans, out, a),
            'c7': lambda: run_c7(l0, out, a), 'c8': lambda: run_c8(out), 'c9': lambda: run_c9(out),
            'c10': lambda: run_c10(w, l0, ast, plans, out, a), 'm7': lambda: run_m7(l0, out, a),
            'm1': lambda: run_m1(l0, ast, plans, subjects, out, a), 'm2': lambda: run_m2(l0, out, a),
            'm3': lambda: run_m3(l0, ast, plans, subjects, out, a), 'm4': lambda: run_m4(l0, ast, plans, subjects, out, a),
            'm5': lambda: run_m5(w, l0, ast, plans, out, a), 'm6': m6_run}
        mem = {'seed_peak': round(seed_peak_mb), 'l0_built_current': round(cur_rss_mb())}
        for name, step in steps.items():
            if name in runs:
                watch.phase = name
                ld0 = watch.max_load = load1()
                res = step()
                ld1 = load1()
                RESULTS['load'][name] = dict(start=ld0, end=ld1, max=None if ld0 is None or ld1 is None else max(ld0, ld1, watch.max_load), cpus=os.cpu_count())
                out.row('mode_load', mode=name, load1_start=ld0, load1_end=ld1, load1_max_polled=RESULTS['load'][name]['max'], cpus=os.cpu_count(),
                        threshold_provisional=MAX_LOAD)
                if name[0] == 'c':
                    verdicts[name] = res
                mem[name] = (round(cur_rss_mb()), round(rss_mb('peak') or 0))
        if runs & {'m1', 'm3', 'm4', 'm5', 'm6', 'm7'}:
            emit_rules(out, a, verdicts)
        peak = (rss_mb('peak') or 0) / 1024
        out.row('done', verdicts=verdicts, peak_rss_mb=round(peak * 1024, 1), estimated_peak_gb=est0['expected_peak_gb'],
                peak_over_estimate=round(peak / est0['expected_peak_gb'], 3), rss_mb_after_each_mode_current_and_peak=mem, watch_polls=watch.polls, watch_min_free_gb=watch.min_free, min_free_gb_seen=GUARD.min_free_gb,
                guard_checks=GUARD.checks, broken=sorted(BREAK))
        return 0 if all(verdicts.values()) else 1
    except KeyboardInterrupt:
        if WATCH and WATCH[0].tripped is not None:       # the watcher interrupted us: its row is written; unwind and exit 3
            WATCH[0].done.set()
            return 3
        raise
    except MemoryFloorStop as e:
        row = dict(phase=e.phase, free_gb=round(e.free_gb, 2), floor_gb=e.floor_gb, peak_rss_mb=round(rss_mb('peak') or 0, 1),
                   rss_mb=round(cur_rss_mb(), 1), clean=True, message=str(e))
        if e.need_gb is not None:
            row.update(need_gb=round(e.need_gb, 2), estimate_gb=round(e.estimate_gb, 2))
        if out is not None:
            out.row('stopped_memory_floor', **row)
        else:
            Out(Path(a.out), dict(world=a.world, scale=a.scale)).row('stopped_memory_floor', **row)
        return 3
    finally:
        for x in WATCH:
            x.stop()
        if sess is not None:
            sess.close()


WATCH: list = []                  # the memory watcher of this process (main appends it before build_cell)
MODES = ('c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7', 'c8', 'c9', 'c10', 'm1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7')
BREAKS = ('m1-timer-after', 'm3-miss-uncounted', 'm3-rounds-merged', 'm3-hit-uncounted', 'm3-star-hit-uncounted',
          'm3-star-miss-uncounted', 'm3-absent-uncounted', 'm5-container-shift',
          'm5-saff-drop-star', 'm5-saff-drop-userset', 'm5-saff-drop-tupleset', 'm7-deser-skipped', 'm7-sample-first',
          'm7-write-timer-after', 'rule-bound-as-exact', 'rule-sampled-ignored', 'rule-f-ignored', 'rule-missing-ignored',
          'm5-scale-ignored', 'm5-storage-unpriced', 'm7-fit-negative', 'memfit-ignored', 'memest-seed-only',
          'm3-absent-image-uncounted', 'm5-l0-two-rows', 'm5-find-unpriced', 'm5-old-pin-unpriced', 'm5-low-bound-for-object',
          'rule-load-ignored', 'rule-containment-ignored', 'rule-options-ignored', 'memfit-not-called', 'memwatch-not-started', 'memwatch-ignored', 'memwatch-seed-only', 'memfloor-ignored')


if __name__ == '__main__':
    raise SystemExit(main())
