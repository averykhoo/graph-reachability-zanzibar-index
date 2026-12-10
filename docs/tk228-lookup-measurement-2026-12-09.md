# TK-228: set-engine `lookup` redundant check work, measurement plan (2026-12-09)

Status: ACTIVE-PLAN (docs/README.md §3). MEASURED 2026-12-10 (session 2026-12-09b, section 6): the result is in 6.4 and 6b,
the follow-up row is proposed in 6c. (Prep text below this line, left as written: the smoke numbers it mentions were superseded by section 6.) Nothing in `src/` was changed. BUILT 2026-12-10: see section 8 (the per-lookup shared memo is in src/, uncommitted).

Provenance labels: READ = a file or output read first-hand this session; REASONED = my inference; UNVERIFIED =
carried from a source I did not re-check; SMOKE = produced by the harness on a tiny world under load, proves the
harness runs and nothing else.

## Fix round 1 (2026-12-10, session 2026-12-10a; answering the independent verifier of the TK-228 build, `.scratch/2026-12-10a/tk-228-verify-1.md`)

CORRECTION to every earlier line of this doc (sections 3, 5, 6b, 8.1, 8.3) and to the build's code comments that say no in-stack hit is reachable on an admitted schema and store, that the promotion rule never fires there, or that `unpromoted` is always zero: that is FALSE. READ (verifier probe `.scratch/2026-12-10a/tk228v/ttu_probe4.py`, re-pinned by `tests/test_tk228_lookup_shared_memo.py::test_admitted_ttu_cycle_fires_the_rule`): a stored TTU parent cycle on a boolean schema is admitted and `lookup` then reports `unpromoted > 0`. What is true: ASK-1 refuses reference cycles in the SCHEMA, and recursion through `but not` is refused at parse (`src/zanzibar/schema/parser.py::_validate_stratified_negation`, 'recursion through negation'), so every ADMITTED cycle is positive. In a positive cycle the cycle-broken answer equals the fresh one, so even the naive shared memo gave 0 mismatches in the verifier's fuzz (48,960 comparisons, 3 boolean schemas with stored TTU cycles, both `SetOps`, 40 seeds, random key orders; `.scratch/2026-12-10a/tk228v/fuzz_cycles.py`, READ by the verifier). So the rule is a fail-closed belt that keeps the memo sound should a negative cycle ever become reachable; it is not what keeps today's answers right. Section 8 carries the corrected statements in place.

Other fixes this round: `test_shared_memo_is_per_lookup` made real (it was vacuous); a test for the call-local-memo-hit half of the rule (`::test_call_local_hit_blocks_promotion`); the renamed closures' stale anchors (`SetEngine.check.sat` / `.ttu_leaf`) retargeted to `SetEngine._check_eval.*` in `docs/spec-deviations.md` (two lines), `formal/lean/ZanzibarProofs/SetEngine/SelfRelation.lean` and `formal/lean/ZanzibarProofs/Spec/SelfRelation.lean` (comments only); the dead `s_pred` in `SetEngine.lookup` removed.

Fix round 2 (2026-12-10): the plan-section mentions of `SetEngine.check.sat` below (about lines 151, 162, 328) are pre-build text; the live anchor is `SetEngine._check_eval.sat`. The long lookup-reaching modules were run in round 2 (results in section 8, last bullet).

## Round 4 fixes (2026-12-10, session 2026-12-09b; answering `docs/tk-228-verify-2026-12-09.md` round 3)

Measurement only: no `src/` change, the seven jsonl results and every timing stand (not re-run; round 1's memo-at-return instrument had already reproduced W and U).

1. **Instrument gap closed (verify r3 fix 1).** `benchmarks/tk228_lookup_measure.py::CheckProbe` now also reads each top-level check's own `memo` dict at the check's
   return (`sys.setprofile` 'return' event on the undecorated `check` code, `CheckProbe.memos`), independent of the `sat` call hook, and `measure_subject` asserts that
   every check's hook key set CONTAINS its memo keys (a memoized key was necessarily a fresh `sat` start, so a miss is an undercount whatever the depth). It is a subset test,
   not an equality, because a key evaluated only under an in-stack hit is not memoized: it catches an UNDERcount only (an overcount is caught by `W <= fresh_starts`).
   `memo_W` and `memo_U` are now recorded in each `c` row. READ, clean run (`.scratch/2026-12-09b/tk228-fix-r4/clean.jsonl`, jira f=0.0002, `--passes c`, exit 0):
   hook W/U equals memo_W/memo_U on all five subjects (ghost 2628/1152, groupless 9415/2178, typical 10282/2388, nested 9701/2383, heavy 9943/2526), and `redundant_frac`
   0.5616, 0.7687, 0.7677, 0.7544, 0.746 is unchanged.
2. **Seen to fail (RAN, in memory via `.scratch/2026-12-09b/tk228-fix-r4/sab.py`, the harness file never edited):** `depth2` (hook records the root plus at most one more key per check),
   which exited 0 before (verify r3), now exits 1: `AssertionError: hook undercounts: 231 of 680 checks have memo keys the hook never saw (first: check #23, 3 keys missing)`.
   `rootonly` still exits 1, by the older guard first: `AssertionError: hook recorded only root frames: W=680 <= 680 checks (instrument undercounts)`.
   Harness sha256 after the sabotage runs equals the sha taken before them (`start.sha`, `sha256sum -c` OK); the sha changed once, by this edit (new
   `6140b82a3b96...`, old `ec451add8259...`).
3. **Round-3 doc fixes checked (READ):** 6.4 item 2 carries the W/checks ranges (7.7-9.0 open non-ghost, 10.3-11.7 scoped, 5.4-5.9 ghosts); section 3 item 4c carries the smoke 3.86-7.06 and recorded 5.4-32.4 ranges; the 6c row title and body read 'a per-lookup shared memo (taint machinery only if step 1 finds an in-stack hit reachable)'. All three were already applied; item 4c's 'OWED' sentence and 6c criterion (c) are restated above as landed.

## 1. The question and what is already known

`SetEngine.lookup` (READ `src/zanzibar/setengine/engine.py::SetEngine.lookup`) runs one `self.check(...)` per declared
`(type, relation)` marker, one per member of the marker's interned shape (the "excluded" probe, only when the marker
holds), one per implicit-key relation for a userset subject, and one per dequeued walk candidate. Each `check` builds
fresh `memo` / `inst_memo` / `stack` (READ `SetEngine.check`), so a sub-chain the subject reaches is re-derived for every
candidate.

- 74.1 `check` calls per lookup and 91.4% of lookup wall time inside `check`, `lookup` 2.5x worse from scale 400 to 1600
  (UNVERIFIED here, carried from `benchmarks/results/R6_PROFILE_2026-08-17.md` via the TK-228 row; gdrive, under cProfile,
  in-memory SQLite). This says `check` DOMINATES, not that sharing ELIMINATES it.
- The redundant fraction is **unmeasured** (audit `docs/perf-round6-audit-2026-08.md` R6-1 and its "Traps the numbers do not
  carry"). The naive shared memo is a correctness bug by the audit's counterexample (section 5).
- Driver: Jira open lookups 504 s median at f=1.0, Confluence 317 s, ~0.17-0.23 ms per raw result id flat in scale (READ
  `docs/tk314-scale-results-2026-12-06.md` section 3.2; per-id cost is flat, so the number of candidates is what grows).
  Cost is nearly independent of visibility: it follows the store's wildcard-marked objects.
- DEC-37 (READ `docs/decisions/DEC-37-...md`): "not much slower" is read in absolute milliseconds scaled to a DB query
  latency on the same backend. The reference and the multiple are still to be proposed and confirmed with the owner.

## 2. What to measure, and the decision each number feeds

| # | quantity | how (harness) | decision it feeds |
|---|---|---|---|
| M1 | `check` calls per lookup by call site (marker / excluded / implicit / walk), seconds inside `check`, share of lookup wall | pass `t1`: wrapper on `SetEngine.check`, site found from the caller's line number | confirms the 91.4% on the TK-314 worlds (a Jira/Confluence schema, not gdrive); shows whether the walk site is the whole cost. If the walk site is < 90% of check calls, the marker loop needs its own treatment |
| M2 | per-check latency p50 / p99 (walk site), and distinct `sat` keys per check | `t1` percentiles; pass `c` | the per-candidate re-check cost the user asked about; mean keys per check = chain depth the memo would amortise |
| M3 | **redundant fraction of `sat` evaluations**, `1 - U/W` (W = sum over top-level checks of distinct keys evaluated, U = size of the union) | pass `c`: `sys.setprofile` call hook on the `sat` generator, key = `(ot, on, rel)` | THE go/no-go: below ~25% the two-tier memo cannot pay for its complexity and a Lean-adjacent change (CORRESPONDENCE §7 entry owed); above ~60% it is worth prototyping |
| M4 | evaluation-weighted ESTIMATE of the saving: `check_share * (1 - U/W)` (REASONED, not a bound) | arithmetic in the doc, never claimed as a result | sizing only. It counts evaluations, not seconds, and does not see taint; it can be exceeded if the repeated keys cost more than the unique ones (section 3 limit 2, 2026-12-10 correction) |
| M5 | lookup latency T0 (plain, no instrumentation), ms per raw id, and the multiple of the DEC-37 reference | `t0` and `reference_pk_select` (one PK SELECT on the engine's connection, p50 of 2000) | the DEC-37 proposal: whether a set-engine `lookup` at tenant size is within any plausible multiple. Lookup returns thousands of ids, so quote both per lookup and per result |
| M6 | wrapper overhead `(T1 - T0) / T0` | emitted per subject | validity of M1/M2; if above ~30% report M1 shares as indicative only and re-run `t1` alone |
| M7 | scaling: M1/M3 at three scales of the same world | section 4 runs | whether the redundant fraction grows with scale (the audit's 2.5x degradation claim); if it is flat, the win is a constant factor |

Each cell also records `raw_size`, `visible`, `markers`, so M3 can be read against result size.

## 3. Harness, and its honest limits

`benchmarks/tk228_lookup_measure.py` (READ, written this session). One process per cell; reuses
`benchmarks/atlassian_scale_gen.py` worlds, `benchmarks/atlassian_scale_bench.py::build_cell` (on-disk SQLite, seeded in
chunks, `SetEngine` roaring), the same subject selection as the TK-314 lookup phase (one of each label: ghost, groupless,
typical, nested, heavy), and its watchdog. It patches `SetEngine.check` on the class and installs `sys.setprofile`, both
removed in `finally`. `check` and `lookup` are decorated; the harness unwraps (`inspect.unwrap`) to find the `sat` code object
and the `self.check(` source lines, so a renamed closure or moved line fails loudly rather than reading zero.

Limits, stated so M3 is not over-read:
1. **Taint is not observed.** `1 - U/W` counts every repeat of a key across top-level checks as redundant, including entries
   the audit's two-tier rule would keep call-local. **Restated 2026-12-10 (fix round 2, REASONED, UNVERIFIED until TK-228a step 1):** the cycles that would make a taint rule matter
   are refused on admitted schemas: both parsers refuse a reference cycle (ASK-1, `parser.py::_validate_ast_consistency`, 'reference cycle doc#x -> doc#y -> doc#x'), and the same cycle carried
   through stored tuples is refused by `parser.py::_validate_stratified_negation` (committed at HEAD). The TK-320 tree (DEC-29) also removes the ruleset-less `SetEngine`, so the 'oracle-only cyclic schemas'
   an earlier draft cited no longer exist. If no in-stack hit is reachable on an admitted schema and store, `1 - U/W` is exact for evaluations and the taint machinery is dead code (section 5).
2. **Evaluations, not seconds.** A repeated key with a deep subtree costs more than one that hits a memo at once; the hook does
   not weigh them. M4 is therefore an evaluation-weighted ESTIMATE, not a bound: if the repeated keys are the heavier ones (the subject's group chain
   against per-ticket keys), the time saved can exceed it (2026-12-10 correction; it was first labelled an upper bound).
3. **The hook pass is slow** (SMOKE: about 4x the plain lookup at f=0.0002; REASONED 10-40x at larger scale), so the `c` pass
   runs on the first subject of each label only (`--c-passes-per-label 1`) and the plain passes run on all.
4. **Instrument control, built in and seen to fail:** the `c` pass asserts `W > 0` and `W <= fresh sat starts`. Sabotage: the
   hook replaced by a no-op made the run die with `AssertionError: sat hook saw no frames: the probe is blind` (rc=1, SMOKE
   2026-12-09, script `.scratch/2026-12-09b/tk228_sabotage.py`, not tracked: replace `CheckProbe._hook` with `lambda *a: None`
   and run with `--passes c`). Before the assertion existed the same sabotage would have printed `redundant_frac: None`.
4b. **Key-granularity control (added 2026-12-10, verify round 1 fix 6).** The first draft's guards passed under a coarser sat key: with `(ot, rel)` for `(ot, on, rel)` the run exited 0 and reported
   `redundant_frac` 0.98-0.99 where the true value is 0.56-0.77. The `c` pass now also asserts that each top-level check's key set contains its own root key `(object_type, object_name, relation)` and that `U` is at least the number
   of distinct root keys (`benchmarks/tk228_lookup_measure.py::measure_subject`, `sat_key`). Seen to fail: replacing `sat_key` with `lambda ot, on, rel: (ot, rel)` on the f=0.0002 jira world made the run die with
   `AssertionError: sat key too coarse: 680 top-level check(s) whose own root key ('group', '*', 'member') is not in their key set` (rc=1); the unsabotaged run on the same world exits 0 with `redundant_frac` 0.5616, 0.7687, 0.7677, 0.7544, 0.746
   (the 0.5616 and 0.7687 equal the verifier's independent memo-at-return instrument). Sabotage script `.scratch/2026-12-09b/tk228_coarse_sab.py`, untracked. The second guard (`U >= distinct roots`) has since been seen to fail alone (verifier, round 2: root assert removed, `AssertionError: sat key too coarse: U=51 < 680 distinct top-level check keys`, rc=1).
   The recorded results in section 6 were taken before the guard existed; the verifier's independent probe reproduced W and U on s2 (verify doc item 3), so they stand.
4c. **Depth control (added 2026-12-10, verify round 2 fix 3).** The verifier's `rootonly` sabotage (hook records only each check's root frame) passed every guard above and exited 0 with `redundant_frac` 0.0: an undercount. The `c` pass now also asserts `W > number of checks`
   (`measure_subject`: 'hook recorded only root frames'); every real lookup here evaluates some non-root key (a union arm or group hop), and the clean runs have W/checks 3.86-7.06 (smoke world) and 5.4-32.4 (recorded runs; READ from the jsonl). **Limit (2026-12-10, verify round 3):** this guard catches ONLY the all-roots hook. A `depth2` sabotage (hook records the root plus at most one more key per check) passes it, exits 0 and reads redundant_frac 0.2087-0.3846 where the true values are 0.5616-0.746, i.e. a ghost below the 25% no-go bar. **LANDED 2026-12-10 (fix round 4):** a hook-independent control, the memo-at-return cross-check, is in `measure_subject` (see 'Round 4 fixes' above and the observed output below). Limit: a world whose every check is a single frame would trip it falsely; none here is. Seen to fail:
   `.scratch/2026-12-09b/tk228_rootonly_sab.py` (patched `CheckProbe._hook` returns before recording once a root is in) on jira f=0.0002 died with `AssertionError: hook recorded only root frames: W=680 <= 680 checks (instrument undercounts)` (rc=1); the same sabotage against a copy with the guard removed
   exits 0 with `redundant_frac` 0.0; the unsabotaged run exits 0 with `redundant_frac` 0.5616, 0.7687, 0.7677, 0.7544, 0.746 (unchanged). 2026-12-10, SMOKE scale.
5. Per-call `time.perf_counter` around `check` costs microseconds against checks of ~50-130 us (SMOKE p50), so M6 is large on
   tiny worlds; it must be read from the real runs.
6. In-memory engine state: `check` issues no SQL (READ `SetEngine.check` docstring), so the DB round trip does not enter the
   lookup; the DEC-37 reference is therefore a yardstick, not a component. SQLite on this laptop; PostgreSQL latency is not
   measured here.
7. Shared laptop: timing runs must be alone (no pytest, no other bench). Check with the process query in section 4 first.

## 4. Commands, in order (for the measurement step; run alone, one at a time)

All from the repo root, interpreter `C:/Users/user/anaconda3/envs/graph-reachability-zanzibar-index/python.exe` (`$PY`), output to a
new tracked file `benchmarks/results/tk228_lookup_2026-12-09.jsonl` (append-only, one line per phase). Durations are REASONED from the
TK-314 table (Jira open lookup median 0.69 s at f=0.001, 5.0 s at 0.01, max 8.3 s) and the smoke's hook multiple; none measured.

0. Preconditions: no other python/pytest/bench process (`powershell.exe -NoProfile -Command 'Get-CimInstance Win32_Process | ? { $_.Name -match "python|pytest" } | select ProcessId,CommandLine'`), and `git status` clean of foreign src edits to `setengine/engine.py` (TK-320 edits it now; record `git rev-parse --short HEAD` and `git diff --stat src/zanzibar/setengine/engine.py` in the results note).
1. Smoke again, on the quiet machine: `$PY -m benchmarks.tk228_lookup_measure --world jira --scale 0.0002 --per-label 1 --out .scratch/2026-12-09b/tk228-smoke2.jsonl` (about 15 s).
2. Jira open, f=0.001, every subject, all passes, hook on one per label: `$PY -m benchmarks.tk228_lookup_measure --world jira --scale 0.001 --out tk228_lookup_2026-12-09.jsonl` (build ~2 s; 31 subjects x T0+T1 about 40 s; 5 hook passes about 1 minute; total about 3 minutes).
3. Jira open, f=0.01, one subject per label: `... --world jira --scale 0.01 --per-label 1 --out ...` (build ~15 s; 5 x (T0+T1) about 1 minute; 5 hook passes 1-5 minutes; total about 5-8 minutes).
4. Jira scoped, f=0.01 (the 0.43 ms/id world): `... --world jira --profile scoped --scale 0.01 --per-label 1 --out ...` (about 5-8 minutes).
5. Confluence, f=0.01, one subject per label: `... --world confluence --scale 0.01 --per-label 1 --out ...` (build ~25 s, lookups 6-11 s each; about 6-10 minutes).
6. Scaling point, Jira open f=0.1, ghost + typical only, hook off (T0 and T1 only; a hook pass here would take most of an hour): `... --world jira --scale 0.1 --per-label 1 --passes t0,t1 --budget-s 600 --out ...` (build 2-3 minutes; two or three lookups of 40-70 s; about 10 minutes). Skip if 2-5 already decide M3.
7. Nested groups (d=3), the 1.8-18x per-id case: `... --world jira --scale 0.01 --group-depth 3 --per-label 1 --out ...` (about 8 minutes; lookups 19-23 s).

Total about 30-45 minutes if all run. Steps 2, 3 and 5 are the minimum for the go/no-go. `--budget-s` (default 1500) stops starting new subjects
and the watchdog kills a single call at 3x that, recording a `wall` line. Delete the `.scratch/2026-12-09b/tk228-db` SQLite files afterwards (the harness does not).

Reading the output: `jsonl` lines with `phase == tk228_subject` carry `check_calls`, `check_share`, `by_site`, `redundant_frac`, `sat_per_check_mean`,
`t0_lookup_s`, `lookup_over_ref`; `phase == reference_pk_select` is the DEC-37 yardstick for that run.

## 5. Proposal (REASONED, not code): the two-tier shared memo, only if M3 clears its bar

From the audit's verifier verdict (READ `docs/perf-round6-audit-2026-08.md` R6-1, "Verifier corrections"):

- **Fix round 2 (2026-12-10, REASONED; supersedes the cycle-taint design in the bullets below, which are kept as the audit's argument).** TK-228a's FIRST STEP is to establish whether any in-stack `sat` hit
  can be reached on an admitted schema and store. Evidence so far: both parsers refuse the audit's counterexample (`x: [user] but not y` / `y: [user] but not x`) as a reference cycle (ASK-1); the same cycle through
  stored tuples is refused by `parser.py::_validate_stratified_negation`; TK-320 (DEC-29) removes the ruleset-less `SetEngine`. If none can be reached, the two-tier taint machinery is DEAD CODE and the design
  reduces to a per-`lookup` shared memo plus a fail-closed assertion (or a fresh-`check` fallback) on any in-stack hit, so a future relaxation of the refusals cannot silently return a root-relative value.
  The pins become: (i) a refusal pin for the cyclic shapes (the audit's pair, and the same through stored tuples), (ii) a white-box test driving `sat` with a hand-built cyclic AST that must trip the assertion or take the fallback,
  (iii) the shared-vs-fresh differential on the `test_lookup_oracle.py` grid and the hypothesis campaign. **Round 1's three-relation `P: x` pin is WITHDRAWN:** nothing consults `P` except its own top-level
  check, so it could not go red even before ASK-1 (REASONED); and the audit's pair is no longer constructible through the front end.
- **Why the naive shared memo is wrong (the audit's argument; the counterexample is no longer admissible, see above).** `check.sat` memoizes a frame whose `my_low >= depth`, which includes the root of its own cycle; that entry is
  the cycle-broken answer relative to THAT root, not a root-independent truth. Counterexample (audit, schema with `x: [user] but not y` and
  `y: [user] but not x`, tuples `user:u x doc:d`, `user:u y doc:d`): a fresh `check(u,y,d)` is False, a shared memo holding `(doc,d,x)=False` answers True.
  `tests/test_lookup_oracle.py` would refute the patched lookup.
- **Design.** An internal `_check_shared(shared, ...)` taking a `shared` object holding `memo` and `inst_memo` that live for one `lookup` invocation only
  (the interner is stable only within one read, N7). Inside it keep the existing call-local `memo`, `stack`, `low`. A frame's result is PROMOTED into
  `shared.memo` only when its evaluation was fully clean: `low[0]` is still infinity on exit (stricter than the current `my_low >= depth`: no in-stack hit anywhere
  in the subtree, not even one that resolved at this frame), and every memo entry the subtree consulted came from `shared` (a hit in the local memo marks the frame
  tainted; one boolean `tainted` threaded like `low`). Lookups of `shared.memo` come before the local `memo`. Tainted and root-of-cycle entries stay in the local
  memo, which dies with the top-level check, exactly as today.
- **Design gap found by the verifier (REASONED by the verifier 2026-12-10; carry into TK-228a).** The rule "`low[0]` still infinity on exit" cannot see a cycle rooted at a DESCENDANT:
  in `SetEngine.check.sat` a child frame with `my_low >= depth` restores `low[0] = outer_low` on exit, so a parent whose subtree contains a root-of-cycle child exits with `low[0]`
  infinity and would be promoted although its answer depends on the child's root-relative cycle-broken value; the local-memo `tainted` flag does not catch it either, since the child was
  computed, not looked up. Fix: a taint bit ORed upward through every frame exit whenever ANY in-stack hit occurred in the subtree, whatever `my_low` was (promote only frames whose subtree had none).
  (Round 1's three-relation `P: x` pin is withdrawn, see the fix-round-2 bullet above.)
- **Where it is used.** `lookup` creates one `shared` and passes it to the marker loop, the excluded probe, the implicit-key checks and the walk; the public
  `check` keeps its fresh-per-call behaviour. `expand`'s dormant `memo` parameter is untouched.
- **Fast path.** Now the expected only path: no in-stack hit occurs on an admitted schema and store (UNVERIFIED until TK-228a step 1), so clean-sharing equals full sharing; the harness confirms it by counting promotions
  against evaluations.
- **Pins the prototype owes before it lands** (none exist yet; the first item is superseded by fix round 2: refusal pin, white-box cyclic-AST test, differential): the audit's counterexample as a POSITIVE pin (shared lookup equals fresh-per-candidate lookup,
  both in the oracle; now a refusal pin, since both parsers refuse it); a differential test that a shared-memo `lookup` equals the existing per-candidate result on the `test_lookup_oracle.py` grid and the
  hypothesis campaign; a sabotage in which promotion ignores the in-stack-hit assertion/taint flag and the white-box cyclic-AST test goes red; `CORRESPONDENCE.md` section 7 entry
  (forward `lookup` is unmodeled, `check`'s answers must be unchanged so the Lean anchors `SetEngine.check.sat` etc. must keep resolving); and the full gate with the
  `lean` phase, since `check` is mapped.
- **What would make me NOT build it:** M3 below the bar, or M1 showing the walk site is a minority of lookup time. Then the remedy for the TK-314 lookups is
  elsewhere (candidate pruning for wildcard-marked objects, or a paged lookup), which is a different row.

## 6. Results (MEASURED 2026-12-10 on the system clock, session 2026-12-09b, step 2)

### 6.1 Conditions (READ)

- Tree: HEAD `b5daaf9`; `git diff --stat src/zanzibar/setengine/engine.py` = 21 insertions, 30 deletions (the uncommitted TK-320 edit
  was in the tree during every run; the harness reads the `self.check(` call-site lines live, `check_sites` in each run's `start` line).
  CPython 3.13.14, on-disk SQLite, `SetEngine` roaring, seed 20261206, 1000 users. Raw output (one jsonl per step, append-only, tracked):
  `benchmarks/results/tk228_lookup_2026-12-09_{s1smoke,s2,s3,s4,s5,s6,s7}.jsonl`. The `date` field inside each line says `2026-12-06`: it is
  stamped by the TK-314 `Log` helper, not by this run; the files' own mtime is 2026-12-10 04:03-04:37.
- Run order and wall: s1 smoke 4 s, s2 90 s, s3 198 s, s5 292 s (Confluence), s4 225 s, s6 660 s, s7 547 s; each rc=0 (`.scratch/2026-12-09b/tk228_run.status`,
  untracked). The step numbers are the plan's section 4 numbers.
- Alone-ness: no pytest/bench of this repo was running (Get-CimInstance at start: only the engine MCP servers of several repos and a
  `hawker_bot_v2.py`). **Not quiet:** the adhoc-microphone-array repo's `gate.sh` was running in the first minutes, and `wmic` is absent here so no CPU
  load figure was captured at the start or end of a run (the `load:` fields in the status file are empty). Rep-to-rep spread is up to +-30% on
  the first subject of a run (ghost: 0.62, 0.67, 1.07 s at f=0.01), so read timings as +-20%.
- Repeats: `--reps 3` (added to the harness this step): T0 and T1 are each run 3 times per subject; T0 in the tables is the MEDIAN of 3 (min-max in
  brackets); T1 details come from the median-wall repeat. The hook pass `c` runs once (one subject per label; it is 3-10x slower than a plain lookup).
  The hook pass was **not** run at f=0.1 (s6 is t0,t1 only) and s6 stopped at its 600 s budget after ghost, groupless and typical (`nested` and `heavy`
  logged `completed: false`).
- DEC-37 yardstick: one primary-key SELECT on the engine's connection, p50 of 2000: 74.5, 73.9, 68.8, 75.8, 88.4, 67.5 us across s2-s7 (call it ~75 us).
- Wrapper overhead `(T1-T0)/T0` ranges from -15% to +60% on Jira s2/s3 and is noise-dominated (negative values occur); it reached +145% only on the
  ghost of s4 (a 0.6 s lookup whose T0 reps were [0.61, 0.60, 1.04]). M1 shares are therefore read as indicative to a couple of points, and they are stable
  across 30+ subjects (0.894-0.912 in s2), which is the evidence that they are not wrapper artefacts.

### 6.2 Tables (READ from the jsonl above; generated by `.scratch/2026-12-09b/table.py`, untracked)

Columns: `ms/raw id` = T0 median over raw ids returned (nodes + markers); `T0/ref` = T0 median over the PK-SELECT p50; `W`, `U` and
`redundant = 1-U/W` from the hook pass (distinct `(type,name,rel)` sat keys: W summed per top-level check, U the union over the lookup);
`ceiling` = `check_share * redundant` (M4, an evaluation-weighted ESTIMATE of the saving, not a bound: section 3 limits 1-2; the column name is kept from the first draft).

**s2, Jira open, f=0.001 (31 subjects, T0/T1 on all, hook on one per label).** All 31 subjects: T0 median 0.439 s, range 0.059-0.550 s;
non-ghost ms/raw id median 0.155, range 0.079-0.209; check_share 0.894-0.912. Hook subjects:

| label | T0 s (min-max) | raw ids | visible | checks | check share | W | U | redundant | ceiling |
|---|---|---|---|---|---|---|---|---|---|
| ghost | 0.059 (0.058-0.061) | 292 | 0 | 2329 | 0.897 | 12573 | 4468 | 0.645 | 0.58 |
| groupless u44 | 0.199 (0.192-0.217) | 2524 | 971 | 5343 | 0.906 | 45404 | 9408 | 0.793 | 0.72 |
| typical u593 | 0.483 (0.408-0.494) | 3420 | 987 | 5854 | 0.902 | 46530 | 10347 | 0.778 | 0.70 |
| nested u608 | 0.437 (0.432-0.465) | 3428 | 987 | 5864 | 0.902 | 46569 | 10359 | 0.778 | 0.70 |
| heavy u652 | 0.328 (0.321-0.340) | 4144 | 995 | 6207 | 0.894 | 47747 | 11031 | 0.769 | 0.69 |

**s3, Jira open, f=0.01.**

| label | T0 s (min-max) | raw ids | visible | ms/raw id | T0/ref | checks | check share | W | U | redundant | ceiling |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ghost | 0.674 (0.621-1.074) | 813 | 0 | 0.829 | 9,115 | 21074 | 0.899 | 121017 | 41839 | 0.654 | 0.59 |
| groupless | 4.486 (4.327-4.807) | 22117 | 9240 | 0.203 | 60,702 | 49672 | 0.910 | 440102 | 89966 | 0.796 | 0.72 |
| typical | 4.920 (4.837-5.046) | 24121 | 9728 | 0.204 | 66,582 | 51157 | 0.909 | 459064 | 92388 | 0.799 | 0.73 |
| nested | 4.758 (4.540-4.894) | 30998 | 9774 | 0.153 | 64,384 | 55174 | 0.901 | 461511 | 99732 | 0.784 | 0.71 |
| heavy | 4.905 (4.448-5.191) | 38090 | 9839 | 0.129 | 66,378 | 59168 | 0.893 | 477442 | 107104 | 0.776 | 0.69 |

**s4, Jira scoped, f=0.01.**

| label | T0 s (min-max) | raw ids | visible | ms/raw id | T0/ref | checks | check share | W | U | redundant | ceiling |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ghost | 0.606 (0.599-1.036) | 811 | 0 | 0.747 | 8,807 | 21140 | 0.900 | 125144 | 41891 | 0.665 | 0.60 |
| groupless | 5.162 (4.967-5.188) | 9617 | 8 | 0.537 | 75,025 | 39730 | 0.937 | 464916 | 78871 | 0.830 | 0.78 |
| typical | 5.410 (5.184-5.478) | 26919 | 5725 | 0.201 | 78,635 | 47280 | 0.916 | 485566 | 88061 | 0.819 | 0.75 |
| nested | 5.210 (5.148-5.302) | 13828 | 1522 | 0.377 | 75,727 | 42769 | 0.932 | 495649 | 83348 | 0.832 | 0.77 |
| heavy | 5.274 (5.250-5.589) | 21956 | 4078 | 0.240 | 76,660 | 44950 | 0.926 | 513283 | 84065 | 0.836 | 0.77 |

**s5, Confluence open, f=0.01.**

| label | T0 s (min-max) | raw ids | visible | ms/raw id | T0/ref | checks | check share | W | U | redundant | ceiling |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ghost | 4.842 (4.057-5.332) | 17277 | 0 | 0.280 | 63,876 | 40682 | 0.945 | 495639 | 43379 | 0.913 | 0.86 |
| groupless | 5.095 (4.721-5.682) | 17720 | 339 | 0.287 | 67,215 | 41113 | 0.945 | 527072 | 44307 | 0.916 | 0.87 |
| typical | 6.324 (5.906-6.344) | 18161 | 447 | 0.348 | 83,430 | 41631 | 0.945 | 556432 | 45018 | 0.919 | 0.87 |
| nested | 5.958 (5.523-6.147) | 17974 | 354 | 0.332 | 78,599 | 41514 | 0.945 | 533426 | 44720 | 0.916 | 0.87 |
| heavy | 6.542 (6.315-6.752) | 19740 | 780 | 0.331 | 86,309 | 43346 | 0.946 | 637893 | 47281 | 0.926 | 0.88 |

**s6, Jira open, f=0.1 (T0/T1 only; hook not run).**

| label | T0 s (min-max) | raw ids | visible | ms/raw id | T0/ref | checks | check share |
|---|---|---|---|---|---|---|---|
| ghost | 17.494 (17.142-18.924) | 23015 | 8081 | 0.760 | 197,897 | 255047 | 0.903 |
| groupless | 41.300 (40.407-42.694) | 228730 | 88404 | 0.181 | 467,192 | 508300 | 0.900 |
| typical | 41.317 (40.746-42.079) | 242563 | 91154 | 0.170 | 467,385 | 517515 | 0.899 |

Build at f=0.1: 10.2 s replay, peak RSS 1042 MB (jsonl `build` line).

**s7, Jira open, f=0.01, group depth 3.**

| label | T0 s (min-max) | raw ids | visible | ms/raw id | T0/ref | checks | check share | W | U | redundant | ceiling |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ghost | 5.540 (3.928-5.770) | 813 | 0 | 6.814 | 82,077 | 22364 | 0.977 | 724217 | 39044 | 0.946 | 0.92 |
| groupless | 12.244 (11.744-12.817) | 30340 | 9315 | 0.404 | 181,399 | 55985 | 0.963 | 1492616 | 100923 | 0.932 | 0.90 |
| typical | 12.784 (12.416-12.785) | 31665 | 9764 | 0.404 | 189,400 | 58596 | 0.961 | 1453861 | 103910 | 0.929 | 0.89 |
| nested | 12.063 (11.949-13.268) | 30449 | 9382 | 0.396 | 178,713 | 56016 | 0.963 | 1468820 | 100894 | 0.931 | 0.90 |
| heavy | 12.527 (11.934-12.725) | 31738 | 9815 | 0.395 | 185,587 | 57471 | 0.961 | 1481726 | 102747 | 0.931 | 0.89 |

### 6.3 Call-site split (READ, `by_site` in every `tk228_subject` line)

Every subject in every run: site 1 (the per-type marker `check(... '*')`) fires 51 times (54 on Confluence) and is the only other site that fires; the
rest, 99.7-99.9% of check calls, are site 4 (the walk's per-candidate check). **Site 2 (the excluded-shape probe) never fired and `markers` = 0
in every run**: the TK-314 open and scoped worlds hold no wildcard-marked result. Walk-check p50 is 23.6-81.3 us across the 31 subjects of s2 and 23.6-110.6 us across s2-s7 (per run: s3 33.5-81.5, s4 45.4-97.2, s5 87.0-110.6, s6 41.4-69.4, s7 23.7-79.3; the 23.6 and 29.3 first quoted here were the ghost and the first groupless subject only); marker-check p50 5.0-22.9 us (about 5 us on the ghost and the first groupless of s2).

### 6.4 Observations (READ unless marked)

1. **`check` is 89-95% of lookup wall** (Jira 0.89-0.94, Confluence 0.945, d=3 0.96-0.98), stable across scale and subjects. It is the walk site.
2. **The redundant fraction of `sat` evaluations is 0.77-0.83 on Jira (0.65-0.67 on the ghost), 0.91-0.93 on Confluence, 0.93-0.95 at group depth 3.** It is flat
   across scale where measured (Jira open: 0.769-0.793 at f=0.001, 0.776-0.799 at f=0.01), so it is not the cause of any superlinear degradation. Distinct
   sat keys per check (`W / checks`) are 7.7-9.0 on open Jira non-ghost subjects, 10.3-11.7 on scoped Jira and 5.4-5.9 on Jira ghosts, 12-15 on Confluence, 25-32 at d=3: the chain depth a shared memo would amortise.
3. **Cost per raw id is flat in scale** for the open Jira world: 0.17-0.21 ms for the groupless and typical subjects present at both f=0.01 and f=0.1 (the s3 nested and heavy subjects are 0.15 and 0.13 ms, so 0.13-0.21 across them) (T0 4.5-4.9 s at f=0.01, 41 s at f=0.1; raw ids 22-24k and 229-243k). R6's "lookup degrades ~2.5x from
   scale 400 to 1600 while `check` stays flat" is a figure in lookups per second per CALL (READ `benchmarks/results/R6_PROFILE_2026-08-17.md` section 1 table). It is **reproduced in shape**: T0 grows
   from about 4.9 s (f=0.01) to 41 s (f=0.1) while the time per `check` call stays flat (`check_s / check_calls`: 46-95 us at f=0.01, 70-81 us at f=0.1, same order). The growth is result size, which is **linear, not superlinear**,
   with a constant of ~0.2 ms per raw id (0.13-0.54 on the other worlds; 0.40 at d=3). (An earlier draft said "NOT reproduced"; that misread R6's unit.) Ghosts are the exception: 0.8 ms per raw id at f=0.01 because they
   return only 813 ids for 21k checks.
4. **Checks per raw id is 1.5-4.1 for non-ghost subjects (raw ids over checks 0.24-0.67; the 4.1 is s4 groupless, 3.1 s4 nested, the rest 1.5-2.5) and 2.4-27.5 for ghosts** (the s3 ghost row: 21k walk checks for 813 ids, 25.9): on Jira at f=0.01 the
   walk's candidate set is far larger than the answer for a subject whose group chain reaches little (REASONED: a candidate-pruning remedy would help ghosts and low-visibility subjects only). The ghost is not always
   a subject that sees nothing: at f=0.1 `ghost0` returns 23015 raw ids, 8081 of them visible (11.1 checks per raw id), so the label is a seed property of the generator, not a visibility guarantee.
   Visibility does not change the cost: scoped groupless returns 9617 raw ids with 8 visible and costs 5.2 s, the same as a 9728-visible typical user.
5. **Lookup is 5 s (Jira f=0.01), 6 s (Confluence), 12 s (d=3), 41 s (Jira f=0.1)** for a subject whose answer has 10^4 to 2.4x10^5 ids; the smallest realistic case
   (f=0.001, 2.5k ids) is 0.2-0.5 s.

## 6b. Answers (REASONED from section 6, labelled; the numbers are READ above)

**Q1. What fraction of lookup's check work is redundant?** Of `sat` evaluations, 77-83% on Jira, 91-93% on Confluence, 93-95% at group depth 3
(65-67% for a ghost); flat in scale from f=0.001 to f=0.01 (hook not run at f=0.1). Combined with `check` being 89-95% of wall, the evaluation-weighted ESTIMATE (M4, REASONED) of the saving
from perfect sharing is 0.69-0.78 of lookup wall on Jira (0.59-0.60 for ghosts), 0.86-0.88 on Confluence, 0.89-0.92 at d=3, i.e. about a 3.2-4.5x
speed-up on Jira, 7-8x on Confluence, 9-12x at d=3 (`1/(1-estimate)`). **It is an estimate, not a bound and not a forecast:** it counts evaluations rather than seconds (so a prototype
that beats it is not a measurement fault: the repeated keys may be the heavier ones), ignores cycle taint (section 3 limit 1), and leaves the per-check fixed cost, which this harness does not isolate.
A proxy for that fixed cost: the marker check (`check(..., t, '*')`, 51-54 per lookup) has a p50 of 5.0-22.9 us against a walk-check p50 of 23.6-110.6 us (the walk p50 is 23.6-81.3 us across s2 alone;
per run the marker p50 is 8-39% of the walk p50). Charging every check at its run's marker p50 gives 6-26% of T0 on non-ghost subjects (median 15%; 6-21% on s3-s7), 3-62% on ghosts
(READ from the jsonl, `.scratch/2026-12-09b/tk228_fix_r1_calc.py`, untracked). The marker check is itself a (shallow) evaluation, so this over-states the true fixed cost; read it as a generous bound on what sharing cannot touch.
Against it, the estimate's 69-92% already leaves 8-31%, so the two are consistent. A realistic expectation is about half the estimate's gain (UNVERIFIED: only a prototype measures it).

**Q2. Does lookup breach DEC-37's absolute bar?** DEC-37 fixed the method (milliseconds scaled to DB query latency), not the multiple: "the exact bar ... is to be proposed,
measured and confirmed with the owner", and nothing in `docs/decisions/` has since fixed one, so no breach can be claimed against a number that does not exist. What
is measured: the yardstick is ~75 us (PK SELECT). Per lookup, T0 is 61-189 thousand times that for non-ghost subjects at f=0.01 (5 s Jira, 6 s Confluence, 12 s at d=3), 198-467 thousand at f=0.1 (17-41 s; 467 thousand for the non-ghost subjects), and 793-7,383x
at f=0.001 (`lookup_over_ref`, every s2 subject). Per raw id it is 0.08-0.54 ms on every non-ghost run, i.e. **about 1-8 yardstick queries per returned id (each run against its own reference), typically 2-3 on open Jira**
(1.1-2.8 at f=0.001, 1.7-2.8 and 1.9-2.0 at f=0.01 and 0.1, 3.8-4.6 Confluence, 2.9-7.8 scoped, **5.8-6.0 at d=3**: 0.40 ms over s7's 67.5 us, about 6, not 4-5); a ghost
costs 3-101 yardstick queries per id (3-11 on all but the d=3 ghost). Under any plausible per-lookup multiple (say <=1000x ~= 75 ms) lookup breaches at every size measured except the ghost at f=0.001 (59 ms);
under a per-id bar of 1 query it is 2-3x over on Jira f=0.01 and f=0.1, about 4-5x over on Confluence, 3-8x on scoped Jira and about 6x at d=3.
**The proposal for the owner** (not decided here): bar a lookup per returned id (cost grows with the answer, which an index cannot avoid) at <=1 yardstick query per
id, plus a first-page latency bar if the API pages. Caveats: SQLite on this laptop, the set engine is in memory so `check` issues no SQL (section 3 limit 6), and
DEC-37's bar concerns the graph index's operations; the graph-index `lookup` was not measured here.

**Q3. Which remedy do the numbers support?**
- **Two-tier memo: SUPPORTED** as the first step. It targets the 77-95% redundant evaluations behind the 89-96% of wall that is `check`; the cost is linear in result size with
  a flat constant, so a constant-factor cut applies at every size. The evaluation-weighted estimate (3-12x) would bring Jira per-id cost to about 0.06 ms if it holds (about one yardstick query; it is an estimate, not a bound), the
  only remedy in the list that can reach the proposed per-id bar. It does not change the lookup's O(result size) shape.
- **Marker / visibility index: NOT SUPPORTED by these worlds.** `markers` = 0 everywhere, site 2 never fired, and the marker loop is 51-54 of 20k-500k checks (0.1-0.3%).
  TK-314's attribution of cost to "wildcard-marked objects" is about the walk candidates, which is the same site 4. (A world with real wildcard markers is untested.)
- **Bounded walk / candidate pruning: NOT YET SUPPORTED, possibly useful for low-visibility subjects.** 24-67% of walk checks yield a raw id for non-ghost subjects
  (raw ids over checks; 1.5-4.1 checks per raw id), but about 96% of the Jira f=0.01 ghost's walk checks yield none (813 ids for 21k checks), and cost does not follow visibility. No measurement says how many
  rejected candidates are decidable without a check (UNVERIFIED). Revisit only after the memo is measured.
- **Paging** (a `limit` / continuation on lookup) is the only thing that bounds absolute per-lookup time at tenant size (even about 0.06 ms x 240k ids = 14 s, if the estimate holds); it is an API
  decision and belongs with the owner's DEC-37 bar, not with this performance row.
- **None:** not supported; 5-41 s lookups are linear in answer size with ~80-95% of evaluations repeated.

**What the memo's correctness argument must cover** (REASONED; section 5 is the design):
1. *Root independence.* A promoted entry must equal what a fresh `check` of that key would return from any root. If no in-stack hit is reachable this holds trivially and the assertion guards it; otherwise the promotion rule (`low` still infinity, every consulted entry itself shared) must
   be proved to imply it, including for entries computed under `but not` (the audit's counterexample, now refused by both parsers).
2. *The fast-path claim (restated, fix round 2).* That no in-stack hit is reachable on an admitted schema and store (ASK-1 refusal, `_validate_stratified_negation`, TK-320 removing the ruleset-less engine) is UNVERIFIED until
   TK-228a step 1; the prototype must count promotions against evaluations and show promotions = evaluations on these worlds, and carry a fail-closed assertion (or fresh-`check` fallback) on any in-stack hit. There are no 'oracle-only cyclic schemas' to be right on.
3. *Key completeness.* `(type, name, rel)` is the harness's key; the memo key must carry everything `sat` reads: the subject, the star/wildcard-closed `MemberSet` parts (`pos`/`stars`/`neg`),
   the instance (`inst_memo`) memo, the implicit-key relations.
4. *Lifetime and snapshot.* The shared memo lives for one `lookup` only (interner ids are stable only within one read, N7), and the lookup must see one consistent store state for its whole duration;
   today each candidate check reads fresh, so say whether concurrent writes during a lookup are excluded, and if not, that sharing cannot return a mixture a fresh check could not.
5. *Equivalence evidence.* Shared lookup equals per-candidate lookup on the `test_lookup_oracle.py` grid and the hypothesis campaign, with a sabotage that disables the in-stack-hit assertion and turns the white-box cyclic-AST test red, plus the refusal pin for the cyclic shapes.
6. *Lean correspondence.* `check` answers unchanged; the mapped anchors (`SetEngine.check.sat`) must resolve; `CORRESPONDENCE.md` section 7 entry; full gate including `lean`.
7. *Memory.* The memo is bounded by U: 0.04-0.11 M keys at f=0.01 (Jira/Confluence), ~10x at f=0.1 by extrapolation (UNVERIFIED; U not measured there); peak RSS was already 1042 MB at f=0.1.

## 6c. Proposed follow-up row (not created; for the coordinator to file)

**Title:** TK-228a: set-engine `lookup` per-lookup shared memo (taint machinery only if step 1 finds an in-stack hit reachable), prototype behind the oracle grid, then measure against the 3-12x evaluation-weighted estimate

**Body:** TK-228's measurement is in `docs/tk228-lookup-measurement-2026-12-09.md` section 6: 77-95% of `sat` evaluations in a lookup are repeats, `check` is 89-96% of lookup wall,
the cost is ~0.2 ms per raw id, linear in result size (5 s at 24k ids, 41 s at 243k). Build the section 5 design (a per-`lookup` `shared` memo; taint-aware promotion, i.e. promote only entries with `low` infinity whose consulted entries were all shared, is built ONLY if step 1 finds an in-stack hit reachable). Done when: (a) step 1 establishes whether an in-stack `sat` hit is reachable on an admitted schema and store (if none, the taint machinery is dead code and the design is a shared memo plus a fail-closed assertion or fresh-`check` fallback); a refusal pin for the cyclic shapes and a differential test show shared == per-candidate lookup on the
`test_lookup_oracle.py` grid and the hypothesis campaign; (b) a sabotage that disables the in-stack-hit assertion turns the white-box cyclic-AST test red (round 1's three-relation `P: x` pin is withdrawn, fix round 2); (c) `benchmarks.tk228_lookup_measure` (`--reps 3`) re-run on s3/s5/s7 shows
the real speed-up against the 0.69-0.92 evaluation-weighted estimate (an estimate, not a bound: beating it is possible and is not a harness fault), and promotions == evaluations on these worlds; the harness's own key-granularity guard (fix 6) must be green first, and the hook-independent memo-at-return control (section 3 item 4c, landed in fix round 4 and seen red under `depth2`) must still be green; (d) `CORRESPONDENCE.md` section 7 entry and the full gate with `lean`. Not in the row: paging
(an owner API decision tied to the DEC-37 bar, which still has no multiple) and the marker index (not supported by the data). Owner question to raise with it: the DEC-37 multiple; this doc proposes <=1 yardstick query per returned id.

**Still owed (DEC-37, not done by TK-228's measurement step).** DEC-37 concerns the graph index's per-operation latency, to be proposed, measured and confirmed with the owner on TK-228; the row's 2026-12-07b next action asks for graph check, lookup and build measured against the yardstick on SQLite AND PostgreSQL. This step measured the SET engine's `lookup` on SQLite only; the PK-SELECT yardstick and the per-id bar are a proposal for the owner. The graph-index measurements and the PostgreSQL leg are owed, on TK-228 itself or on a row beside TK-228a, so that closing TK-228 on the memo does not drop them (coordinator: file or comment).

## 7. Corrections

2026-12-10 (measurement step): (1) the plan said each timing is a single run; the harness now repeats T0 and T1 `--reps 3` (default) and reports the median, so
section 4's durations were REASONED and the real ones are in 6.1 (the whole sequence took about 34 minutes, s6 hit its 600 s budget). (2) The status line above is superseded: section 6 now holds measurements.
(3) Sections 2-5 are unchanged; section 5's counterexample and pins stay owed.

2026-12-10 (fix round 1, answering `docs/tk-228-verify-2026-12-09.md` round 1; each item applied, none argued away): (1) 6.4 item 3 reworded: R6's 2.5x is lookups/s per call, reproduced in shape, growth linear in result size.
(2) 6.3 and Q1 walk-check p50 range corrected to 23.6-81.3 us (s2) and 23.6-110.6 us (s2-s7); Q1's fixed-cost bound recomputed from per-run marker/walk p50 (6-26% of T0 non-ghost, not the "0.25 s of 5 s" first written).
(3) Q2 ranges corrected (f=0.1 included, f=0.001 is 793-7,383, d=3 is about 6 yardstick queries per id). (4) Q3 and 6.4 item 4: non-ghost raw/checks 0.24-0.67, checks per raw id 1.5-4.1; f=0.1 `ghost0` is not invisible.
(5) M4 relabelled an evaluation-weighted ESTIMATE in sections 2, 3, 6.2, Q1 and the 6c row. (6) Harness key-granularity guard added and seen to fail (section 3, item 4b). (7) Section 5 carries the descendant-rooted-cycle taint gap and the
three-relation pin. (8) 6c carries a "Still owed (DEC-37)" paragraph. Nothing in `src/`, the jsonl results, floors or goldens changed.

2026-12-10 (fix round 2, answering `docs/tk-228-verify-2026-12-09.md` round 2; each item applied): (1) the three remaining ceiling readings (Q3, the paging bullet, the 6c title) reworded as the evaluation-weighted estimate.
(2) The cycle-taint design is restated after ASK-1: both parsers refuse the audit's pair and `_validate_stratified_negation` refuses it through stored tuples, TK-320 (DEC-29) removes the ruleset-less engine; TK-228a step 1 establishes whether any in-stack hit is reachable,
else the design is a shared memo plus a fail-closed assertion; round 1's `P: x` pin withdrawn (section 3 limit 1, section 5, 6b items 1, 2 and 5, 6c (a)-(b)). (3) Harness depth guard `W > checks` added and seen to fail under `rootonly` (section 3 item 4c); item 4b updated with the `U=51 < 680` result. (4) 6.4 item 3 range qualified.
Nothing in `src/`, the jsonl results, floors or goldens changed.

## 8. BUILD (2026-12-10, session 2026-12-10a): the per-lookup shared memo landed in `src/`, UNCOMMITTED pending a verifier

Provenance: READ = a command output or file read first-hand this session; REASONED = my inference; UNVERIFIED = not checked.
The measurements below were taken on a LOADED machine (other agents were running pytest, gates and audio jobs the whole time; the DEC-37 yardstick
read 365-632 us in these runs against 67-88 us in section 6.1), so read absolute seconds as inflated and read only the paired ratios.

### 8.1 Step 1 (does the taint machinery earn its keep?) - answer (corrected in fix round 1): the rule fires on admitted TTU cycles but never changes an answer there; it stays as a fail-closed belt

- READ: `src/zanzibar/setengine/engine.py::SetEngine._lookup` run with a `_LookupShared` (`benchmarks/tk228_lookup_measure.py` pass `s`) on the three recorded worlds (Jira open f=0.01, Confluence f=0.01, Jira d=3; none has a cycle), 15 subjects:
  `shared_unpromoted` = 0 on every subject, and `shared_promoted` = `shared_memo_keys` = U of section 6.2 (s3: 41839, 89966, 92388, 99732, 107104; s5: 43379, 44307, 45018, 44720, 47281;
  s7: 39044, 100923, 103910, 100894, 102747). That is the measured U of the hook pass, reproduced by an independent mechanism: every key evaluated is promoted, none is held call-local, i.e. no in-stack hit and no call-local memo hit occurred on these cycle-free worlds
  (`benchmarks/results/tk228_lookup_2026-12-10_after_s{3,5,7}.jsonl`).
- READ: `tests/test_tk228_lookup_shared_memo.py::test_shared_lookup_equals_fresh_sweep`, 16 parametrizations (four corpora x both `SetOps` x two seeds, 25 random add/remove steps each, every subject candidate each step): `shared.unpromoted == 0` after every lookup and walk == `_lookup_sweep` (whose checks use the public `check`, a fresh memo each). These corpora have no stored cycle.
- READ (verifier probe, re-pinned by `::test_admitted_ttu_cycle_fires_the_rule`, both `SetOps`): an ADMITTED stored TTU parent cycle (`folder b parent a`, `a parent b`, `w parent a`, `u viewer w`; boolean schema) gives `promoted 9 unpromoted 2`; every shared answer equals a fresh `check` in three key orders and the lookup equals the sweep.
- REASONED, corrected: the earlier text here said the cycles that make the rule fire are refused at admission, so it is dead code. Only the NEGATIVE ones are (ASK-1 for schema reference cycles, `_validate_stratified_negation` for recursion through `but not`); positive stored TTU cycles are admitted and fire the rule. There the naive memo is harmless too (verifier fuzz, fix round 1 above), so the rule does not change an answer today. I kept it, as a single integer `taint` in `SetEngine._check_eval`, rather than deleting it or asserting: it is 6 lines, costs one integer add per in-stack or call-local hit, and a future relaxation of the refusals (a reachable negative cycle) then degrades to the old per-check memo for the affected frames instead of returning a root-relative answer. Hot-path cost of the extra checks: inside the lookup times below (not separately measured, REASONED negligible against the 3x gain).
- The verifier's descendant-rooted-cycle gap (section 5): the counter is not reset when a frame exits, it is compared across the frame's whole subtree (`taint == taint_in`), so a cycle rooted at a descendant also keeps the ancestors call-local. READ since fix round 1: `::test_call_local_hit_blocks_promotion` and `::test_admitted_ttu_cycle_fires_the_rule` drive cycles rooted below the checked key (`r` over `a`<->`b`), and `::test_cyclic_ast_stays_call_local` the audit's pair.

### 8.2 What changed (READ, `git diff src/zanzibar/setengine/engine.py`)

`SetEngine.check` keeps its validation and calls `SetEngine._check_eval(None, ...)`, which holds the unchanged closures (`sat`, `sat_expr`, `direct_leaf`, `member_via_usersets`, `ttu_leaf`, moved from `SetEngine.check.*` to `SetEngine._check_eval.*`; the anchors in
`formal/CORRESPONDENCE.md` were renamed and `formal/correspondence_anchor_pin.txt` regenerated after re-reading rows 278 and 280). `lookup` validates the subject once and calls `SetEngine._lookup(..., _LookupShared())`; every confirming check inside it goes through
`SetEngine._lookup_check(shared, ...)`, which keeps the per-call `refuse_undeclared_object` and shares `shared.memo` and `shared.inst_memo`. The promotion rule is `taint == taint_in` at a frame that the lowlink guard would memoize. The public `check` and `expand` are unchanged.
`lookup` no longer calls `self.check`, so the harness's `t1` and `c` passes (which patch `SetEngine.check`) measure nothing on this engine: they are the pre-TK-228 instruments, kept for the baseline, and `lookup_check_sites()` returns `{}` now.

### 8.3 Equivalence evidence (READ, exit codes from files under `.scratch/2026-12-10a/`)

- `tests/test_tk228_lookup_shared_memo.py`: 21 passed after fix round 1 (18 before). Sabotage (naive shared memo: `if shared is not None and taint == taint_in:` -> `if shared is not None:`): `test_cyclic_ast_stays_call_local` RED with `AssertionError: ('y', {'x': False, 'y': True}, {'x': False, 'y': False})`, `1 failed, 17 passed`, the audit's counterexample reproduced; restored, `18 passed`. The differential test stays green under that sabotage by design (its corpora have no cycle), so the cyclic test guards the rule on the hand-built AST. Fix round 1 sabotages, one at a time on `SetEngine._check_eval.sat`, each restored (engine.py sha256 equal before and after, `.scratch/2026-12-10a/tk228_fix1_sab.log`, `tk228_fix1_sab2.log`): (a) drop the `taint += 1` on a call-local memo hit: `::test_call_local_hit_blocks_promotion` RED, `AssertionError: {('folder', 'c', 'viewer'): False}`, 1 failed 19 passed (the verifier found this half UNGUARDED; it is guarded now, by memo contents and counters, because answers cannot show it: every admitted cycle is positive); (b) drop the in-stack `taint += 1`: `::test_cyclic_ast_stays_call_local` RED with the audit's `('y', {'x': False, 'y': True}, {'x': False, 'y': False})`, and `::test_admitted_ttu_cycle_fires_the_rule` RED, `the admitted TTU cycle did not reach an in-stack hit` (2 failed, both `SetOps`); (c) `lookup` reusing one `_LookupShared` kept on the engine: `::test_shared_memo_is_per_lookup` RED, `assert 1 not in {1}`, 1 failed 20 passed.
- Per-file runs of every test module that reaches `SetEngine.lookup` (list in `.scratch/2026-12-10a/lookupfiles.txt`; status in `.scratch/2026-12-10a/tests.status`): the builder's recorded run (`.scratch/2026-12-10a/tests.status`, one line per module, each rc=0, e.g. `tests/test_lookup_oracle.py rc=0 55 passed`, `tests/test_hypothesis.py rc=0 42 passed`, `tests/test_lookup_hypothesis.py rc=0 18 passed`, `tests/test_tk126_ttu_target_name_collision.py rc=0 58 passed`) is READ by the verifier only for two modules; the rest is UNVERIFIED by a second agent until the integration gate (8.6) runs.

### 8.4 Before/after (READ, `benchmarks/results/tk228_lookup_2026-12-10_*.jsonl`; `--passes t0` (+ `s`), `--reps 3`, medians, one subject per label)

PAIRED, Jira open f=0.01 (s3 world), the old engine run from a copy of HEAD's `src/` (`PYTHONPATH=.scratch/2026-12-10a/src_before`) alternating with the new one, two rounds, same load conditions to the extent a shared laptop allows:

| subject | before r1 | after r1 | before r2 | after r2 | speed-up r1 / r2 |
|---|---|---|---|---|---|
| ghost (813 raw ids) | 4.24 s | 2.38 s | 4.89 s | 2.28 s | 1.8x / 2.1x |
| groupless (22117) | 15.39 | 6.38 | 20.46 | 4.87 | 2.4x / 4.2x |
| typical (24121) | 17.24 | 7.38 | 22.09 | 5.74 | 2.3x / 3.8x |
| nested (30998) | 19.46 | 6.44 | 22.22 | 5.73 | 3.0x / 3.9x |
| heavy (38090) | 22.93 | 6.76 | 22.30 | 5.96 | 3.4x / 3.7x |

So about 2.3-4.2x on non-ghost Jira subjects (2x on the ghost): the section 6b evaluation-weighted estimate for this world was 3.2-4.5x (0.69-0.78 saving), so the result lands at or just below its low end, which is what the 6b "realistic expectation of about half the estimate's gain" (UNVERIFIED then) did not forecast; read it as consistent with the estimate. The spread between rounds (2.4x vs 4.2x on groupless) is load noise, not a property of the change.

UNPAIRED (before and after in two different load periods, so INDICATIVE ONLY; the before runs were the slower, loaded ones), `after` is `--passes t0,s`:

| world | before T0 (s) | after T0 (s) |
|---|---|---|
| s5 Confluence f=0.01, five subjects | 28.7-33.0 | 2.46-2.92 |
| s7 Jira d=3 f=0.01, four non-ghost subjects | 74-99 | 4.36-4.49 |

These ratios (about 11-13x and 17-22x) are larger than the paired Jira ones and larger than section 6b's estimate (7-8x and 9-12x); the load difference between the two periods inflates them. Against the quiet section 6 timings of 2026-12-10 (Confluence 5.1-6.5 s, d=3 12-13 s) the after runs are 2.0-2.5x and 2.7-2.9x. REASONED: the true speed-up on a quiet machine is somewhere between those two readings; UNVERIFIED until a quiet re-run.

### 8.5 DEC-37 yardstick (the owner has NOT ruled on the multiple; nothing here claims it accepted)

Per raw id, after the change: 0.16-0.31 ms (Jira f=0.01 non-ghost, paired runs, loaded; 0.135-0.163 ms on Confluence and d=3 in the unpaired after runs). Against the quiet yardstick of section 6.1 (about 75 us per primary-key SELECT) that is about 2.1-4.1 yardstick queries per returned id on Jira and 1.8-2.2 on Confluence and d=3; against the loaded same-run yardsticks
(365-564 us) it is 0.2-0.5, which is not a fair reading (the yardstick inflated with the load, the set engine's in-memory lookup less so). The proposed bar of <=1 yardstick query per id is therefore NOT met by this change on the quiet yardstick (it would be on the loaded one by accident), and a ghost still costs 2.8-2.9 ms per raw id (about 37-39 yardsticks).
The cost stays linear in result size; a paged lookup (an owner API decision) is the only thing that bounds it.

### 8.6 Still owed / next

- The full gate (`lean` among the phases: CORRESPONDENCE.md and the anchor pin changed) is the integration agent's, not run here. `python formal/conformance/anchor_check.py` (rc=0, 885 anchors resolved) and `formal/conformance/claim_rot.py --check` (rc=0 after `--generate`) were run here.
- A quiet re-run of s3/s5/s7 with `--reps 3` would settle the unpaired ratios.
- Owner question, unchanged: the DEC-37 multiple.

- **Fix round 2 long-module run (2026-12-10, first-hand READ, `.scratch/2026-12-10a/f2/summary.txt`, one module per command, rc without a pipe).** With the TK-228 shared memo in `SetEngine._check_eval.sat` / `SetEngine.lookup`, all rc=0: `tests/test_tk155_store_expand.py` 14 passed; `tests/test_lookup_hypothesis.py` 18 passed (18m34s); `tests/test_tk156_lookup_filter.py` 10 passed; `tests/test_parity_engine.py` 19 passed; `tests/test_tk126_ttu_target_name_collision.py` 58 passed; `tests/test_matrix.py` 17 passed; `tests/test_lookup_oracle.py` 55 passed; `tests/test_hypothesis.py` 42 passed (carries TK-322's edits too). Not the full `verify.sh` gate; the integration agent owns that.
