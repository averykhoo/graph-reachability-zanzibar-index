"""On-push canary: a regression TRIPWIRE on today's graph/set time ratios (TK-34).

This does NOT assert the DEC-22 bar "the graph index is not much slower than brute force".  At this
scale that bar reads RED (MEASURED 2026-12-07: graph check ~16x slower than the set engine,
demorgans lookup_reverse ~60-90x, build 40-110x).  The canary pins the OBSERVED ratios, with a wide
margin R, so it alarms when a surface gets several times slower than it is today.  CANARY OK means
"no worse than today's level", not "fast enough".  It builds BOTH backends on the same tuples in one
process, times the same fixed op lists on each, and prints graph_time / set_time per surface.  It
exits 1 only if a ratio exceeds its R.  The ratio is machine-relative, so there is NO stored
baseline to regenerate (owner yes ASK-13; on push, never scheduled, DEC-22/DEC-23).  It is NOT a
verify.sh phase and no pytest module imports it (scripts/gate_status.py keeps benchmarks/ out of
the code scope).  CI: ``.github/workflows/canary.yml`` (PYTHONPATH=src) runs it, then runs it with
``--plant-slowdown 10`` and requires exit 1 AND "CANARY RED" in the output, so CI itself proves the
alarm still fires (a crash does not count).

    python -m benchmarks.canary                       # rc 0 = every ratio <= R
    python -m benchmarks.canary --plant-slowdown 10   # graph-side calls repeated 10x

Surfaces, per workload (``gdrive`` hierarchy, ``demorgans`` boolean cascade): build (write),
check, lookup, lookup_reverse.  ``R`` is per surface: the graph build materialises a closure
so it is naturally slower than a raw load, and gets a larger R.  Reads: the graph is slower
than the set engine on check and demorgans reverse (see above), near parity on lookup.
Direction is graph/set, so only "graph got slower (or set got faster)" can alarm; a set
engine regression shrinks the ratio and is NOT detected here (the matrix/parity gate and
scale_bench cover that).

R (2026-12-07, 14 unplanted local runs: builder 6, verifier 2, re-calibration 6; worst over ALL runs
per surface, ratios graph/set): build 109.8 (demorgans); check 32.1 (gdrive; the set-side time is
bimodal, so the ratio doubles); lookup 1.5; reverse 87.6 (demorgans; gdrive 6.2).  R = about 2.5x the
worst: build 300, check 80, lookup 4, reverse 220.  Planted x2 stays rc 0; planted x10 is rc 1 and
alarms on check, lookup and demorgans reverse.  Per-run table, limits, and the open CI recalibration
(OWED after the first CI run): docs/tk34-canary-2026-12-07.md.

Sabotage (2026-12-07), literal output (tail of each run):
  * planted x10 (over R):    "CANARY RED: graph/set ratio over R (a regression against the pinned current level, not the DEC-22 bar) on:
    gdrive/check, gdrive/lookup, demorgans/check, demorgans/lookup, demorgans/reverse"  rc=1
  * planted x2 (under R):    "CANARY OK"  rc=0  (worst x2 ratio: demorgans reverse 124.03 of R 220)
  * comparison skipped (SABOTAGE='skip-compare'), planted x10: ratios printed with ALARM, then
    "CANARY OK" rc=0 -- no "CANARY RED", so CI step 2 (rc 1 AND "CANARY RED") goes red: the proof it fires.
  * graph side = set engine (SABOTAGE='same-backend'), no plant: every read ratio 0.77-1.59, rc=0,
    i.e. a graph regression would be invisible.  With plant x10 the repeat lands on the set engine
    and only lookup (R 4) alarms (rc=1, ratio 8.75-8.98): the alarm is coverage-thin there.
Instrument control: the set-side time is BIMODAL (same graph time, set time 0.0726 s vs 0.1535 s), so
one surface's ratio can double with no graph change (gdrive check 32.12 vs the usual 15-18).  R covers
that.  Limits (docs/tk34-canary-2026-12-07.md): about 3x on one surface is what reliably alarms, a
same-backend sabotage is not caught by CI step 2, and the cause of the ratio is REASONED (per-query
SQLAlchemy overhead at tiny N), not measured.
"""

from __future__ import annotations

import argparse
import gc
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from zanzibar.setengine import RoaringSets

from benchmarks._harness import build_graph, build_set
from benchmarks.scale_bench import WORKLOADS

# (workload, scale, checks, lookups) -- fixed, deterministic (no RNG; scale_bench generators).
PLAN = (
    ('gdrive', 25, 2000, 30),
    ('demorgans', 12, 2000, 30),
)

# Per-surface alarm ratio R (graph_time / set_time).  Filled from the measured runs in
# docs/tk34-canary-2026-12-07.md; see there for the reasoning.
R = {'build': 300.0, 'check': 80.0, 'lookup': 4.0, 'reverse': 220.0}

# Test hook for the sabotage records: 'normal' | 'skip-compare' | 'same-backend'
SABOTAGE = 'normal'


def _time(fn, args_list, repeat: int = 1) -> float:
    gc.collect()
    t0 = time.perf_counter()
    for a in args_list:
        for _ in range(repeat):
            fn(*a)
    return time.perf_counter() - t0


def measure(workload: str, scale: int, checks: int, lookups: int, plant: int = 1) -> dict[str, tuple[float, float]]:
    """Return {surface: (graph_s, set_s)}.  ``plant`` repeats every graph-side READ call (not the build, which is already seconds)."""
    spec = WORKLOADS[workload]
    tuples = list(spec['gen'](scale))
    cq = spec['checks'](scale, checks)
    lq = spec['lookups'](scale, lookups)
    rq = spec['reverses'](scale, lookups)

    t0 = time.perf_counter()
    se, _ = build_set(spec['schema'], spec['shapes'], RoaringSets, tuples)
    set_build = time.perf_counter() - t0

    t0 = time.perf_counter()
    ge, _ = build_graph(spec['schema'], spec['shapes'], tuples)   # NOT planted: a build is ~10 ms/tuple
    graph_build = time.perf_counter() - t0

    # Non-degeneracy: the two backends must agree on the check mix and it must not be all one
    # answer, else the timings measure an empty fast path.
    sample = [bool(se.check(*q)) for q in cq[:200]]
    assert 0 < sum(sample) < len(sample), f'{workload}: degenerate check mix'
    assert sample == [bool(ge.check(*q)) for q in cq[:200]], f'{workload}: backends disagree'
    assert any(len(se.lookup(*q).node_ids) + len(se.lookup(*q).markers) > 0 for q in lq[:5]), \
        f'{workload}: degenerate lookup mix'

    other = se if SABOTAGE == 'same-backend' else ge
    out = {'build': (graph_build, set_build)}
    for name, fn_g, fn_s, qs in (
            ('check', other.check, se.check, cq),
            ('lookup', other.lookup, se.lookup, lq),
            ('reverse', other.lookup_reverse, se.lookup_reverse, rq)):
        out[name] = (_time(fn_g, qs, plant), _time(fn_s, qs))
    se.session.close()
    ge.idx.session.close()
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('--plant-slowdown', type=int, default=1, metavar='F',
                   help='repeat every graph-side call F times (proves the alarm fires)')
    args = p.parse_args(argv)
    plant = max(1, args.plant_slowdown)

    bad = []
    print(f'canary: graph_time / set_time per surface (plant-slowdown x{plant}); alarm if ratio > R')
    for workload, scale, checks, lookups in PLAN:
        res = measure(workload, scale, checks, lookups, plant)
        for surface, (g, s) in res.items():
            ratio = g / s if s else float('inf')
            over = ratio > R[surface]
            print(f'  {workload:<10} {surface:<8} graph {g:8.4f}s  set {s:8.4f}s  '
                  f'ratio {ratio:7.2f}  R {R[surface]:5.1f}  {"ALARM" if over else "ok"}')
            if over and SABOTAGE != 'skip-compare':
                bad.append(f'{workload}/{surface}')
    if bad:
        print(f'CANARY RED: graph/set ratio over R (a regression against the pinned current level, not the DEC-22 bar) on: {", ".join(bad)}')
        return 1
    print('CANARY OK (every ratio within R of the current level; this is NOT the DEC-22 bar)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
