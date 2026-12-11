# TK-328: engine record writes vs the gate's freshness keys (2026-12-11)

FROZEN 2026-12-11 (session 2026-12-11a): TK-328 closed (TK-319, which carries out its plan, is still open); below, the plan as it stood

**ACTIVE-PLAN** (becomes FROZEN when TK-328 closes, or when TK-319 absorbs it and closes).
Written by a reading agent of session 2026-12-11a (claude-code/claude-opus-5-5), read-only on
code. Every claim is labelled **READ** (first-hand, this session, from the file or a command
named), **REASONED** (inferred from READ facts), or **UNVERIFIED**. Line numbers are as of
2026-12-11 and rot; the `file::symbol` is the citation.

## 0. The problem, as observed

- READ: `c0d5555` ("engine: session.close 2026-12-10a") changed only `docs/ledger/ops.jsonl` and
  `docs/ledger/session-log.md` (`git show --stat c0d5555`). `fb4732d` (records only) changed
  `docs/ledger/ops.jsonl`, three `docs/*.md` freezes and two `tasks/*.md`.
- READ: `python scripts/gate_status.py` at 2026-12-11 ~12:20 (rc=0): `lean` last PASSED 12:10, "this
  tree NO"; all nine tiles PASSED 07:56-10:00, "this tree NO". The tree is dirty with two
  UNTRACKED task files (`TK-327`, `TK-328`): filing TK-328 itself moved `t2c` and staled all nine
  tiles. Tile wall time that morning was 220-3396 s per tile; `lean` took 286 s.
- REASONED: the procedures order is gate, then close; the close writes the ledger; the ledger is
  in `t2a`; so every close re-stales `lean` and a push after a close always needs one more lean
  run. No ordering of the existing steps escapes it.

## 1. How `scripts/gate_status.py` keys each phase (READ)

- `gate_status.py::phase_scope`: a phase matching `_TILE_PHASE_RE` (`conf-tile:I/K`,
  `tests-tile:I/K`) is `SCOPE_CODE`; everything else, `lean` included, is `SCOPE_ALL`.
- `gate_status.py::tree_id` content-addresses `git ls-files --cached --others --exclude-standard`
  filtered by `gate_status.py::_in_scope`; the scope tag is in the prefix (`t2a:` / `t2c:`).
- `t2a` = every tracked or untracked-non-ignored file. No exclusions.
- `t2c` = `t2a` minus: `benchmarks/`; the root `context.toml` (`ENGINE_PROSE_FILES`); anything
  under `docs/ledger/` (`ENGINE_PROSE_DIRS`); every `*.md` not prefix-matching
  `CODE_SCOPE_MD_KEEP` = `tasks/`, `HANDOFF.md`, `PYPI_README.md`, `CHANGELOG.md`,
  `formal/CORRESPONDENCE.md`, `userdocs/`, `README.md`.

Which record writes move which key (READ from `_in_scope`):

| engine write | paths | `t2a` (lean) | `t2c` (9 tiles) |
|---|---|---|---|
| `session start` / `session close` / `ask raised` | `docs/ledger/session-log.md`, `docs/ledger/ops.jsonl` | moves | no |
| `task new/comment/close/set/promote` | `tasks/*.md`, `docs/ledger/ops.jsonl` | moves | **moves** (`tasks/` kept) |
| HANDOFF write-back | `HANDOFF.md` | moves | **moves** (`HANDOFF.md` kept) |
| `doc freeze`, plan docs | `docs/*.md` | moves | no |
| `decision`/`record new` | `docs/architecture/...` (`*.md`) | moves | no |

So a close costs `lean` (~5 min); any `tasks/` or HANDOFF write costs `lean` plus all nine tiles
(~2 h on 2026-12-11).

## 2. What the `lean` phase reads from records (READ, `formal/verify.sh`, the `lean` branch)

Steps 1-3 (`lake build`, the sorry/axiom inventory over `*.lean`, `lake build zcli`), 4a (audit
identity vs `formal/audited_theorems.txt`), 4b/4c (`formal/conformance/statement_pin.py`, Lean
text vs `formal/headline_*.txt`), 4a2 (`formal/conformance/closure_split_pin.py`) and 4h
(`scripts/lint_gate.py`: ruff over `.py`, mypy over `src/zanzibar`) read Lean sources, `*.txt`
pins and Python. None reads a record. (READ for the file targets; REASONED that ruff/mypy read no
markdown, from their configured targets.)

4d/4d2/4d3 (`formal/conformance/anchor_check.py`, `formal/conformance/claim_rot.py`) read
`formal/CORRESPONDENCE.md` (their `DOC` constant) plus the code it anchors. Not an engine record.

The record readers are two steps, both pure Python:

**4e, `formal/conformance/doc_counts.py`** (~30 s, per its verify.sh comment, measured 2026-08-05):
the generated block in `formal/FINAL_REVIEW.md` (counts from pytest collection, the floors,
`formal/CORRESPONDENCE.md`), plus the stale-corpus-count prose scan over `_PROSE_GLOBS` =
`formal/*.md`, `formal/conformance/*.py`, `docs/*.md`, `docs/architecture/*.md`, `HANDOFF.md`,
`CLAUDE.md`. `docs/*.md` is a non-recursive glob, so `docs/ledger/` is NOT read. `tasks/` is not
read.

**4f, `scripts/handoff_lint.py`** (5 s wall, `handoff_lint: clean (15 checks)`, rc=0, run
2026-12-11). Its `CHECKS` and what each reads:

| check | reads | can an engine write break it? |
|---|---|---|
| `check_ceilings` | `HANDOFF.md`, `formal/HANDOFF.md`, `CLAUDE.md` sizes; `tasks/` | HANDOFF write-back: yes |
| `check_priority_capacities` | open `tasks/` pri (`_tree_open_pris`) | `task promote`: yes (engine lint also caps NOW/NEXT, REASONED overlap) |
| `check_no_stars`, `check_warn_budget`, `check_bold_caps` | board files | HANDOFF write-back: yes |
| `check_frozen_banners` | `docs/history/`, `formal/history/`, `tasks/` closed set | rarely |
| `check_ledger_headlines`, `check_ledger_ordering`, `check_still_owed_fresh` | `ROOT_LEDGER` = FROZEN `docs/history/session-log.md`; `HANDOFF.md` | HANDOFF write-back (still owed): yes; ledger: no |
| `check_ledger_row_ids` | `HANDOFF.md`, `tasks/` ids | yes |
| `check_doc_links` | `LINKED_DOCS` (HANDOFF, CLAUDE, README, `docs/README.md`, ...) | HANDOFF write-back: yes |
| `check_session_receipt` | ROOT_LEDGER (frozen) for `read:`/lint receipts; **`ENGINE_LEDGER` = `docs/ledger/session-log.md`** for the `asked:` receipt; `tasks/` NEXT/NOW asks | **`session close` / `ask raised`: yes** (an ask at NEXT and no `asked:` line on the newest entry is red; it happened 2026-12-07, `docs/context-engine-feedback.md`) |
| `check_restated_counts` | `CLAUDE.md`, `HANDOFF.md`, `docs/*.md` (listdir, not recursive), open `tasks/*.md` | task comment, doc write: yes |
| `check_active_plans_closed_rows` | `PLAN_DOC_DIRS` docs + `tasks/` closed set | **`task close`: yes** (closing a row whose plan doc is still ACTIVE-PLAN reds it; hence the `fb4732d` freezes) |
| `check_task_citations` | `os.walk` of the repo, `.py/.md/.lean/.txt`, skipping `tasks/` etc. (`CITATION_SKIP_DIRS`), against `tasks/` ids+aliases | **any `.md` record incl. `docs/ledger/session-log.md`: yes** |

What reads `docs/ledger/ops.jsonl`: nothing in `verify.sh` (READ: not in `CITATION_EXTS`, not in
any glob or constant above). Only `context-engine lint` (the engine package's guards module, functions _ops and
op_records, in the engine's env; READ by name only, bodies UNVERIFIED).

`context-engine lint` overlap (REASONED from the guard list in the engine package's guards.lint:
`caps`, `ids`, `links`, `reader_ids`, `record_refs`, `liveness`, `numbers`, `op_records`, ...;
the bodies were not audited): it covers record schemas, ids not yet allocated (the dashed form),
doc links in routed docs, routed caps and the op log. It does NOT cover this repo's `asked:`
receipt, the run-together token scan, the ACTIVE-PLAN-vs-closed-row rule or the bold-caps/trap
budgets: those are repo rules and stay in `handoff_lint.py`. Also: `verify.sh` does not run the
engine lint (step 4g is retired; CI's `engine-lint` job and the hand-run last step of
CLAUDE.md § Gate do).

**Answer to Q2.** A ledger write can break exactly two lean checks:
`handoff_lint.py::check_session_receipt` (the `asked:` branch) and
`handoff_lint.py::check_task_citations`. A `tasks/` write can break most of `handoff_lint`
(capacities, plan freezes, row ids, restated counts, citations). A `docs/*.md` or HANDOFF write
can break `handoff_lint` and the `doc_counts` prose scan. **None can break steps 1-4d3 or 4h**,
the ~4 min of the ~5 min phase (REASONED: 286 s phase minus ~35 s for 4e+4f).

## 3. Reader tests (tests/ and formal/conformance/ that read records LIVE)

Method: grep of both dirs for `tasks`, `HANDOFF`, `docs/ledger`, `ops.jsonl`, `session-log`,
`handoff_lint`, `context.toml`, `CLAUDE.md`, then each hit read to tell a live read from a
`tmp_path`/`monkeypatch` fixture; plus a throwaway survey script (gitignored .scratch, not kept; a root-relative-`.md` survey
accepting single quotes and `os.path.join`). Almost every `test_handoff_lint_*` module runs its
check on a synthetic tree (`monkeypatch.setattr(handoff_lint, "REPO", ...)`) and reads nothing
live. The live readers (READ):

| test | reads live | in `t2c`? |
|---|---|---|
| `tests/test_handoff_lint_citations.py::test_the_live_tree_is_clean` | the whole walk of `check_task_citations`: every `.md` incl. `docs/*.md`, `docs/ledger/session-log.md`, HANDOFF, CLAUDE; `tasks/` ids | only `tasks/`+HANDOFF; **docs and ledger are not** |
| `tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example` | the same walk (own copy), `\bTK\d+\b` tokens vs the LEGACY corpus ids | same gap |
| `tests/test_handoff_lint_b_prime.py` (NEXT cap test) and `tests/test_tasktool.py` (~line 3090) | `tasks/config.json` | yes (`.json`) |
| `tests/test_tk301_engine_ref_pin.py` | `CLAUDE.md`, `.github/workflows/gate.yml` | **`CLAUDE.md` is not** |
| PYPI_README / CHANGELOG / README / userdocs / CORRESPONDENCE readers | kept in `CODE_SCOPE_MD_KEEP` | yes |

Two findings:

1. **READ: `tasks/` and `HANDOFF.md` no longer need to be in `CODE_SCOPE_MD_KEEP` for the reason
   given there.** The comment cites `tests/test_tasktool.py::live_copy` copying the live corpus.
   Since `f337a6b` (CE-167) `live_copy` builds its tree from git objects at
   `tests/test_tasktool.py::LEGACY_CORPUS_REV` (`_legacy_corpus`: `git ls-tree` + `cat-file`), not
   the working tree. The remaining live `tasks/` reader is `_tree_ids` inside the two token-walk
   tests above. REASONED: a `tasks/` write can redden those only by removing an id, which no
   engine op does (ids are never reused or deleted).
2. **READ (by the throwaway survey script, rc=0): a fail-open in `t2c` today.**
   `tests/test_tk301_engine_ref_pin.py` reads `CLAUDE.md` live (`CLAUDE = ROOT / 'CLAUDE.md'`),
   `CLAUDE.md` is outside `t2c`, and the literal survey
   `tests/test_gate_status.py::test_every_md_a_test_module_names_from_the_repo_root_is_in_the_code_scope`
   cannot see it: its regex `_ROOT_PATH` matches only DOUBLE-quoted segments. So a CLAUDE.md-only
   edit to the engine ref leaves the tiles COVERED while that test would fail. REASONED: CI's full
   run would catch it after push, not before. The same survey also misses
   `tests/test_tk123_rename.py` and `tests/test_tk185_small_fixes.py` (both read kept files, so no
   gap today). UNVERIFIED: indirect reads (a module constant, a glob) beyond these.

Also REASONED: the two token-walk tests read `docs/*.md` and `docs/ledger/` while keyed on `t2c`,
so their tile verdict is stale-cached after a doc or close write. No escape today, because
`lean` (keyed on `t2a`) runs `check_task_citations` over the same files with a known-id set that
contains every legacy id (they are aliases since CE-167), so anything the tile copy flags, lean
flags too. This is the "backstop" the 2026-12-07 feedback entry names.

## 4. Design options

Correctness first: no record change may reach a push without every check that reads it having
run on that content. Then iteration speed.

**A. Drop `docs/ledger/ops.jsonl` from every key.** Safe (nothing in verify.sh or a test reads it;
the engine lint does). Gain: nil for a close, since `session-log.md` moves `t2a` anyway. Only
worth it combined with B or C. Sabotage: a test that plants an op line and shows no phase id moves,
paired with a control that `docs/ledger/session-log.md` still moves the records key.

**B. Drop all of `docs/ledger/` from `t2a`.** **Unsafe as is**: `check_session_receipt` (`asked:`)
and `check_task_citations` read the ledger. It becomes safe only if those two reads move to a
check that IS keyed on the ledger, which is option C.

**C. (recommended) Split `lean` into a proof phase and a cheap `records` phase.**
- `records` (new phase, scope `SCOPE_ALL`, so it keys on every file): `handoff_lint.py` (4f),
  `doc_counts --check` (4e), the reader tests (section 3) by node id, and, where the engine is
  installed, `context-engine lint`. Measured parts: 5 s + ~30 s + seconds (REASONED total ~1 min,
  UNVERIFIED as a whole).
- `lean` keeps steps 1-4d3 and 4h, keyed on a new scope (tag `p`) = `t2a` minus `docs/ledger/`,
  `context.toml`, and every `*.md` except `formal/CORRESPONDENCE.md` and any other `.md` a guard
  proves those steps read. `benchmarks/` stays in (ruff lints it).
- `gate_status.py::phase_scope` maps `records` to all, `lean` to the new scope; unknown phases
  stay `all` (the fail-safe direction is kept). The tag change makes every old `lean` row
  unmatchable, the same discipline as the `t1` to `t2` bump.
- Effect: a close, a task comment or a doc freeze after a green gate costs one `records` run
  (~1 min) instead of `lean` (~5 min). The ordering problem is solved by cost, not by an
  exemption: the close's own ledger write IS checked, by a phase cheap enough to run after it.
- Composes with **TK-319**: TK-319 then moves `tasks/` and `HANDOFF.md` out of
  `CODE_SCOPE_MD_KEEP` (finding 1) and puts their live readers in `records`, so a task or HANDOFF
  write no longer stales the nine tiles. TK-319's "lean + reader tests" becomes "`records`" (which
  contains the reader tests), with no Lean rebuild at all.
- Composes with the **lean/python lock split** (owner, 2026-12-11, on TK-319): READ, `lean` step 3
  rebuilds `zcli` and the conf tiles spawn it (`verify.sh` preflight; `scripts/gate_lock.py`'s
  docstring records 60 conf failures from two runs racing on one zcli, `0xC0000142`). So: conf
  tiles must not overlap `lean`; tests tiles never spawn zcli and can run beside it; `records` is
  read-only and can run beside anything. Lock classes: a `lake` lock (exclusive for `lean`,
  shared for conf tiles), and per-phase exclusivity for the rest. UNVERIFIED: whether concurrent
  pytest processes are safe on the shared `.pytest_cache` and `.hypothesis` directories, and
  whether `.gate-runs/ledger.tsv` appends from two runs interleave on Windows.
- What to sabotage (each must go red, observed, before the exemption is believed):
  1. Plant an unresolvable run-together token in the newest `docs/ledger/session-log.md` entry:
     `lean`'s id must NOT move, `records`'s must, and `records` must go red on
     `check_task_citations`. Instrument control: restored tree, `records` green.
  2. Raise an ASK to NEXT with no `asked:` line on the newest engine-ledger entry: `records` red on
     `check_session_receipt`, `lean` id unmoved.
  3. Close a row whose plan doc is still ACTIVE-PLAN: `records` red on
     `check_active_plans_closed_rows`.
  4. Edit a body anchored in `formal/CORRESPONDENCE.md`: the `lean` id MUST move (the kept `.md`).
  5. A guard (pinned test) that every `.md` any lean step reads is in the lean scope, i.e. a
     survey over `verify.sh`'s lean branch and the scripts it calls; drop
     `formal/CORRESPONDENCE.md` from the scope and watch it go red.
  6. A guard that every phase-1-to-4 check that reads a record is in `records`: remove
     `handoff_lint.py` from the `records` branch and watch a pinned test go red.

**D. Split by moving the two ledger reads into the engine.** Make `session close` refuse a close
entry without the `asked:` receipt and the engine lint scan run-together ids, then exclude
`docs/ledger/` from every key. Cleanest in the end (a close is gate-neutral by construction, the
2026-12-07 feedback's suggestion), but it depends on the engine repo and repo-specific rules moving
upstream. Cost: cross-repo; slow. Not this row.

**E. Narrow `CODE_SCOPE_MD_KEEP` only (TK-319 alone).** Fixes the tiles for `tasks/`/HANDOFF
writes but leaves every close and every doc freeze paying the full `lean`. Necessary, not
sufficient.

**Also, independent of the choice:** fix finding 2 (keep `CLAUDE.md` in `t2c` or make
`tests/test_tk301_engine_ref_pin.py` a `records` reader), and widen the `_ROOT_PATH` survey to
single quotes and `os.path.join`. Sabotage: revert the fix, watch the widened survey name
`tests/test_tk301_engine_ref_pin.py`.

## 5. Recommendation

C, built under TK-319 as one change (it touches the same files: `scripts/gate_status.py`,
`formal/verify.sh`, `scripts/gate_lock.py`, `tests/test_gate_status.py`, `docs/gate-runbook.md`),
with A folded in and E as its tiles half. Finding 2 first, as a separate small fix, because it is a
live fail-open today. The push rule becomes: `lean` and the nine tiles green on their scopes,
`records` green on the exact tree pushed.

## 6. Feedback entry

`docs/context-engine-feedback.md` already has "2026-12-07: record commits and the gate's
freshness keys fight over sequencing (case study)". A dated recurrence note (2026-12-11, owner's
words verbatim) was appended to that entry rather than a new one.

## Open calls

1. **Merge TK-328 into TK-319, or keep it separate?** Merge: one coupled change in one agent,
   which the contract's disjoint-ownership rule asks for; cost: TK-319 grows from S/M to M/L and
   its acceptance gains the `records` phase. Separate: TK-328 closes on this doc as an
   investigation and TK-319 cites it; cost: two rows whose code changes cannot land
   independently. Recommended: close TK-328 on this doc and amend TK-319's acceptance.
2. **Does `records` run `context-engine lint`?** CI's `verify.sh` has no engine env. Options: run
   it in `records` when the env exists (local) and rely on CI's `engine-lint` job remotely (the
   phase's verdict then differs by machine), or keep it the separate last step of the gate as
   today (one more command per push).
3. **Does the push of a records-only change still need the whole gate?** With C, a push whose
   `lean`/tile scopes are unchanged since a green run, plus `records` green on HEAD, is covered by
   construction. The contract says "every push runs the whole gate"; CLAUDE.md wins where it
   narrows, so this needs a recorded decision (TK-319's acceptance already asks for it).
4. **The `lake` lock granularity.** Shared/exclusive needs a reader-writer lock in
   `scripts/gate_lock.py`, which today is one exclusive lock; the simpler alternative is two
   exclusive locks (`lake` held by `lean` and by each conf tile, `pytest-tests` by tests tiles),
   which serialises conf tiles with each other (they are serialised today anyway).
