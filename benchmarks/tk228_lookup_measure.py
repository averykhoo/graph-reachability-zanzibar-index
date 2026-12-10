"""TK-228 measurement harness: how much of ``SetEngine.lookup``'s check work is REDUNDANT?

Plan: docs/tk228-lookup-measurement-2026-12-09.md. ONE cell per process (a world at a scale,
set backend). It changes NOTHING in ``src/``: every probe is installed from here by patching
``SetEngine.check`` on the class (timing wrapper) and ``sys.setprofile`` (a call-event hook that
reads the ``sat`` generator's arguments), and both are removed in ``finally``.

Per subject, three passes over the SAME subject on the SAME built engine:

  T0  plain ``lookup`` wall time (no instrumentation): the number to quote.
  T1  ``lookup`` with the check-timing wrapper: check calls, seconds inside ``check``,
      per call-site (marker / excluded / implicit / walk), per-check latency percentiles.
      ``T1 - T0`` is the wrapper's own cost, reported, never hidden.
  C   ``lookup`` under the ``sat`` call hook (slow, 10-40x): per top-level check, the set
      of ``(object_type, object_name, relation)`` keys the check evaluated; then
      W = sum of per-check distinct keys (the work the code does) and
      U = size of their union (the work a perfect shared memo would do).
      redundant fraction of sat evaluations = 1 - U/W.

``1 - U/W`` is the share of ``sat`` EVALUATIONS that are repeats. It is not a time saving and not
a bound on one: it weights every key equally, and the audit's two-tier rule keeps cycle-tainted
entries call-local, which this probe does not see (REASONED limits, stated in the plan doc). The
doc multiplies it by the timed check share only as an evaluation-weighted ESTIMATE.

Also measured: the DEC-37 reference (one primary-key SELECT on the same SQLite connection,
the same table the engine replays from) so ``lookup`` is quoted in that unit.

    python -m benchmarks.tk228_lookup_measure --world jira --scale 0.001 --out <jsonl>
"""

from __future__ import annotations

import argparse
import gc
import inspect
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import text

from zanzibar.setengine import SetEngine

from benchmarks import atlassian_scale_gen as gen
from benchmarks.atlassian_scale_bench import Log, Watchdog, build_cell, pct, rss_mb


def sat_key(ot: str, on: str, rel: str) -> tuple:
    """The key the hook records for one ``sat`` start. Module level so the instrument-control
    sabotage (a coarser key) can replace it; the ``c`` pass guards below must then go red."""
    return (ot, on, rel)


def lookup_check_sites() -> dict[int, str]:
    """{source line -> label} for every ``self.check(`` call inside ``SetEngine.lookup``,
    read from the live source so the map cannot rot when lines move. The label is the
    stripped source line plus the nearest preceding comment-free ``for``/``if`` context."""
    lines, start = inspect.getsourcelines(inspect.unwrap(SetEngine.lookup))
    out: dict[int, str] = {}
    n = 0
    for i, ln in enumerate(lines):
        if 'self.check(' in ln and not ln.lstrip().startswith('#'):
            n += 1
            out[start + i] = f'site{n}: {ln.strip()[:70]}'
    return out


class CheckProbe:
    """Patches ``SetEngine.check``: per-call seconds by call-site, and (optionally) the
    per-top-level-check key sets collected by the ``sat`` call hook."""

    def __init__(self, with_keys: bool):
        self.with_keys = with_keys
        self.sites = lookup_check_sites()
        self.secs: dict[str, list[float]] = defaultdict(list)
        self.keysets: list[set] = []          # one set per top-level check, in call order
        self.roots: list[tuple] = []          # (object_type, object_name, relation) of each top-level check
        self.fresh_starts = 0                 # every fresh 'sat' start, repeats included
        self.memos: list[set] = []            # each top-level check's own ``memo`` keys at return (the cross-check)
        self._orig = None
        inner = inspect.unwrap(SetEngine.check)     # check is decorated; the closure lives in the inner code
        self._check_code = inner.__code__
        self._sat_code = next(c for c in inner.__code__.co_consts
                              if hasattr(c, 'co_name') and c.co_name == 'sat')
        self._cur: set | None = None

    def _hook(self, frame, event, arg):   # noqa: ANN001
        if event == 'call':
            if frame.f_code is self._sat_code:
                loc = frame.f_locals
                if 'key' not in loc and self._cur is not None:    # first start, not a resume
                    self.fresh_starts += 1
                    self._cur.add(sat_key(loc['ot'], loc['on'], loc['rel']))
        elif event == 'return' and frame.f_code is self._check_code and self._cur is not None:
            # independent of the sat call hook: the check's own memo dict, read as the check returns
            self.memos.append(set(frame.f_locals['memo']))
        return None

    def __enter__(self):
        probe, orig = self, SetEngine.check
        self._orig = orig

        def wrapped(se, *a, **kw):
            site = probe.sites.get(sys._getframe(1).f_lineno, 'other')
            if probe.with_keys:
                probe._cur = set()
                # check(subject_pred, s_type, s_name, relation, o_type, o_name): the root sat key
                probe.roots.append((a[4], a[5], a[3]) if len(a) == 6 else None)
            t0 = time.perf_counter()
            try:
                return orig(se, *a, **kw)
            finally:
                probe.secs[site].append(time.perf_counter() - t0)
                if probe.with_keys:
                    probe.keysets.append(probe._cur)
                    probe._cur = None

        SetEngine.check = wrapped
        if self.with_keys:
            sys.setprofile(self._hook)
        return self

    def __exit__(self, *exc):
        sys.setprofile(None)
        SetEngine.check = self._orig
        return False


REPS = 3


def lat(xs: list[float]) -> dict:
    if not xs:
        return dict(n=0)
    return dict(n=len(xs), p50_us=round(pct(xs, 0.5) * 1e6, 1), p99_us=round(pct(xs, 0.99) * 1e6, 1),
                max_us=round(max(xs) * 1e6, 1), total_s=round(sum(xs), 4))


def reference_pk_select(sess, reps: int = 2000) -> dict:
    """DEC-37 reference: one primary-key SELECT round trip on the engine's own connection."""
    ids = [r[0] for r in sess.execute(text('select id from zanzibar_relation_tuple order by id limit 1000')).all()]
    if not ids:
        return dict(n=0)
    xs = []
    for i in range(reps):
        t0 = time.perf_counter()
        sess.execute(text('select * from zanzibar_relation_tuple where id = :i'), {'i': ids[i % len(ids)]}).first()
        xs.append(time.perf_counter() - t0)
    return dict(n=reps, p50_us=round(pct(xs, 0.5) * 1e6, 1), p99_us=round(pct(xs, 0.99) * 1e6, 1))


def measure_subject(be, label: str, user: str, passes: str, log: Log, obj: str, ref_p50_s: float) -> None:
    rec: dict = dict(user=user, label=label)
    # T0: plain
    if 't0' in passes:
        gc.collect()
        reps = []
        for _ in range(REPS):
            gc.collect()
            t0 = time.perf_counter()
            res = be.lookup('...', 'user', user)
            reps.append(time.perf_counter() - t0)
        rec['t0_reps_s'] = [round(x, 4) for x in reps]
        rec['t0_lookup_s'] = round(sorted(reps)[len(reps) // 2], 4)  # median of REPS
        rec['raw_size'] = len(res.node_ids) + len(res.markers)
        rec['visible'] = len(be.filter_result(res, obj, 'can_view').node_ids)
        rec['markers'] = len(res.markers)
        rec['lookup_over_ref'] = round(rec['t0_lookup_s'] / ref_p50_s) if ref_p50_s else None
        rec['ms_per_result'] = round(rec['t0_lookup_s'] * 1000 / max(1, rec['raw_size']), 4)
    # S (TK-228 build, 2026-12-10): step 1 and the memo's own counters. Runs ``SetEngine._lookup`` with a
    # ``_LookupShared`` and reads what it promoted (clean frames) and what it kept call-local
    # (``unpromoted``: a frame whose subtree met an in-stack hit or a call-local memo hit). ``unpromoted`` == 0
    # on a world means no in-stack or call-local hit happened there (these three worlds have no cycle), so the
    # taint rule did not fire. It DOES fire on an admitted stored TTU parent cycle (tests/test_tk228_lookup_shared_memo.py).
    if 's' in passes:
        from zanzibar.setengine.engine import _LookupShared
        gc.collect()
        shared = _LookupShared()
        t0 = time.perf_counter()
        be._lookup('...', 'user', user, shared)
        rec.update(s_lookup_s=round(time.perf_counter() - t0, 4), shared_promoted=shared.promoted,
                   shared_unpromoted=shared.unpromoted, shared_memo_keys=len(shared.memo))
    # T1: timing wrapper
    if 't1' in passes:
        runs = []
        for _ in range(REPS):
            gc.collect()
            with CheckProbe(with_keys=False) as pr:
                t0 = time.perf_counter()
                be.lookup('...', 'user', user)
                wall = time.perf_counter() - t0
            runs.append((wall, pr))
        rec['t1_reps_s'] = [round(w_, 4) for w_, _ in runs]
        wall, pr = sorted(runs, key=lambda r: r[0])[len(runs) // 2]  # the median-wall repeat
        allsecs = [x for v in pr.secs.values() for x in v]
        rec.update(t1_lookup_s=round(wall, 4), check_calls=len(allsecs),
                   check_s=round(sum(allsecs), 4), check_share=round(sum(allsecs) / wall, 4) if wall else None,
                   by_site={k: lat(v) for k, v in sorted(pr.secs.items())})
        if 't0_lookup_s' in rec and rec['t0_lookup_s']:
            rec['wrapper_overhead_pct'] = round(100 * (wall - rec['t0_lookup_s']) / rec['t0_lookup_s'], 1)
    # C: key-set redundancy
    if 'c' in passes:
        gc.collect()
        with CheckProbe(with_keys=True) as pr:
            t0 = time.perf_counter()
            be.lookup('...', 'user', user)
            wall = time.perf_counter() - t0
        sets = [s for s in pr.keysets if s is not None]
        W = sum(len(s) for s in sets)
        U = len(set().union(*sets)) if sets else 0
        # instrument control: a hook that sees nothing must fail the run, not report 0% redundant
        assert not sets or W > 0, 'sat hook saw no frames: the probe is blind (inner closure renamed?)'
        assert W <= pr.fresh_starts, 'distinct keys per check cannot exceed fresh sat starts'
        # key-granularity control (TK-228 verify r1, fix 6): a coarser key (say (type, rel)) passes the
        # guards above and inflates the redundant fraction. Every top-level check's first sat frame is
        # its own (object_type, object_name, relation), so (1) each check's key set must contain that
        # root key, and (2) U must be at least the number of distinct root keys.
        assert len(pr.roots) == len(pr.keysets) and all(r is not None for r in pr.roots), 'top-level check args not positional'
        bad = [r for r, s_ in zip(pr.roots, pr.keysets, strict=True) if s_ is not None and r not in s_]
        assert not bad, f'sat key too coarse: {len(bad)} top-level check(s) whose own root key {bad[0]} is not in their key set'
        assert U >= len(set(pr.roots)), f'sat key too coarse: U={U} < {len(set(pr.roots))} distinct top-level check keys'
        # depth control (TK-228 verify r2, fix 3): a hook that records only each check's root frame passes every
        # guard above and reports redundant_frac 0.0. Every real lookup here evaluates at least one non-root key
        # in some check (a union arm, a group hop), so total distinct keys must exceed the number of checks.
        assert W > len(sets), f'hook recorded only root frames: W={W} <= {len(sets)} checks (instrument undercounts)'
        # memo-at-return control (TK-228 fix round 4; verify r3 fix 1): the hook's per-check key set must
        # CONTAIN every key the check's own ``memo`` holds at return. A memoized key was necessarily a fresh
        # sat start, so a miss means the hook undercounts (root-only, root plus one more key, a renamed
        # closure, a coarser key), whatever the depth. Not an equality: a key that was only evaluated
        # under an in-stack hit is not memoized, so the hook may hold extras. This control catches an
        # UNDERcount; an overcount is caught by W <= fresh_starts above and by the U/W cross-read below.
        assert len(pr.memos) == len(pr.keysets), f'memo cross-check misaligned: {len(pr.memos)} memos, {len(pr.keysets)} checks'
        short = [(i, len(m_ - s_)) for i, (m_, s_) in enumerate(zip(pr.memos, pr.keysets, strict=True)) if s_ is not None and not m_ <= s_]
        assert not short, (f'hook undercounts: {len(short)} of {len(sets)} checks have memo keys the hook never saw '
                           f'(first: check #{short[0][0]}, {short[0][1]} keys missing)')
        mW = sum(len(m_) for m_ in pr.memos)
        mU = len(set().union(*pr.memos)) if pr.memos else 0
        # the walk's checks only (the last site), so the marker loop is not conflated
        walk_site = sorted(pr.sites.values())[-1] if pr.sites else None
        rec.update(c_lookup_s=round(wall, 3), c_checks=len(sets), sat_evals_W=W, sat_unique_U=U,
                   sat_fresh_starts=pr.fresh_starts,
                   memo_W=mW, memo_U=mU,
                   redundant_frac=round(1 - U / W, 4) if W else None,
                   sat_per_check_mean=round(W / len(sets), 2) if sets else None,
                   walk_site=walk_site)
    log.emit('tk228_subject', **rec)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--world', choices=['jira', 'confluence'], required=True)
    p.add_argument('--profile', choices=['open', 'scoped'], default='open')
    p.add_argument('--scale', type=float, required=True)
    p.add_argument('--group-depth', type=int, default=0, dest='group_depth')
    p.add_argument('--seed', type=int, default=20261206)
    p.add_argument('--users', type=int, default=1000)
    p.add_argument('--passes', default='t0,t1,c', help='comma list of t0,t1,c,s (c is the slow hook pass; s is the TK-228 shared-memo counters, needs the post-TK-228 engine)')
    p.add_argument('--c-passes-per-label', type=int, default=1, dest='c_per_label',
                   help='run the slow hook pass for the first N subjects of each label only')
    p.add_argument('--per-label', type=int, default=0, dest='per_label',
                   help='0 = every subject the generator makes; N = first N of each label')
    p.add_argument('--budget-s', type=float, default=1500.0, dest='budget',
                   help='stop starting new subjects after this many seconds; watchdog kills a single call at 3x')
    p.add_argument('--out', required=True, help='jsonl path (absolute, or relative to benchmarks/results)')
    p.add_argument('--dbdir', default=str(ROOT / '.scratch' / '2026-12-09b' / 'tk228-db'))
    p.add_argument('--reps', type=int, default=3, help='T0 repeats per subject (median reported)')
    a = p.parse_args()
    global REPS
    REPS = a.reps
    passes = set(a.passes.split(','))

    from benchmarks.atlassian_scale_bench import RESULTS
    out = Path(a.out)
    out = out if out.is_absolute() else RESULTS / out
    cid = f'tk228/{a.world}/{a.profile}/f={a.scale}/d={a.group_depth}/set'
    log = Log(out, dict(id=cid))
    dbdir = Path(a.dbdir)
    dbdir.mkdir(parents=True, exist_ok=True)
    wd = Watchdog(log, 9000.0, 9000.0, None)
    wd.build_cap = 900.0
    w = gen.make_world(a.world, a.scale, seed=a.seed, profile=a.profile, group_depth=a.group_depth, n_users=a.users)
    log.emit('start', world=a.world, scale=a.scale, profile=a.profile, seed=a.seed, passes=sorted(passes),
             python=sys.version.split()[0], check_sites=lookup_check_sites())
    be, sess, _rs, _proc, info = build_cell(w, 'set', dbdir, log, wd, gen.schema_text(a.world))
    qs = (gen.jira_queries if a.world == 'jira' else gen.confluence_queries)(w, n_checks=10)
    obj = 'ticket' if a.world == 'jira' else 'page'
    ref = reference_pk_select(sess)
    log.emit('reference_pk_select', **ref)
    ref_p50_s = (ref.get('p50_us') or 0) / 1e6
    order = {'ghost': 0, 'groupless': 1, 'typical': 2, 'nested': 3, 'heavy': 4}
    ranked = sorted(qs['lookups'], key=lambda x: order[x[0]])
    seen: dict[str, int] = defaultdict(int)
    t_start = time.monotonic()
    for label, user in ranked:
        seen[label] += 1
        if a.per_label and seen[label] > a.per_label:
            continue
        if time.monotonic() - t_start > a.budget:
            log.emit('tk228_subject', user=user, label=label, completed=False, note='budget exhausted; not run')
            continue
        ps = ','.join(sorted(x for x in passes if x != 'c' or seen[label] <= a.c_per_label))
        wd.set_phase(f'subject:{user}', 3 * a.budget, user=user)
        measure_subject(be, label, user, set(ps.split(',')), log, obj, ref_p50_s)
    log.emit('done', peak_rss_mb=round(rss_mb('peak'), 1), measure_seconds=round(time.monotonic() - t_start, 1))
    wd.set_phase('done')
    sess.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
