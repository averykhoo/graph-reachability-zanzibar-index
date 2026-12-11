# TK-319 / TK-329: the records phase, the lean key and the lock split (2026-12-11)

FROZEN 2026-12-11 (session 2026-12-11a): TK-319, TK-329 closed; below, the plan as it stood

**ACTIVE-PLAN** (becomes FROZEN when TK-319 closes). Built by a builder agent of session
2026-12-11a (claude-code/claude-opus-5-5). Plan and evidence base:
[`tk328-records-vs-gate-2026-12-11.md`](tk328-records-vs-gate-2026-12-11.md) (FROZEN), option C.
Every claim is labelled **READ** (first-hand, this session), **REASONED** or **UNVERIFIED**.
Line numbers rot; the `file::symbol` is the citation.

**Correction 2026-12-11, round 3 (after the re-verify's PASS, four advisories):** the
heartbeat test now holds two locks and checks both are re-stamped; `verify.sh` refuses ANY
non-empty `PYTEST_ADDOPTS` (`--noconftest` and `--confcutdir=tests` also unload the guard) and
asks the guard's own `read_scope_guard.py::_armed()` instead of keeping a copy of its off-words;
the engine-lint rule is pinned through `gate_status.report()`; the resume-latency sentence in
`gate_lock.py` is corrected. Sabotage in § 5, "Round 3".

**Correction 2026-12-11 (fix round after the independent verifier,
`.scratch/2026-12-11a/tk319-verify.md`):** one blocker and seven advisories fixed, each
sabotaged red (§ 5, "Fix round"). BLOCKER B1: the lock's staleness was the RUN's age (3600 s),
but live tiles ran 3046-5120 s that day, so a same-class phase could steal a live run's lock;
staleness is now the age of a HEARTBEAT (§ 1 Locks). The guard can no longer be switched off
for a gate run (A3), and a `records` row that skipped the engine lint no longer covers (A4).

Owner, 2026-12-11, verbatim: "We may as well do 319, it is helpful". Goal: record-only changes
cheap to re-gate without letting any change escape the gate, and the Python test tiles able to
run while `lean` runs.

## 1. Design as built

**Keys** (`scripts/gate_status.py::phase_scope`, `::_in_scope`):

| phase | scope | id | covers |
|---|---|---|---|
| `lean` | PROOF | `t2p:` | everything minus `docs/ledger/`, `context.toml`, and every `*.md` but `LEAN_SCOPE_MD_KEEP` (`formal/CORRESPONDENCE.md`). `benchmarks/` stays in (4h's ruff lints it). |
| `records` | ALL | `t2a:` | everything |
| `conf-tile:I/K`, `tests-tile:I/K` | CODE | `t2c:` | everything minus `docs/ledger/`, `context.toml`, and every `*.md` but `CODE_SCOPE_MD_KEEP` (`PYPI_README.md`, `CHANGELOG.md`, `formal/CORRESPONDENCE.md`, `userdocs/`, `README.md`) |
| anything else | ALL | `t2a:` | the fail-safe default is unchanged |

`t2p:` is a new tag, so every `lean` row earned before TK-319 (keyed `t2a:`) can never match
(`tests/test_gate_status.py::test_a_lean_row_earned_on_the_all_key_no_longer_matches`).
`gate_status.py::coverage` now needs `lean` AND `records` AND both tile sets.

**What each phase runs** (`formal/verify.sh`):

- `lean` (`run_lean`): steps 1-3 (lake build, sorry/axiom scan, zcli), 4 (axiom audit), 4a,
  4b/4c, 4a2, 4d, 4d2/4d3, 4h. Step 4g stays retired. 4e and 4f print `MOVED to the records
  phase`.
- `records` (`run_records`): 4e `doc_counts --check`; 4f `handoff_lint.py`; R3 the reader tests
  (`gate_status.py --records-readers`, run through `run_conf` with floor = their node count, so a
  skip, xfail or stale entry is red); R4 `context-engine lint` when `.context-engine/env` exists,
  else an explicit `NOT RUN HERE` line and the fact `engine_lint=absent` in the ledger row (CI's
  `engine-lint` job runs it; `.github/workflows/gate.yml` runs `verify.sh records` in the `lean`
  job after the zcli upload).
- `all`: `run_lean`, `run_records`, then tests and conformance.

**Locks** (`formal/verify.sh`, `GATE_LOCK_CLASSES`, `gate_lock_file`; one
`.gate-runs/gate-<class>.lock` per class, acquired in a fixed order, the trap releasing only the
classes this run acquired):

| new phase \ incumbent | lean | conf-tile | tests-tile | records |
|---|---|---|---|---|
| lean | refused | refused | **runs** | runs |
| conf-tile | refused | refused | **runs** | runs |
| tests-tile | **runs** | **runs** | refused | runs |
| records | runs | runs | runs | refused |
| all | refused | refused | refused | refused |

**Heartbeat** (fix round, READ): `verify.sh` starts `scripts/gate_heartbeat.sh` once it holds its
locks. Every `GATE_HEARTBEAT_S` (60 s, equal to `scripts/gate_lock.py::HEARTBEAT_S`, pinned) it
re-stamps the mtime of each lock whose body still names its owner (`touch -c`, so it never
re-creates a released lock). `gate_lock.py::_read_holder` judges age as `now - max(started,
mtime)`, and `DEFAULT_STALE_AFTER_S` is 1800 s, 30 missed beats (pinned at >= 10 beats). The
heartbeat exits by itself within 5 s when the owner shell's pid is gone (`kill -0`, so a hard
kill of verify.sh is covered) or when none of its locks is still its own; the EXIT trap also
kills it before the release loop. Its output goes to /dev/null, so it never holds the caller's
pipe. Checked first-hand on Git Bash: a `taskkill /F` of the owner made the heartbeat exit
within 1 s (`.scratch/2026-12-11a/patch/hb_probe.sh`).

**The guard is mandatory in a gate run** (fix round, tightened in round 3):
`verify.sh::preflight_py` refuses any non-empty `PYTEST_ADDOPTS` (nothing in the repo or in
gate.yml sets it, READ) and asks `scripts/read_scope_guard.py::_armed()` itself (`$PY -c`)
whether `ZANZIBAR_SCOPE_GUARD` disarms it, so the two cannot drift. Both run before the
dependency check, and a passing preflight records the fact `guard=on` in the ledger row.

Every gate pytest now runs with `-p no:cacheprovider` (see § 3), and so do
`doc_counts.py`'s collect-only subprocesses (fix round, A7).

**The read-scope guard** (`scripts/read_scope_guard.py`, wired by `pytest_plugins` in the root
`conftest.py`): an audit hook armed for every pytest run in the repo. A test (or, at collection,
a test module) that opens a file `t2c` leaves out, or lists a directory directly holding one,
fails, unless `gate_status.py::RECORDS_READERS` names it. Directory listings by the import system
are ignored, which is sound only because no excluded path is importable (pinned). Not seen: reads
by child processes, existence checks, C extensions. `ZANZIBAR_SCOPE_GUARD=off` disarms it.

## 2. Census (what reads what)

- READ: `tests/test_tasktool.py::live_copy` builds its tree from git objects
  (`_legacy_corpus`: `git ls-tree` + `cat-file --batch` at `LEGACY_CORPUS_REV`), not the working
  tree. So `tasks/` and `HANDOFF.md` left `CODE_SCOPE_MD_KEEP`.
- READ (audit-hook probe over each pure-Python lean step, 2026-12-11): `anchor_check.py` opens
  `formal/CORRESPONDENCE.md` only; `claim_rot.py --check` opens `formal/CORRESPONDENCE.md` and
  `formal/correspondence_anchor_pin.txt`; `statement_pin.py` (193 s under the hook) opens
  `formal/headline_definitions.txt` and `formal/headline_statements.txt`; `sorry_scan.py` opens
  only `.lean` files. `closure_split_pin.py` and `lint_gate.py` name no `.md` (READ). REASONED:
  ruff's default include is `.py`/`.pyi`/`.ipynb` and `pyproject.toml` excludes `docs/`.
- Reader tests (`RECORDS_READERS`), READ: `tests/test_handoff_lint_citations.py::test_the_live_tree_is_clean`,
  `tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example` (both walk every `.md`
  and read `tasks/` ids), `tests/test_tk301_engine_ref_pin.py` (reads `CLAUDE.md`; TK-329).
- **A fail-open the guard found on its first run** (READ, 2026-12-11): collecting `tests/` failed
  on `tests/test_atlassian_scale_gen.py` with `list benchmarks/ (holds an excluded file)`: it
  imports `benchmarks/atlassian_scale_gen.py` and `benchmarks/_harness.py` (TK-314), while
  `benchmarks/` was excluded from `t2c` on the 2026-08-17 survey "nothing under tests/ imports
  benchmarks". So a benchmarks edit could redden a tests tile at COVERED. **Fixed: `benchmarks/`
  is back in the code scope** (PROVISIONAL call below). The same run flagged
  `tests/test_claim_rot_gate.py` for `list formal/`: the import system resolving
  `formal.conformance`, not a read, which is why import-system listings are ignored.
- **Two false positives the first counted gate found** (READ, 2026-12-11, `tests-tile:3/4` rc=1,
  1203 passed, 2 errors): `tests/test_invariants_docstring_matches_body.py` and
  `tests/test_tk3_cascade_mark.py` walk the repo with `rglob('*.py')`, so the guard saw listings
  of the root, `docs/`, `tasks/` and `formal/history/`. Their results hold only `.py` names, all
  in `t2c`. Fixed by `scripts/read_scope_guard.py::_Guard._glob_cannot_yield`: a `glob` step
  whose filter matches no excluded child name (or keeps only directories) is not counted; any
  other listing still is. Pinned by two probe cases (an `rglob('*.py')` passes, a `glob('*.md')`
  of `docs/ledger/` fails).
- The full gate (both tile sets) re-ran with the guard armed after that fix: see § 6.

## 3. Concurrency, checked before relying on the split

- READ (probe, 2026-12-11): three bash writers appending rows to one file with `printf ... >>`
  (verify.sh's `gate_write_row` idiom), 2000 rows each, then 5000 each: 6000/6000 and
  15000/15000 lines, every one well-formed. No lock added for `.gate-runs/ledger.tsv`.
- READ: hypothesis `DirectoryBasedExampleDatabase.save` writes by `mkstemp` + rename and
  swallows `OSError`: multi-process safe.
- READ: `_pytest/cacheprovider.Cache.set` writes with a plain `open('w')` (not atomic; `get`
  swallows a torn file). Nothing in the suite uses `config.cache`, so the gate now runs every
  pytest with `-p no:cacheprovider` and writes no `.pytest_cache` at all.
- READ: no test under `tests/` spawns zcli or touches `formal/lean/.lake`; mypy is stubbed in
  `tests/test_tk185_lint_gate_versions.py`, ruff runs `--no-cache`. Run logs and tile argument
  files are named per phase.

## 4. Calls made (PROVISIONAL, builder agent, 2026-12-11)

1. `records` runs `context-engine lint` when the engine env exists, and says `NOT RUN HERE`
   otherwise (plan open call 2). The verdict differs by machine; CI covers it with its own job.
2. Push rule (plan open call 3): a push is gated when `gate_status.py` says COVERED on the tree
   pushed: `lean` and the tiles green on their own keys, `records` green on `t2a`, i.e. every
   record reader ran on the exact content pushed. Written into `docs/gate-runbook.md` § Push gate.
3. Locks: three exclusive class locks, not a reader-writer lock (plan open call 4). Conf tiles
   stay serialised with each other and with lean, as before.
4. `benchmarks/` back into `t2c` (§ 2). The alternative, `tests/test_atlassian_scale_gen.py` as a
   records reader, would put a code test in the records phase.
5. TK-329: `CLAUDE.md` stays out of `t2c`; `tests/test_tk301_engine_ref_pin.py` became a records
   reader. A CLAUDE.md edit then re-runs only `records`.
6. (Fix round, B1) The lock's staleness is a heartbeat's age: 60 s beats, stolen after 1800 s
   without one. Chosen over a bigger run-age threshold because no run-age threshold is safe once
   phases overlap and slow each other down (tiles ran 2-3x longer under contention this day), and
   over a pid-liveness check because `os.kill(pid, 0)` on Windows terminates the process
   (`scripts/gate_lock.py` docstring). The heartbeat proved sound on Git Bash (§ 1).
7. (Fix round, A4) A `records` row with `engine_lint=absent` does NOT cover:
   `gate_status.py` prints `records: PASSED (engine lint NOT run: no engine env; not covered)`
   and the verdict is NOT covered. Where the engine env is missing, build it (CLAUDE.md § The
   record engine) and re-run `records`. CI's `engine-lint` job is not read by `gate_status.py`,
   so it cannot stand in for a local verdict; this costs a machine without the env a COVERED
   verdict, which is the safe direction.

## 5. Sabotage (each restored, sha256-checked, after)

All READ, 2026-12-11, each edit restored byte for byte (sha256-checked) before the next. The
test-level ones are also in the docstrings of the tests they prove.

**The records phase, end to end** (a real `bash formal/verify.sh records`, `ZANZIBAR_GATE_LOG=0`,
on the live tree; plan §4 sabotages 1-3):

| sabotage | `t2p` (lean) | `t2a` (records) | `t2c` (tiles) | `verify.sh records` |
|---|---|---|---|---|
| control, no edit | - | - | - | rc=0; `handoff_lint: clean (15 checks)`; `records phase PASSED (4 passed ...; floor 4)`; R4 `lint: clean` |
| a run-together id (the prefix and five digits, minted by nobody) added to the newest `docs/ledger/session-log.md` entry | unmoved | MOVED | unmoved | rc=1; `FAIL: task citations: <the token> (first seen in docs/ledger/session-log.md) resolves to no task.` |
| `ASK-9` (pri NEXT) reopened, no `asked:` line on the newest entry | unmoved | MOVED | unmoved | rc=1; `FAIL: docs/ledger/session-log.md: the newest entry (## 2026-12-11a · kind: open) -- it has no `asked:` line, but ASK-9 sit(s) at NEXT or NOW.` |
| TK-319 closed while this doc is ACTIVE-PLAN | unmoved | MOVED | unmoved | rc=1; `FAIL: docs/tk319-records-phase-2026-12-11.md: declares ACTIVE-PLAN, but every row its file name names (TK-319) is closed` (and `found 0 NOW open task files`) |

Live key probe (one appended newline each): `formal/CORRESPONDENCE.md` moves proof, all and code
(plan §4 sabotage 4); `CLAUDE.md` and `HANDOFF.md` move only all.

**Guards** (`pytest`, one test or module each):

| sabotage | observed |
|---|---|
| TK-329: tk301 dropped from `RECORDS_READERS` (the widened survey regex in place) | `AssertionError: tests/test_tk301_engine_ref_pin.py reads CLAUDE.md, which t2c does not cover and no RECORDS_READERS entry names`; the old double-quote-only regex finds no match in that file at all (READ) |
| `LEAN_SCOPE_MD_KEEP = ()` | `a lean step reads formal/CORRESPONDENCE.md, which the lean key (t2p) leaves out` and `formal/CORRESPONDENCE.md is read by a lean step; t2p must move`; 2 failed |
| handoff_lint call removed from `run_records` | `run_records no longer runs '"$REPO_ROOT/scripts/handoff_lint.py"'` |
| handoff_lint call put back into `run_lean` | `run_lean runs '"$REPO_ROOT/scripts/handoff_lint.py"', keyed on t2p which hides records` |
| tests tiles put back in the `lake` lock class | 2 failed, 7 passed: `[lake-lean-tests-tile:1/4-False]`, `[tests-tests-tile:2/4-tests-tile:1/4-True]` |
| conf tiles moved to the `tests` class | 3 failed, 6 passed: `[lake-lean-conf-tile:1/5-True]`, `[lake-conf-tile:2/5-conf-tile:1/5-True]`, `[tests-tests-tile:2/4-conf-tile:1/5-False]` |
| guard: listing branch dead | child `.E....  5 passed, 2 errors`; `assert 'PASSED' == 'ERROR'` |
| guard: makereport never fails | child `.....  5 passed, 1 error` (only the import-time read still red) |
| guard: `_glob_cannot_yield` exempts every glob (`return True`) | child `7 passed, 3 errors`; `assert 'PASSED' == 'ERROR'` on the `glob('*.md')` case |
| `benchmarks/` excluded again | `['benchmarks/_harness.py', 'benchmarks/analyze.py', ...] / assert not True` and `assert 't2c:68bffe60e873' != 't2c:68bffe60e873'` |

**Fix round** (READ, 2026-12-11, `.scratch/2026-12-11a/patch/fix_sabotage.py`, each restored
and sha256-checked; literal output also in the tests' docstrings):

| sabotage | observed |
|---|---|
| B1a: `_read_holder` judges by `started` only (the pre-heartbeat rule) | 2 failed: test_a_live_lock_older_than_the_old_threshold_is_refused and test_the_heartbeat_keeps_a_live_lock_and_dies_with_its_owner, each `STALE LOCK STOLEN: ... 7200 s ago` / `assert 0 == 3` (a live lock stolen) |
| B1b: both `kill -0 "$owner_pid" ... \|\| exit 0` lines in gate_heartbeat.sh replaced by `:` | 1 failed: `subprocess.TimeoutExpired: Command '[...gate_heartbeat.sh', '45606', 'owner-A', '1', ...]' timed out after 20 seconds` (the heartbeat outlived its hard-killed owner) |
| A1 S5: `all` takes `lake tests` | 1 failed, 10 passed: `[records-records-all-True]`, `assert 'REFUSED: another gate run holds the lock' in "... FAKEPY: preflight stopped ..."` |
| A1 S5b: `all` takes `tests records` | 1 failed, 10 passed: `[lake-lean-all-True]`, the same assertion |
| A3: the two guard `case` arms in preflight_py made unmatchable | 3 failed: `assert 'FAIL: ZANZIBAR_SCOPE_GUARD=off disarms' in "... read-scope guard: armed ... FAKEPY ..."` (and the ` False ` and PYTEST_ADDOPTS cases) |
| A4: `engine_lint_skipped` returns False | 1 failed: `assert gate_status.engine_lint_skipped(rows, ids)` / `AssertionError: assert False` |
| A5 (verifier's S4b): write-mode opens skipped by the guard | 1 failed: child `8 passed, 4 errors`, `assert 'PASSED' == 'ERROR'` on test_opens_an_excluded_file_for_append (green before that probe case existed) |

**Round 3** (READ, 2026-12-11, `.scratch/2026-12-11a/patch/r3_sabotage.py`, each restored and
sha256-checked; the M-numbers are the re-verifier's):

| sabotage | observed |
|---|---|
| M2: the heartbeat beats only the first lock (`break` after the first `touch -c`) | 1 failed: `AssertionError: lock 2 of 2 was not re-stamped` (green, 39 passed, before the second lock) |
| A2a: the PYTEST_ADDOPTS refusal narrowed back to `*read_scope_guard*` | 3 failed: `--noconftest`, `--confcutdir=tests`, `-q`, each `assert 'FAIL: PYTEST_ADDOPTS is set' in "... FAKEPY: preflight stopped ..."` |
| A2b: M3 (`"no"` added to `_armed`'s off-words) plus verify.sh judging by its own copy of the old list | 1 failed: `[no]`, `AssertionError: verify.sh and _armed() disagree on ZANZIBAR_SCOPE_GUARD='no': guard armed=False, verify.sh refused=False` |
| M3 alone, on the shipped verify.sh | green, 5 passed: verify.sh follows the guard, which is the property |
| M4: `report()` calls `coverage(green_here)` without the flag | 1 failed: `[absent-NOT covered]`, the report printed `records: PASSED` and `VERDICT: ... is COVERED on this tree.` |

## 6. Gate runs and the measured overlap

All READ, 2026-12-11, logs from `mktemp`, `rc` captured without a pipe (`.scratch/2026-12-11a/gate/runphase.sh`).
The box was heavily loaded by other repos' gates the whole time, so the wall times below are
2-3x this morning's serial runs (lean 75 s, conf ~1408 s total, tests ~6390 s total).

**Run 1 (before the glob fix; superseded, since a scripts/ edit moves t2p and t2c):** lean rc=0 107 s;
conf 1-5 rc=0; tests 1/4, 2/4, 4/4 rc=0 (1203 passed each); **tests 3/4 rc=1: 1203 passed, 2 errors,
the guard's two false positives in § 2.** Overlap, measured: lean (1796970078 to +107 s) ran
wholly inside tests-tile:1/4 (1796970080 to 1796972296): 2323 s serial, 2218 s elapsed, **105 s saved**.

**Run 2 (the tree as handed back):**

| phase | rc | wall | line |
|---|---|---|---|
| lean | 0 | 360 s | `lean phase (steps 1-4) PASSED (holes=0, audits=765, pinned=765)`; ran inside tests-tile:2/4, so **360 s saved** |
| conf-tile:1/5 | 0 | 1959 s | `259 passed; floor 259` |
| conf-tile:2/5 | 0 | 1149 s | `258 passed; floor 258` |
| conf-tile:3/5 | 0 | 3049 s | `258 passed; floor 258` |
| conf-tile:4/5 | 1, then 0 | 1191 s / 698 s | first: 23 failed, 235 passed, **every failure a child that could not start**, rc=3221225794 (0xC0000142), zcli `still failing after 4 attempts ... sustained Windows resource pressure`; re-run: `258 passed; floor 258` |
| conf-tile:5/5 | 0 | 1381 s | `258 passed; floor 258` |
| tests-tile:1/4 | 0 | 3124 s | `1203 passed; floor 1203` (beside conf 3/5 and 4/5) |
| tests-tile:2/4 | 0 | 2544 s | `1203 passed; floor 1203` (beside lean and conf 5/5) |
| tests-tile:3/4 | not finished | | killed by the builder at hand-back |
| tests-tile:4/4 | not run | | |
| records | not run | | must run LAST |

`gate_status.py` on this tree at hand-back: `lean: PASSED; records: missing; formal/conformance:
covered by K=5; tests/: INCOMPLETE (K=4: 2/4)`, so **NOT covered**. Owed: tests-tile:3/4, 4/4,
then records, then gate_status (it must say COVERED).

The 0xC0000142 red is the one cost of the overlap seen here: two pytest processes plus the other
repos' gates went past what Windows could start (FreeVirtualMemory 7.1 GB of 47.9 GB when checked).
REASONED: environmental, since the same tile passed on a re-run and the same code passed in run 1.

## 7. Left open

- Guard cost: measured by the verifier (READ by it, 2026-12-11, loaded box):
  tests/test_wildcard_property.py, median 7.02 s armed vs 6.60 s off (~+6%, within noise).
- Not seen by the guard: reads by child processes (`git`, a python subprocess), existence
  checks, collection-time reads in a conftest, and `shutil.copy2` on Windows (C-level
  CopyFile2, no `open` audit event; found by the verifier, now in the guard's docstring).
- The heartbeat's limits (REASONED): a suspended laptop stops it with everything else, and it
  beats again at most one interval (60 s) after resume; an MSYS pid reused after a hard kill would keep a dead
  run's lock alive until the reuser exits (fail-closed). The 0xC0000142 failures seen in
  conf-tile:4/5 (§ 6) are the box's process-start limit under load, not the lock.
- The fix round changed `scripts/`, `formal/verify.sh` and tests, so every gate phase owes a
  re-run on the new tree (§ 6 predates it); MIN_TESTS_ALL ratcheted 4812 -> 4823. The literal survey in `tests/test_gate_status.py`
  still covers root-relative literals.
- The engine's own `[gate]` stays off (`context.toml`); this repo keeps `verify.sh` +
  `gate_status.py`. Moving to `[gate.parts]` would be a separate row.
- The tasks of record (close TK-319 and TK-329, freeze this doc, the PROVISIONAL decisions in
  § 4) are the coordinator's.
