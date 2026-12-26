# TK-331: where gate time goes, and tiers of gates (plan, 2026-12-23)

FROZEN 2026-12-26 (session 2026-12-26a): TK-331 closed; below, the plan as it stood

**ACTIVE-PLAN, opened 2026-12-23 (session 2026-12-22a), for `TK-331`. The body is provenance, not a living status.**
Live state is the task row (`context-engine task show TK-331`). Corrections append **dated at the top**, never edited
into the body. Freeze when the row closes. Owner word: `DEC-41` ("changing up the gates or running it less often or
having tiers of gates might help"), on top of `DEC-33` and `DEC-34`.

Author: planner agent (claude-opus-5-6). Nothing is built, and no pytest or gate phase was run. Labels: **READ** =
taken first-hand on 2026-12-23 from the ledger, a log, the code or the GitHub API; **PROBED** = a small script run
first-hand; **REASONED** = inference; **UNVERIFIED** = not checked. Laptop times are local (+0800).

**Hard limits:** no floor lowered; a lighter tier never reports the full gate COVERED; nothing passes by skipping;
every phase stays owed before a push.

## 0. The answer in short

1. **The tests lane is the gate.** In the last two-lane gate (2026-12-11, 7246 s) the tests tiles were busy 96% of the
   time and the lean/conformance lane 57%. Conformance is not what we wait for.
2. **The suite is slower, and so is the laptop.** On GitHub's clean machines the worst tile went from 379 s
   (2026-12-07) to 1718 s (2026-12-11). On the laptop on 2026-12-14 the same commit took about 4.8 times GitHub's time.
3. **About 22% of gate time since 2026-12-01 went into runs that ended red**. Since 2026-12-07 about two thirds of
   that was not our code: Windows failing to start processes, false alarms in the read-scope guard, and killed runs.
4. **Recommended:** stop the false reds, record per-test time in every gate run, cut the few very long tests, then
   add two lighter tiers (`fast` per commit, `core` at an integration that is not pushed). The full gate is unchanged
   and is owed before every push.

## 1. Where the time goes

### 1.1 Sources and method

- `.gate-runs/ledger.tsv`: read by `.scratch/tk331/led.py`, `camp.py`, `more.py` and `red2.py` (gitignored; the
  figures are here). `dur_s` is the whole phase, including collection.
- **Overlap** means overlap between rows of THIS ledger. It cannot see other repos' work on the laptop, so "alone"
  below never means "idle box".
- GitHub: step times from the public API, with no token. Each tile has its own machine, so these are the only
  uncontended figures. One run per commit, so machine-to-machine spread is included.
- Collection and start-up cost per tile, `dur_s` minus pytest's own time, since 2026-12-01 (READ): conformance median
  7 s, tests median 11 s. Splitting into more tiles is therefore cheap.

### 1.2 Per phase, green runs on the laptop (READ, seconds)

| phase | 2026-12-01 to 12-10: n, min / median / max | 2026-12-11: n, min / median / max | 2026-12-14: every green run |
|---|---|---|---|
| lean | 32, 63 / 116 / 318 | 7, 75 / 286 / 426 | 281, 617, 1247 |
| records (new 2026-12-11) | none | 1, 122 | 146, 240, 385 |
| conf-tile:1/5 | 24, 186 / 252 / 407 | 6, 220 / 667 / 1957 | 683, 880, 2088 |
| conf-tile:2/5 | 24, 167 / 291 / 678 | 5, 172 / 517 / 1147 | 544, 700, 1519 |
| conf-tile:3/5 | 24, 344 / 452 / 2983 | 5, 428 / 1109 / 3046 | 1276, 1321, 1706 |
| conf-tile:4/5 | 23, 257 / 347 / 669 | 6, 251 / 890 / 1811 | 382, 688, 1149 |
| conf-tile:5/5 | 23, 254 / 311 / 516 | 6, 282 / 717 / 1529 | 676, 689, 1377 |
| tests-tile:1/4 | 21, 444 / 571 / 1043 | 5, 735 / 2136 / 3123 | 1601, 4076, 5711 |
| tests-tile:2/4 | 19, 327 / 547 / 2378 | 4, 1079 / 2215 / 3902 | 1074, 2805 |
| tests-tile:3/4 | 18, 428 / 604 / 2224 | 3, 1205 / 3396 / 3563 | 1760, 3096 |
| tests-tile:4/4 | 18, 665 / 774 / 2275 | 4, 1180 / 1602 / 5120 | 1926, 2699 |

The records phase also ran in 628 s (2026-12-12), 555 s (2026-12-22) and 719 s (2026-12-23), against 122 s at its
best: the same small job, up to 6 times slower on a busy box.

### 1.3 The same tiles on GitHub (READ, seconds)

| commit, date (UTC) | lean | conf 1 to 5 | tests 1 to 4 | wall |
|---|---|---|---|---|
| 9ab3721, 2026-12-06 | 151 | 157, 134, 166, 239, 134 | 233, 272, 383, 332 | 543 |
| 4aadbb5, 2026-12-07 | 254 | 90, 89, 178, 249, 138 | 250, 340, 242, 379 | 710 |
| 75009f8, 2026-12-07 | 178 | 119, 102, 167, 238, 126 | 317, 235, 244, 326 | 580 |
| c0d5555, 2026-12-11 | 285 | 125, 113, 232, 184, 184 | 469, 548, **1718**, 277 | 1748 |
| ef03b0d, 2026-12-14 | 158 | 186, 125, 198, 111, 154 | **1018**, 299, 622, 355 | 1041 |

- **The tests total went from 1122 s (75009f8) to 3012 s and 2294 s; conformance did not move** (752, 838, 774 s).
- What changed in between: TK-312 let the graph index accept the Confluence schema, so several tests gained a graph
  leg (2026-12-08/09); TK-322 widened the random generators (2026-12-10). REASONED: these are the cause.
- One slow tile among quick ones means **one test, or very few, takes most of it**. Which ones is UNVERIFIED. Suspects:
  - `test_irrelevant_alternatives.py::test_iia_confluence_runs_four_way_and_catches_a_set_side_flip` and
    `test_lookup_oracle.py::test_lookup_oracle_atlassian_confluence_world_prefix_four_way`. Both sat in tile 3 on
    2026-12-14. `docs/tk312-scc-fixpoint-plan-2026-12-08.md` records the two modules' four Confluence tests at 4413 s
    on a loaded laptop.
  - `test_hypothesis.py::test_atlassian_world_pool_parity[confluence]` (tile 1 on 2026-12-14) and
    `::TestRecursiveParityMachine`. Their examples are random, so their time varies from run to run.
- Random examples also explain part of the spread: tests-tile:1/4 took 1601, 4076 and 5711 s on 2026-12-14.

### 1.4 Lanes and waiting (READ)

| gate | wall | lean + conf lane busy | tests lane busy | nothing running |
|---|---|---|---|---|
| 2026-12-11 21:50, two lanes, no reds | 7246 s | 4108 s (57%) | 6968 s (96%) | 26 s |
| 2026-12-14 14:17, two lanes | 14531 s | 6518 s (45%) | 14237 s (98%, 1561 s red) | 58 s |
| 2026-12-14 18:28, **one lane** | 16757 s | 4441 s | 12022 s (1551 s red) | 54 s |

- **Almost no time is lost between phases.** The waiting is the short lane standing idle while the tests lane runs: 3138 s on
  2026-12-11.
- The 2026-12-14 18:28 gate ran all tests tiles first, then lean and conformance, so the overlap TK-319 built was not used.
- **Two lanes saved only about 9%.** Serial, earlier on 2026-12-11: 7798 s of tiles + 75 s lean + 122 s records = 7995 s;
  two-lane: 7246 s. Overlapped conformance took 3729 s against 1408 s serial. The trees differ slightly and the box load
  is unknown, so treat 9% as rough.
- The CPU is an i7-1365U: 10 cores, of which 2 are fast (the split is REASONED from the model), 12 logical. REASONED:
  12 logical CPUs are not 12 lanes.

### 1.5 Why conf-tile:3/5 took 1706 s on 2026-12-14

**Two causes. The first is solid; the second is inferred.**

1. **The tile is heavier (READ).** Tiles take every fifth test in collection order. Since 2026-10, when the suite reached
   1246 tests, tile 3 has taken a median 1.4 times its siblings' mean, and 1.7 to 1.9 times at the latest sizes. GitHub
   agrees: 1.53 on 2026-12-11 and 1.37 on 2026-12-14. It holds two of the exhaustive small-scope cells
   (`test_conformance_enum.py`: `boolean_exclusion`, `two_stratum_cascade`), one object-star cell and one state cell.
   The gate runbook already names that file as the slow one. Which cell dominates is UNVERIFIED.
2. **The box was slower during that half hour (REASONED).** Siblings averaged 613 s, so 1.4 to 1.9 times gives 860 to
   1165 s. The remaining 540 to 850 s is not explained by content; those tests are exhaustive, not random.
   - READ: nothing else in this repo's ledger overlapped it (22:17 to 22:45). Pytest itself took 1674 s, so it was not
     start-up. The Windows System log shows no sleep or power event from 09:00 to midnight.
   - READ: tile 4/5 started right after and took 382 s, its fastest that day, so the box had freed up.
   - READ: another repo (`audio-workspace`) committed at 21:55, so another session was active that evening. **What ran
     from 22:17 to 22:45 was not found: UNVERIFIED.** The ledger records no load, which build step 1 fixes.

### 1.6 Contended runs

- **2026-12-11, 13:00 to 21:00:** `docs/tk319-records-phase-2026-12-11.md` §6 records other repos' gates running
  throughout. Treat every row as contended.
- **2026-12-10 22:35 gate** (14992 s) and **all of 2026-12-14:** contended (REASONED). Same work, about 4.8 times GitHub's
  time: 14631 s of tiles against 3068 s. On 2026-12-10 at 06:00 a nearly identical suite took 4461 s, the best estimate
  of a quiet laptop before TK-322.
- Runs overlapping in this ledger: the two gates marked "two lanes" above, and the TK-319 build runs.

### 1.7 Time spent on red runs

READ: from 2026-12-01 to 12-14 the ledger holds 273803 s of phases, of which 59175 s (22%) ended red. By cause, from the
logs, 2026-12-07 to 12-14:

| cause | main runs | seconds |
|---|---|---|
| Windows could not start a process (`0xC0000142`) | tests 1/4 on 12-09 (6670) and 12-14 (4053); tests 3/4 on 12-14 twice (1561, 1551); conf 4/5 on 12-11 (1190); tests 4/4 on 12-11 (799); one lean run | 15936 |
| killed (`rc=127`) | tests 2/4 on 12-07 (6668); four more | 9941 |
| read-scope guard false alarms | tests 3/4 on 12-11 (4690, fixed); tests 2/4 and 3/4 on 12-14 (2096, 2087: **TK-337, still open**) | 8873 |
| stopped partway with no summary (REASONED: stopped by hand) | three tests tiles, 12-11 and 12-14 | 3204 |
| a real failure or a stale record | 32 runs | 18370 |

- The first row is by the marker in the log; the 12-09 run had 9 failures and may also have held a real one.
- **Some real reds were found late.** `test_claim_rot_gate.py` failed in all four tests tiles on 12-08/09 (3909 s) and again
  on 12-10; `doc_counts` and `ruff` failed `lean` repeatedly. Each has a direct check that takes seconds to about half a minute.

## 2. Measurements still needed

**Existing per-test data (READ, checked first):** no whole-suite `--durations` run exists. There are a few one-module logs
under `.scratch/`, and one six-seed sweep of 2026-11-23 (in the TK-308 log), taken before the Confluence graph legs:
per seed, `test_lookup_oracle` 90-101 s, `test_generator_coverage` 62-64 s, `test_lookup_hypothesis` 38-50 s,
`test_hypothesis` 37-51 s, `test_irrelevant_alternatives` 13-16 s. M2 compares against these.

**Run only when no gate phase and no other agent's tests are running**, one command at a time, in the background
(limit 7200000 ms). These use stock pytest flags, so nothing has to be built first. They do not take the gate lock.

```bash
cd /c/Users/user/PycharmProjects/graph-reachability-zanzibar-index
PY=C:/Users/user/anaconda3/envs/graph-reachability-zanzibar-index/python.exe
export PYTHONPATH="$PWD:$PWD/src"; D=.scratch/tk331; F="-c pytest.ini -p no:cacheprovider -q"
# M1a: every test in tests/, one process, fixed seed
$PY -m pytest $F tests --hypothesis-seed=7 --durations=60 --junitxml=$D/m1-tests.xml > $D/m1-tests.log 2>&1; rc=$?; echo "rc=$rc" | tee $D/m1-tests.rc
# M1b: every conformance test (needs the zcli binary from a lean phase)
$PY -m pytest $F formal/conformance --durations=40 --junitxml=$D/m1-conf.xml > $D/m1-conf.log 2>&1; rc=$?; echo "rc=$rc" | tee $D/m1-conf.rc
# M2: how much the random examples move the time (one command per seed: 7, 19, 31)
$PY -m pytest $F tests/test_hypothesis.py tests/test_lookup_hypothesis.py tests/test_irrelevant_alternatives.py tests/test_lookup_oracle.py --hypothesis-seed=19 --durations=15 --junitxml=$D/m2-19.xml > $D/m2-19.log 2>&1; rc=$?; echo "rc=$rc" | tee $D/m2-19.rc
# M3: does a second tests lane pay? First each tile alone, then the two together in two commands.
ZANZIBAR_GATE_RUNS_DIR="$PWD/$D/laneA" bash formal/verify.sh tests-tile:1/4 > $D/m3-A.log 2>&1; rc=$?; echo "rc=$rc" | tee $D/m3-A.rc
ZANZIBAR_GATE_RUNS_DIR="$PWD/$D/laneB" bash formal/verify.sh tests-tile:2/4 > $D/m3-B.log 2>&1; rc=$?; echo "rc=$rc" | tee $D/m3-B.rc
```

M3 uses separate run directories because the lock and the ledger live there: the two tiles do not refuse each other and
the rows never count as coverage. For a clean comparison, run each tile twice alone first, because of the random examples.

| run | expected length, idle laptop | decides |
|---|---|---|
| M1a | 40 to 90 min (REASONED: 2294-3012 s on GitHub; 3128 s here on 2026-12-10 before TK-322) | which tests to split or trim (build step 4); the weights (step 5); how big `fast` and `core` are (step 6) |
| M1b | 20 to 30 min (1333 s here on 2026-12-10) | whether the exhaustive cells explain tile 3/5; conformance weights |
| M2 | 5 to 30 min per seed (UNVERIFIED since TK-312) | if one seed takes over 1.5 times another, weights use the median of three seeds |
| M3 | 2 to 3 h in all, with the repeats (REASONED) | a second tests lane only if the pair finishes in under 0.75 of the serial time, with no `0xC0000142` |
| R6 profile | see `docs/r6-triple-plan-2026-12-22.md` §6 | whether TK-233/234/238 shrink the suite; not repeated here |

If an idle window never comes, build step 2 gives most of M1 from ordinary gate runs: it records CPU time, which other
sessions distort much less than wall time.

## 3. The tiers

### 3.1 What makes selection hard here

PROBED (`.scratch/tk331/imp.py`, parses imports only, 2026-12-23): of 211 test modules in the two suites, **176 reach every
module of `src/zanzibar`**, because the package's `__init__` files import everything. The other 35 reach none. So "run
what imports the changed file" means "run nearly everything". Direct imports are more telling: `processor` 26 modules,
`core` 13, `setengine.engine` 9, `parser` 4, `bulk_build` 1. But they miss tests that use a feature through the public
names. **So the map must be written by hand and checked by a test. It cannot be derived.**

READ, git log 2026-11-25 to 2026-12-22, 184 commits: 137 touch records or docs only, 15 gate tooling, 13 tests only,
12 `src/`, 7 other. The per-commit tier matters for about one commit in four. A records-only commit already owes only `records`.

### 3.2 The three tiers

| | `fast` | `core` | full gate |
|---|---|---|---|
| command | `verify.sh fast` | `verify.sh core` | the eleven phases, unchanged |
| when owed | every commit that touches code or tests; also before the first tile of a full gate | an integration that will not be pushed yet | before EVERY push; at once for algorithm changes, locking/PostgreSQL, `verify.sh`, floors, goldens (DEC-33) |
| runs | (1) the direct checks: `lint_gate.py`, `claim_rot --check`, `anchor_check`, `handoff_lint.py`, `doc_counts --check`; (2) changed test files; (3) mapped tests for changed code; (4) a small fixed smoke set | everything in `fast`, plus a fixed list of cross-backend modules (below), plus `records`, plus `lean` if its key moved | everything |
| target on a quiet laptop | under 5 min (UNVERIFIED, set by M1) | under 25% of the full gate, else do not build it | today's |
| says | "fast: PASSED, N of M tests; NOT the gate" | the same, for `core` | COVERED / NOT covered, as today |

`core` list (REASONED, sized by M1): `test_matrix`, `test_parity_engine`, `test_lookup_oracle`, `test_hypothesis`,
`test_wildcard_property`, `test_irrelevant_alternatives`, `test_bulk_build`, `test_compile_snapshot`,
`test_boolean_compile`, `test_invariants_derived`; conformance `spec`, `state`, `graph`, `fragment`. These compare the
backends with each other and with the oracle, which is the project's goal.

### 3.3 How `fast` picks tests, and how it fails safe

New `scripts/gate_select.py`. Input: files that differ from a base (default `HEAD`; `--base <ref>` for a series),
including untracked and deleted files. Every file must fall into exactly one class:

| changed file | selected |
|---|---|
| a `test_*.py` module | that module |
| a test helper (`tests/oracle.py`, `parity.py`, `wildcard_helpers.py`, `conformance/*.py`) | every test module that reaches it by import (104, 35 and 101 modules for the first three); above a set number, "full gate owed" |
| `src/zanzibar/**` | the hand-written `AREAS` entry, plus every direct importer, plus the smoke set |
| `src` files listed as algorithm code (`core`, `processor`, `bulk_build`, `boolean`, `engine`, ...) | the same tests, AND it prints "FULL GATE + FUZZ OWED NOW (DEC-33)" |
| `verify.sh`, `gate_*.py`, `read_scope_guard.py`, `conftest.py`, `pytest.ini`, requirements, `pyproject.toml`, workflows, snapshots, goldens, floors | their own tests, AND "FULL GATE OWED NOW" |
| Lean | "lean phase owed"; no pytest |
| records only | "records phase owed"; nothing else |
| **anything else, or git failing** | **exit nonzero: "cannot map <file>: run the full gate, or add it to AREAS"** |

- It never drops tests to meet a time target. If the selection is large it says so and runs all of it.
- An empty selection for a code change is a failure, not a pass.
- Tests run through the existing `run_conf`, so zero skips, zero xfails beyond the budget, pytest's exit code and "every
  selected test passed" all still apply. The full-suite floors are not used or changed.

### 3.4 Reporting

- A `fast` or `core` run writes a normal ledger row. **`coverage()` reads only `lean`, `records` and names matching `TILE_RE`
  (READ), so a row named `fast` or `core` cannot add coverage.** Its key is the widest one (`t2a`), already the default for
  an unknown phase name (READ, `phase_scope`).
- `gate_status.py` gets a separate block above the verdict, e.g.
  `tier fast: PASSED on this tree, 412 of 4833 tests/ and 0 of 1291 conformance, base c0d16e7. NOT the gate.`
- The verdict line and `--require-green` do not change. A separate `--require-tier fast` serves commit scripts.
- The commit message says "fast-checked", as DEC-33 has it, and now a ledger row stands behind the words.

## 4. The cheaper wins, compared and ranked

"Saved" is per full gate unless it says otherwise. All are REASONED from §1 and need confirming.

| rank | change | saves | risk |
|---|---|---|---|
| 1 | **Stop false reds:** fix TK-337; check that the box can start processes before a tile; run the direct checks before the first tile | False, killed and stopped runs were 37954 s from 12-07 to 12-14, about 53 min per completed gate. Perhaps half is avoidable | Very low: nothing is removed, a red stays red |
| 2 | **Find and split the few very long tests** | 16 to 21 min on GitHub, where the worst tile sets the wall. On the laptop only if a split allows real trimming | Low if the assertions are moved, not changed |
| 3 | **`fast` tier, and no full gate without a push** | 2 to 4.6 h for each gate not run. From 12-07 to 12-14 there were 12 completed gates and 8 pushes | Low to medium: errors surface later. Bounded by the full gate before every push |
| 4 | **Always pair a tests tile with lean/conformance** | about 9% (12 min on 2026-12-11) | None: already allowed, only forgotten |
| 5 | **Balance tiles by measured time** | GitHub: worst tile toward the mean (2294 s / 4 = 574 s against 1018 s), after rank 2. **Laptop: nothing**, since tiles there run one after another | Medium: it changes how coverage is divided. Needs the checks in step 5 |
| 6 | **The R6 triple** (paranoia cost) | unknown until its own profile | see its plan |
| 7 | **A second tests lane** | at best 25 to 40% of the tests lane on an idle box; possibly negative on a busy one | Medium: more `0xC0000142`, and shared `.hypothesis` and temp paths need checking |
| 8 | **`core` tier** | only when an integration is not pushed, which is rare under DEC-34 | Low, but one more thing to explain |

**What I would not do**
- **Two conformance tiles at once, or conformance beside `lean`.** That is the measured process-start failure, and
  conformance is not the bottleneck.
- **Fewer hypothesis examples or a fixed seed in the gate.** Both cut what is tested.
- **Retry a red tile automatically.** It would hide a real, rare failure. The rerun stays a deliberate step with both rows kept.
- **`pytest-xdist` now.** It adds a dependency and competes for the same CPUs as a second lane. Reconsider after M3.
- **Pick tests by import graph or by recorded coverage alone.** The first selects nearly everything; the second is stale as
  soon as code changes.
- **More tiles as a speed-up.** Raising K adds about 11 s per tile and saves nothing on the laptop. It is still right for a time cap.

## 5. Build steps

**Steps 2, 3, 5 and 6 all edit `verify.sh`: one agent, in sequence, after TK-330 is closed.** A second agent verifies.
New tests raise the collected count, so the floors go UP and the counts block is regenerated in each step.

| step | files owned |
|---|---|
| 0 measure | none tracked, except results at the top of this doc |
| 1 guard fix (TK-337) | `scripts/read_scope_guard.py`, `tests/test_read_scope_guard.py` |
| 2 timing | new `scripts/gate_timing.py`, `verify.sh::run_conf`, new `tests/test_tk331_gate_timing.py` |
| 3 box check | `verify.sh::preflight_py`, new `tests/test_tk331_box_check.py` |
| 4 long tests | only the test modules M1 names |
| 5 balanced tiles | new `scripts/gate_tiles.py`, new `formal/gate_weights.tsv`, `verify.sh::run_conf_tile`, `gate_status.py`, new `tests/test_tk331_tiles.py` |
| 6 tiers | new `scripts/gate_select.py`, `verify.sh`, `gate_status.py`, new `tests/test_tk331_tiers.py` |
| 7 rules | `CLAUDE.md` (byte cap), `docs/gate-runbook.md` |

1. **TK-337 first, before anything that adds a test or moves a tile boundary.** Adding one test has already turned two tiles red.
2. **Timing in every gate run.** A pytest plugin writes `.gate-runs/<stamp>-<phase>.times.tsv` with wall and CPU seconds per
   test, and three ledger facts: `pytest_s`, `cpu_s`, `box_busy` (whole-machine busy share: `GetSystemTimes` on Windows,
   `/proc/stat` on Linux). A run with low `cpu_s` and high `box_busy` was contended. It must never change a verdict.
   PROBED: bash's own `times` shows 0.015 s for a Python child that burned 2 s, so this has to be measured inside Python.
   zcli's CPU is a child's and is not counted; the file header must say so.
3. **Box check.** Before a tile on Windows, start a burst of short Python processes. If any cannot start, refuse with
   `refused=box-cannot-start-processes`: a FAILED row, never a pass. It catches a box that is already saturated, not one
   that saturates later. The burst size is UNVERIFIED; tune it on a loaded box.
4. **Long tests.** Split a test that makes two independent checks into two tests, each with its assertions intact.
   `test_iia_confluence_...` builds the Confluence store twice, once for an honest run and once for a planted fault (READ),
   so it splits cleanly. Sharing a store between read-only checks is fine. Removing the graph leg from either half is NOT,
   without an adjudication. Record the assertion and example counts before and after.
5. **Balanced tiles.** `gate_tiles.py` sorts the collected ids by weight and gives each to the lightest tile. An unknown id
   gets the median weight, so stale weights cost balance, never coverage. `verify.sh` then checks on its own, with
   `sort` and `uniq`, that the K tiles together equal the collected ids exactly once each, and each tile's floor stays its
   exact size. **New fact `part=<hash of ids, K and weights>`; `coverage()` accepts K tiles only when their `part` values agree.**
   That also closes a gap open today (REASONED): collection differs with a PostgreSQL DSN, so tiles from the two
   configurations could be added up.
6. **Tiers**, §3. `fast` first. `core` only if M1 puts it under 25% of the full gate.
7. **Rules.** One line in `CLAUDE.md`: `fast` per code commit, pair the lanes, full gate before push.

### Tests and sabotage

Follow `docs/sabotage-procedure.md`; record the literal output in the test docstring and the commit message.

| test | asserts | sabotage, then expected red |
|---|---|---|
| `test_metadata_root_listing_is_not_a_read` | a root listing made by `importlib.metadata` passes; one made by a test still fails | exempt every root listing: the second half goes red |
| `test_timing_never_changes_a_verdict` | with the plugin raising inside, a failing suite still exits nonzero and a passing one zero | let the plugin's error escape: red |
| `test_times_file_covers_every_selected_test` | rows = selected ids | record only tests over 1 s: red |
| `test_box_check_refuses` | a fake interpreter that exits `3221225794` gives a nonzero phase and a FAILED row | make the check only warn: red |
| `test_tiles_partition_exactly` | for K = 1 to 8, with missing, extra and equal weights: disjoint, and the union is complete | drop the ids that have no weight: red |
| `test_verify_sh_rejects_a_bad_partition` | end to end, a tile script that swaps one id for a duplicate of another fails the phase | make `verify.sh` compare counts instead of ids: red |
| `test_mixed_partitions_do_not_cover` | tiles with different `part` values give NOT covered | ignore `part`: red |
| `test_a_tier_row_never_covers` | `fast` and `core` PASSED, alone and with ten of the eleven phases: NOT covered, `--require-green` exits 1 | count `core` as a full tests set: red |
| `test_tier_report_says_not_the_gate` | the line holds N of M and "NOT the gate" | print only "PASSED": red |
| `test_every_src_file_is_mapped` | every `src/zanzibar/**/*.py` has an `AREAS` entry whose test modules exist, and direct importers are included | delete one entry; rename one test module: both red |
| `test_unmappable_file_is_refused` | an unknown path, a deleted source file with no `AREAS` entry, and git failing: each exits nonzero | default to the smoke set: red |
| `test_empty_selection_for_code_fails` | no tests chosen for a code change is a failure | return 0 on empty: red |
| `test_gate_files_demand_the_full_gate` | each path in that class prints FULL GATE OWED NOW | remove `conftest.py` from the class: red |

**Trial before trusting `fast`:** plant five known past bugs, one per area, in a throwaway copy. Record how many `fast` catches,
and publish the misses. A miss is not a defect of the full gate, but it sizes what a fast-checked commit is worth.

**Obligations:** `verify.sh` and gate tooling change, so every step owes the full gate at once (DEC-33). No fuzz sweep is
needed, because no algorithm changes.

## Open calls

**The owner's**

1. **May an algorithm change be committed on `fast` + `core` + one fuzz seed, with the full gate and six seeds only before the
   push?** DEC-33 says full gate at once.
   - Keep the rule: 2 to 4.6 h per algorithm commit on a busy laptop. **My lean until the trial above has numbers.**
   - Relax it: saves most of that, but a deep error may be found several commits later.
2. **May GitHub run the full gate in place of the laptop?** It took 17 and 29 min in the last two green runs, against 2 to 4.6 h
   here since 2026-12-11.
   - It needs a push to a side branch before the gate is green, which today's rule forbids. It also uses the newest
     dependencies, not the pinned ones. `gate.yml` runs only for `master`, pull requests and manual starts.
   - It is the largest single saving in this doc. Cost: a rule change, a public work-in-progress branch, and losing the
     pinned-version check unless the laptop keeps a smaller run. I do not assume it anywhere above.
3. **Should heavy test runs from different repos take turns on this laptop?** The slowdown on 2026-12-14 was about 4.8 times
   GitHub's time, against 1.2 to 2 times in quiet early-morning gates (2026-12-07 and 12-10, REASONED from near commits).
   - A machine-wide lock would fix it, but it lives outside this repo and makes other sessions wait.
   - Leaving it costs nothing to build; gates stay unpredictable.

**The lead's**

4. **Balance tiles by test or by whole module?** By test balances best; by module keeps shared fixtures together and changes test
   order less. Today's tiles already split modules, so my lean is by test.
5. **Build `core` at all?** Yes if M1 puts it under 25% of the full gate; otherwise `fast` plus the full gate is simpler.
6. **A second tests lane?** Decide on M3's numbers, not before.
