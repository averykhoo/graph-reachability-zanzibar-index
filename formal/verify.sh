#!/usr/bin/env bash
# One-command green gate for the formal-verification effort (plan C4 / Phase 6).
# Runs from the repo root or anywhere. Requires elan on PATH (or ~/.elan/bin).
#
#   bash formal/verify.sh                 # all gates, one shot (uncapped / CI)
#   bash formal/verify.sh lean            # steps 1-4 only  (Lean build + audit)
#   bash formal/verify.sh conf-tile:1/5   # step 5, tile 1 of 5 of the conformance dir
#   bash formal/verify.sh tests-tile:1/8  # step 5, tile 1 of 8 of tests/
#   bash formal/verify.sh pg              # the server-backed tests, on ZANZIBAR_TEST_DSN (TK-343)
#   bash formal/verify.sh pg-tile:1/5     # tile 1 of 5 of them, on a database of its own (CI)
#   bash formal/verify.sh pg-merge:5      # the whole-leg check over the 5 tiles' evidence (no DSN)
#   bash formal/verify.sh conf-heavy      # step 5, the one heavy file      (legacy split)
#   bash formal/verify.sh conf-rest       # step 5, the dir minus that file (legacy split)
#
# PHASED MODE (the split gate). The one-shot run is ~18-20 min and does NOT fit a
# 10-min execution cap (e.g. an agent harness). The phase args partition the SAME
# work -- same anti-vacuous guards, no coverage gaps -- into cap-fitting pieces an
# unattended runner can execute in sequence. RECOMMENDED SEQUENCE (2026-07-26):
#
#     lean → conf-tile:1/5 … conf-tile:5/5 → tests-tile:1/8 … tests-tile:8/8
#
# The `tests-tile:I/K` phases are new on 2026-07-27 and are the reason the whole
# gate is now mechanical. `tests/` (728 tests: the 4-way validation matrix, the
# lookup-surface oracle gate, the hypothesis campaign, the snapshot gate) had NO
# branch in this script -- running it was an agent typing `pytest tests/` and
# reading the tail, with no floor, no skipped/xfailed parse and no exit-code
# assertion. It now goes through exactly the same guards as conformance.
#
# Warm timings on the dev box (2026-07-26): lean ~0.5-3 min, each conf tile 170-235 s
# (<= 40% of the 600 s cap). Phase order matters only in that `lean` builds the zcli
# binary the conf phases preflight on -- run it first.
#
# The legacy 3-phase sequence (`lean` → `conf-heavy` → `conf-rest`) still works and is
# still gap-free, but `conf-rest` measured 579 s against the 600 s cap on 2026-07-26
# (`formal/history/` filed "consider splitting the phase" on 2026-07-19g) -- hence the
# tiles. Use the tiles; `conf-heavy`/`conf-rest` are kept for older runbooks and for a
# quick single-file rerun.
#
# COVERAGE IS STRUCTURAL, NOT A HARD-CODED FILE LIST:
#   * `conf-tile:I/K` collects `formal/conformance/` fresh, asserts the collected total
#     is at least $MIN_CONF_ALL, then runs the node ids whose 0-based collection index
#     is congruent to I-1 (mod K). Every collected node lands in EXACTLY ONE tile, so
#     the K tiles partition the directory by construction -- a newly added test file,
#     corpus or parametrization is automatically covered by exactly one tile, and the
#     per-tile size is checked against the partition arithmetic.
#   * `conf-rest` remains "the dir MINUS $HEAVY_CONF" via --ignore, so the legacy
#     `conf-heavy` + `conf-rest` pair also still tiles the whole dir.
#
# Checks, in order (ALL hard gates as of 2026-07-10 -- the tree reached 0 sorries):
#   1. Lean library builds (lake build)          -- all theorem statements typecheck
#   2. soundness-hole inventory == 0 (HARD)      -- sorry / admit / sorryAx /
#      native_decide / custom `axiom` declarations, over EVERY project .lean file
#   3. conformance CLI builds (lake build zcli)  -- output tee'd into the same
#      'declaration uses sorry' grep as step 1
#   4. axiom audit (ZanzibarProofs.Audit, HARD)  -- no sorryAx / ofReduceBool / custom
#      axioms may appear; only propext, Classical.choice, Quot.sound; PLUS a
#      hard-coded floor on the number of audited theorems; PLUS (2026-07-27,
#      ZT-P2-5) three checks that make the audit an IDENTITY and a STATEMENT
#      check rather than a bare COUNT:
#        4a IDENTITY  -- the live `#print axioms` name set must be a SUPERSET of
#           formal/audited_theorems.txt, so deleting `#print axioms graph_correct`
#           and adding `#print axioms Nat.add_comm` (count unchanged!) now FAILS
#        4b STATEMENT -- formal/conformance/statement_pin.py diffs each headline
#           theorem's statement text against formal/headline_statements.txt, so
#           `theorem graph_correct : True := trivial` -- which BUILDS, carries no
#           `sorry` TOKEN, and audits clean -- now FAILS
#        4c DEFINITION (2026-07-27, ZT-P5-LEG0) -- the same script also diffs the
#           full text of every project declaration those statements DEPEND ON
#           against formal/headline_definitions.txt, so deleting the `twoStrata`
#           FIELD of `structure W4Fragment` -- which weakens `graph_correct` while
#           leaving its pinned statement byte-identical and changing no
#           declaration name, defeating both 4a and 4b -- now FAILS
#        4d ANCHORS   -- formal/conformance/anchor_check.py resolves every
#           `file::symbol` anchor in formal/CORRESPONDENCE.md (the model<->code
#           map, which had NO drift detector at all)
#        4d2 CONTENT (P13) -- formal/conformance/claim_rot.py hashes the BODY of
#           every anchored symbol into formal/correspondence_anchor_pin.txt, so a
#           symbol that changed under an unchanged name is RED, and
#        4d3 PROSE -- the same script refuses an N/M or "N of M" claim in the map
#           that neither cites a test / the generated counts block nor is dated
#           and marked past (the retracted-but-live "82/82" of 2026-08-16)
#      plus: a headline theorem reporting "does not depend on any axioms" is
#      treated as SUSPICIOUS -- a real theorem over this development depends on
#      at least propext.
#   5. Python conformance suite passes           -- sem vs oracle vs set engine,
#      plus (Phase 6) the Lean OPERATIONAL graph model (zcli mode "graph",
#      GraphIndex/Exec.lean) vs the real Python graph index over the
#      W4Fragment corpora; with count floors and zero tolerance for
#      skipped/xpassed/deselected. `xfailed` is zero for conformance and carries a
#      DECLARED budget for tests/ ($MAX_TESTS_XFAILED, 0 today) -- CLAUDE.md
#      endorses a strict xfail there as a PIN on a filed divergence, and a blanket
#      zero would push the next author to delete the pin instead of the divergence.
#
# GATE SELF-DEFENCE (zero-trust review 2026-07-26, ZT-P2-1..6). Every hard-coded
# number below is a FLOOR asserted with -ge, so ADDING theorems/tests never fails the
# gate; only REMOVING assurance does. Lowering any of them must be a deliberate,
# reviewed edit to this file -- that is the whole point: before this, deleting audited
# theorems or conformance corpora kept the gate green.

set -uo pipefail

USAGE="usage: verify.sh [all|lean|records|conf-tile:I/K|tests-tile:I/K|pg|pg-tile:I/K|pg-merge:K|conf-heavy|conf-rest]
       records         the record readers (TK-319): doc_counts --check (4e), handoff_lint
                       (4f), the reader tests gate_status.py --records-readers names, and
                       context-engine lint where the engine env exists. ~1-2 min; keyed on
                       EVERY file, so a records-only edit costs this phase, not lean.
       conf-tile:I/K   1 <= I <= K; the K tiles partition formal/conformance/
                       (recommended: conf-tile:1/5 .. conf-tile:5/5; K is free --
                        raise it when a tile approaches the ~600 s command cap)
       tests-tile:I/K  the same tiling over tests/ (recommended K=8). Until
                       2026-07-27 tests/ was outside the mechanical gate entirely:
                       an agent typed 'pytest tests/' and read the tail, with no
                       count floor, no skipped/xfailed check, and no proof that a
                       tile collected anything (ZT gate audit C1/M9).
       pg              the tests/ modules that run against a server (scripts/pg_leg.py
                       derives them), on the PostgreSQL database ZANZIBAR_TEST_DSN names,
                       which they WIPE. Fails without a DSN. Not part of 'all'; ~55 min.
       pg-tile:I/K     1 <= I <= K; the K tiles partition what 'pg' runs. Each needs a database
                       of its own, and writes .gate-runs/pg-tile-IofK.json on success.
       pg-merge:K      reads those K files and makes the whole-leg check of 'pg': every module
                       used the server, the floor, the skip budget, no tile missing or stale."

PHASE="${1:-all}"
TILE_I=""; TILE_K=""; SUITE_KIND="conf"; PG_K=""
case "$PHASE" in
  all|lean|records|pg|conf-heavy|conf-rest) ;;
  conf-tile:*/*|tests-tile:*/*|pg-tile:*/*)
    case "$PHASE" in tests-tile:*) SUITE_KIND="tests" ;; pg-tile:*) SUITE_KIND="pg" ;; esac
    _spec="${PHASE#*-tile:}"
    TILE_I="${_spec%%/*}"; TILE_K="${_spec##*/}"
    case "$TILE_I" in ''|*[!0-9]*) echo "$USAGE"; exit 2;; esac
    case "$TILE_K" in ''|*[!0-9]*) echo "$USAGE"; exit 2;; esac
    { [ "$TILE_K" -ge 1 ] && [ "$TILE_I" -ge 1 ] && [ "$TILE_I" -le "$TILE_K" ]; } \
      || { echo "$USAGE"; exit 2; }
    ;;
  pg-merge:*)
    PG_K="${PHASE#pg-merge:}"
    case "$PG_K" in ''|*[!0-9]*) echo "$USAGE"; exit 2;; esac
    [ "$PG_K" -ge 1 ] || { echo "$USAGE"; exit 2; }
    ;;
  *) echo "$USAGE"; exit 2 ;;
esac

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# TK120 (2026-10-06): the library lives in src/zanzibar/. Every python this script
# runs -- the preflight `-c` probes, `-m formal.conformance.*`, pytest AND the child
# interpreters tests spawn -- must import THIS checkout's src/, never an installed copy
# (an editable install may point at another worktree). So PYTHONPATH is SET here, not
# appended to: <repo> (for the `formal`/`tests` packages) then <repo>/src. Joined with
# ':' on purpose -- MSYS converts a colon-joined POSIX path list for native Windows
# python, while a hand-written ';' list is NOT converted and lands as a mangled path.
# tests/test_tk120_package_layout.py pins the in-process and child-process halves.
export PYTHONPATH="$REPO_ROOT:$REPO_ROOT/src"
LEAN_DIR="$REPO_ROOT/formal/lean"
CONF_DIR="formal/conformance/"          # relative to REPO_ROOT (pytest is run there)
TESTS_DIR="tests/"                      # the backend suite -- see MIN_TESTS_ALL
# TK-330: EVERY gate pytest names the repo-root config. Without it a nested pytest.ini /
# pyproject.toml / tox.ini / setup.cfg under tests/ or formal/conformance/ becomes the
# inifile, and pytest then never loads the repo-root conftest.py (the TK-319 read-scope
# guard, the TK120 import check). Measured: `--rootdir` alone does NOT help; `-c` does
# (docs/gate-runbook.md "Nested pytest config"; pinned by tests/test_tk330_nested_pytest_config.py).
PYTEST_CFG=(-c "$REPO_ROOT/pytest.ini")
export PATH="$HOME/.elan/bin:$PATH"

# ---------------------------------------------------------------------------- #
# THE RUN LEDGER (2026-08-16). Until today this script left NO trace of having
# run: every phase printed to stdout and exited, so "were the nine tile phases
# run today, and against what tree?" was answerable only by archaeology on
# .pytest_cache mtimes -- which cannot tell a tile phase from a bare `pytest -k`,
# cannot say whether it PASSED, and cannot even be dated honestly (pytest's
# cache/lastfailed is CUMULATIVE: it retains entries for tests that did not
# re-run, so its contents are not the last run's verdict). The board therefore
# carried "the nine tile phases are owed" as human memory. Two artifacts per run:
#
#   .gate-runs/<stamp>-<phase>.log   this phase's full output, verbatim
#   .gate-runs/ledger.tsv            one appended row -- when, how long, phase,
#                                    PASSED/FAILED, the tree, the counts observed
#
# Read them back with `python scripts/gate_status.py`.
#
# BOTH ARE GITIGNORED, and that is load-bearing twice over: a green row is
# evidence about the machine that produced it and nobody else, AND the tree id in
# each row is a CONTENT ADDRESS over every tracked and untracked-non-ignored file
# (2026-08-17, board row GS-1) -- so an un-ignored .gate-runs/ would sit inside
# its own hash: writing a row would change the tree id the NEXT row records, and
# every row would be born stale. Do not un-ignore it. (The pre-2026-08-17 id
# hashed `git status --porcelain` + `git diff HEAD` and reached the same
# conclusion by a different route; the requirement is unchanged, and it now bites
# for a merely-untracked ledger as well as a tracked one.)
#
# THE LEDGER MUST NEVER CHANGE A VERDICT. Every write below is best-effort and
# non-fatal: a full disk loses the record, not the gate. The one exception runs
# in the opposite direction (see gate_on_exit): rc=0 WITHOUT the final PASSED
# banner is recorded INCONSISTENT and forced nonzero, because a gate that exits 0
# without finishing is this repo's house failure mode, not a logging concern.
#
# ⚠ THE TEE FOOTGUN, wired into the gate itself. This wrapper pipes the whole run
# through `tee`, and a pipeline's $? is the LAST command's status -- tee's, which
# is 0 essentially always. That is CLAUDE.md footgun #1, and getting it wrong
# here would make every FAILED phase exit 0 for every caller in the repo. Hence
# ${PIPESTATUS[0]}, and the positive control recorded in docs/gate-runbook.md
# §"The run ledger": a deliberately-failed phase must still exit nonzero.
# ---------------------------------------------------------------------------- #
GATE_RUNS_DIR="${ZANZIBAR_GATE_RUNS_DIR:-$REPO_ROOT/.gate-runs}"
GATE_PHASE_SLUG="$(printf '%s' "$PHASE" | sed 's#:#-#g; s#/#of#g')"

if [ "${ZANZIBAR_GATE_LOG:-1}" != "0" ] && [ -z "${ZANZIBAR_GATE_LOG_CHILD:-}" ]; then
  # Parent pass: re-exec self with output tee'd to a per-run file, then exit with
  # the CHILD's status. The child (below) writes the ledger row, so exactly one
  # row exists per run and it is written by the process that knows the counts.
  # A run killed mid-phase (the ~10-min harness cap) therefore leaves a log file
  # and NO row -- which reads as "did not complete", the safe direction, and is
  # what gate_status.py reports as an incomplete run.
  if mkdir -p "$GATE_RUNS_DIR" 2>/dev/null; then
    ZANZIBAR_GATE_RUN_LOG="$GATE_RUNS_DIR/$(date +%Y%m%d-%H%M%S)-$GATE_PHASE_SLUG.log"
    export ZANZIBAR_GATE_RUN_LOG ZANZIBAR_GATE_LOG_CHILD=1
    bash "${BASH_SOURCE[0]}" "$@" 2>&1 | tee "$ZANZIBAR_GATE_RUN_LOG"
    _pipes=("${PIPESTATUS[@]}")
    [ "${_pipes[1]:-0}" = "0" ] \
      || echo "WARN: tee exited ${_pipes[1]} -- $ZANZIBAR_GATE_RUN_LOG may be truncated" >&2
    exit "${_pipes[0]}"
  fi
  echo "WARN: cannot create $GATE_RUNS_DIR -- running without a run log" >&2
fi

# ---------------------------------------------------------------------------- #
# Ledger, child side. Phases call gate_fact to record a count as they observe it
# -- incrementally, so a FAILED row still carries whatever the run got to before
# it died. The row itself is written from the EXIT trap, the one hook that covers
# all ~30 `exit 1` paths plus an unexpected death without touching any of them.
#
# ⚠ THIS BLOCK MUST STAY ABOVE THE FIRST `exit` IN THE SCRIPT BODY. It was first
# written down beside `BUILD_LOG=$(mktemp)`, ~230 lines lower, and the sabotage
# run caught what that costs: `MIN_CONF_ALL=99999` fails the floor-consistency
# check at line ~290, which is ABOVE the trap, so the phase exited 1 with a full
# output log and NO ledger row -- a real failure that gate_status.py could only
# report as "incomplete", when it knew perfectly well the run had FAILED.
# ---------------------------------------------------------------------------- #
GATE_STARTED="$(date +%Y-%m-%dT%H:%M:%S%z)"
GATE_FACTS=""
GATE_TREE="unknown"                     # replaced once $PY is resolved, below
GATE_REACHED_END=0                      # set to 1 only by the final banner
gate_fact() { GATE_FACTS="${GATE_FACTS:+$GATE_FACTS }$1"; }
# Start banner (user request 2026-10-13, TK141): the start time, plus an ETA from the
# duration of the last PASSED run of this same phase in the ledger, so a watcher can tell
# how long is left. Informational only: nothing parses it, and a missing ledger just drops
# the ETA. Child side, so it is the first line of the phase's output AND of its run log.
GATE_LAST_DUR="$(awk -F'\t' -v p="$PHASE" '$3 == p && $4 == "PASSED" { d = $2 } END { print d }' \
  "$GATE_RUNS_DIR/ledger.tsv" 2>/dev/null || true)"
if [ -n "$GATE_LAST_DUR" ]; then
  GATE_ETA="$(date -d "+${GATE_LAST_DUR} seconds" +%H:%M:%S 2>/dev/null || true)"
  echo "=== verify.sh: phase '$PHASE' started $(date +%H:%M:%S); last PASSED run took ${GATE_LAST_DUR}s${GATE_ETA:+, so expect ~$GATE_ETA} ==="
else
  echo "=== verify.sh: phase '$PHASE' started $(date +%H:%M:%S); no PASSED run of this phase in the ledger to estimate from ==="
fi

# ---------------------------------------------------------------------------- #
# THE RUN LOCK (2026-09-10, task `GL-1`). One gate run at a time. The full write-up
# -- what happened, why a lock and not a third runbook warning, and why staleness is
# age-based -- is the module docstring of scripts/gate_lock.py. The short version:
# on 2026-09-10 two conf-tile:1/5 runs overlapped by ~2.5 min (ledger rows 14:35:01
# +225s and 14:36:14 +196s), both redirecting to the runbook's then-fixed
# /tmp/p.log, and the caller of the PASSING one read the FAILING one's tail -- a
# green EXIT=0 over `60 failed`. Declared here, above the first `exit` in the
# script body, for the same reason the ledger block is (see the WARNING there):
# `set -u` is on and gate_on_exit runs on EVERY exit path, including the ones
# above the point where the lock is actually taken.
# ---------------------------------------------------------------------------- #
#
# THE LOCK SPLIT (TK-319, 2026-12-11; owner: "Can you run the python gate concurrently to the
# lean test?"). One lock per CLASS of phase, not one for the whole gate:
#   lake    -- lean and every conf phase. lean's step 3 rebuilds zcli and the conf tiles spawn
#              it; two of those at once was the 2026-09-10 0xC0000142 race above.
#   tests   -- the tests tiles. tests/ never spawns zcli and never touches formal/lean/.lake
#              (READ 2026-12-11), so ONE tests tile may run beside lean or a conf tile.
#              `pg` is in this class too: its tests drop every table of the database the DSN
#              names, so it must not overlap a tests tile run on the same DSN (TK-343).
#   records -- the records phase (read-only on the tree; its pytest runs share nothing).
#   `all` takes all three. Same-class phases still refuse each other.
# What the overlap shares, checked first-hand 2026-12-11 (docs/tk319-records-phase-2026-12-11.md):
# ledger.tsv appends (3 writers x 5000 `printf >>` rows: 15000/15000 intact), .hypothesis
# (mkstemp + rename, OSError swallowed), .pytest_cache (NOT atomic: every gate pytest now runs
# with `-p no:cacheprovider`, so the gate writes no cache at all), the run log and tile
# argument files (named per phase).
case "$PHASE" in
  tests-tile:*|pg|pg-tile:*|pg-merge:*) GATE_LOCK_CLASSES="tests" ;;
  records)      GATE_LOCK_CLASSES="records" ;;
  all)          GATE_LOCK_CLASSES="lake tests records" ;;
  *)            GATE_LOCK_CLASSES="lake" ;;    # lean, conf-tile:*, conf-heavy, conf-rest
esac
gate_lock_file() { printf '%s/gate-%s.lock' "$GATE_RUNS_DIR" "$1"; }
GATE_LOCK_OWNER="$$-$(date +%s)-${RANDOM:-0}"
GATE_LOCKS_HELD=""                      # the classes acquired so far, released by the trap

# The tree the run STARTED against, so a green row can be matched to the working
# copy it certifies. Delegated to scripts/gate_status.py --tree-id so the writer
# and the reader cannot compute it two different ways: a status tool that derived
# "same tree" differently from the recorder would report a freshness that never
# existed. (Same reason doc_counts generates and checks with one function.)
#
# ⚠ IT MUST NOT INVENT AN ID, AND IT MUST NOT FAIL SILENTLY. Since 2026-08-17
# `--tree-id` exits nonzero rather than returning a plausible id when it cannot
# read the tree (that was the third GS-1 fail-open: a failed `git status` used to
# be coalesced into the CLEAN id). This wrapper still degrades to `unknown` --
# the ledger never changes a verdict -- but `unknown` matches NOTHING in
# gate_status.py, so the run silently earns no coverage. Hence the WARN: a phase
# that passes but does not count is exactly the outcome an operator must be told
# about rather than discover at push time.
#
# ⚠ IT IS PHASE-SCOPED SINCE 2026-08-17 (board row `GS-2`). `--phase "$PHASE"` makes
# gate_status compute the id over only the inputs THAT phase can read: the pytest
# tiles get a `code`-scoped id (no *.md, no benchmarks/), `lean` keeps the full one
# because steps 4d/4e/4f genuinely read markdown. Passing the phase is not optional
# decoration -- omit it and the writer records an `all`-scoped id under a tile
# phase, which the reader then compares against the `code`-scoped id and never
# matches, so every tile row would be born stale. An UNRECOGNISED phase name falls
# back to the widest scope, so a typo over-invalidates instead of under-invalidating.
gate_tree_id() {
  local out rc=0
  out=$( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/gate_status.py" --tree-id \
           --phase "$PHASE" 2>&1 ) || rc=$?
  if [ "$rc" != "0" ] || [ -z "$out" ]; then
    { echo "WARN: cannot identify the working tree, so this run's ledger row will record"
      echo "      tree=unknown -- which matches NOTHING, so this run will NOT count as"
      echo "      coverage on any tree, however green it is. Reason:"
      printf '        %s\n' "${out:-(no output)}"
    } >&2
    out=""
  fi
  printf '%s' "${out:-unknown}"
}

gate_write_row() {
  local status="$1" rc="$2" ledger="$GATE_RUNS_DIR/ledger.tsv"
  [ -n "${ZANZIBAR_GATE_RUN_LOG:-}" ] || return 0   # logging disabled or unavailable
  [ -f "$ledger" ] \
    || printf '# started\tdur_s\tphase\tstatus\ttree\tfacts\tlog\n' >>"$ledger" 2>/dev/null
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$GATE_STARTED" "$SECONDS" "$PHASE" "$status" "$GATE_TREE" \
    "rc=$rc${GATE_FACTS:+ $GATE_FACTS}" "$(basename "$ZANZIBAR_GATE_RUN_LOG")" \
    >>"$ledger" 2>/dev/null || true
}

gate_on_exit() {
  local rc="$1" status
  [ -z "${BUILD_LOG:-}" ] || rm -f "$BUILD_LOG"   # may be unset: see the ⚠ above
  if [ "$rc" = "0" ] && [ "$GATE_REACHED_END" = "1" ]; then
    status=PASSED
  elif [ "$rc" = "0" ]; then
    status=INCONSISTENT
  else
    status=FAILED
  fi
  gate_write_row "$status" "$rc"
  # Release AFTER the row is written (the lock covers the whole run, bookkeeping
  # included) but BEFORE the INCONSISTENT branch below, which exits and would
  # otherwise leak the lock on exactly the path that already went wrong. Failure
  # to release is reported and never changes the verdict -- a leaked lock makes
  # the NEXT run refuse, which is the safe direction, and gate_lock.py steals it
  # by age anyway.
  # Only the classes THIS run acquired: a run refused on its second class must release its
  # first, and must never release the incumbent's.
  local _cls _lf
  # The heartbeat first (scripts/gate_heartbeat.sh), so no beat lands after the release. It
  # would exit by itself anyway once the locks are gone or this shell is.
  if [ -n "${GATE_HEARTBEAT_PID:-}" ]; then
    kill "$GATE_HEARTBEAT_PID" 2>/dev/null
    GATE_HEARTBEAT_PID=""
  fi
  for _cls in $GATE_LOCKS_HELD; do
    _lf="$(gate_lock_file "$_cls")"
    "$PY" "$REPO_ROOT/scripts/gate_lock.py" release "$_lf" \
      --owner "$GATE_LOCK_OWNER" >/dev/null || \
      echo "WARN: could not release $_lf -- the next run will refuse until" \
           "it is removed or ages out" >&2
  done
  GATE_LOCKS_HELD=""
  if [ "$status" = "INCONSISTENT" ]; then
    # NOT a logging concern. The script reached `exit 0` without printing its
    # final banner, i.e. it reported success without running to the end of the
    # phase it was asked for. Every caller in this repo -- the runbook recipe,
    # the push gate, an unattended agent -- reads exit 0 as "this phase passed".
    echo "FAIL: verify.sh is exiting 0 WITHOUT its final PASSED banner: phase '$PHASE'"
    echo "      did not run to completion, so exit 0 would be a green report for"
    echo "      work that did not happen. Forcing a nonzero exit."
    exit 1
  fi
}

trap 'gate_on_exit $?' EXIT
# Without these, a Ctrl-C / harness TERM kills the child before the EXIT trap
# runs and the run leaves a log with no row. It still would under SIGKILL --
# which is correct: no row means "no completed run", never a silent PASSED.
trap 'exit 130' INT
trap 'exit 143' TERM

# ---------------------------------------------------------------------------- #
# Interpreter resolution (ZT-P2-6). This used to hard-code one dev box's conda
# path, so `bash formal/verify.sh` as documented in CLAUDE.md could not run on any
# other machine without ZANZIBAR_PY. ZANZIBAR_PY still wins outright when set;
# otherwise try an ordered list of plausible env locations (including $HOME- and
# $CONDA_PREFIX-derived ones) and finally whatever `python` is on PATH -- accepting
# only a candidate that can actually import the project's deps. The fail-loud
# preflight below still runs on whatever is resolved.
# ---------------------------------------------------------------------------- #
ENV_NAME="graph-reachability-zanzibar-index"

py_usable() { [ -n "${1:-}" ] && "$1" -c "import pytest, sqlmodel" >/dev/null 2>&1; }

resolve_py() {
  local c
  for c in \
    "$HOME/anaconda3/envs/$ENV_NAME/python.exe" \
    "$HOME/miniconda3/envs/$ENV_NAME/python.exe" \
    "$HOME/mambaforge/envs/$ENV_NAME/python.exe" \
    "$HOME/anaconda3/envs/$ENV_NAME/bin/python" \
    "$HOME/miniconda3/envs/$ENV_NAME/bin/python" \
    "C:/Users/user/anaconda3/envs/$ENV_NAME/python.exe" \
    "C:/Users/avery/anaconda3/envs/$ENV_NAME/python.exe" \
    "/c/ProgramData/anaconda3/envs/$ENV_NAME/python.exe" \
    "${CONDA_PREFIX:-}/python.exe" \
    "${CONDA_PREFIX:-}/bin/python"
  do
    py_usable "$c" && { printf '%s' "$c"; return 0; }
  done
  for c in python python3; do
    if command -v "$c" >/dev/null 2>&1; then
      local p; p="$(command -v "$c")"
      py_usable "$p" && { printf '%s' "$p"; return 0; }
    fi
  done
  # Nothing usable found: return the canonical path so the preflight can name it.
  printf '%s' "$HOME/anaconda3/envs/$ENV_NAME/python.exe"
  return 1
}

if [ -n "${ZANZIBAR_PY:-}" ]; then
  PY="$ZANZIBAR_PY"
else
  PY="$(resolve_py)"
fi

# Snapshot the tree as early as $PY allows, so even a floor-consistency or
# preflight failure records WHICH tree it failed on. An unusable $PY -- or a git
# or IO failure, which `--tree-id` now refuses to paper over -- leaves it
# "unknown" rather than failing the run: the ledger never changes a verdict. It
# is not silent, though; gate_tree_id WARNs, because an `unknown` row buys no
# coverage at all (see its ⚠ above).
GATE_TREE="$(gate_tree_id)"

# Take the run lock (see the block above and scripts/gate_lock.py). As early as
# $PY allows and before ANY phase work, so a refused run costs a second and
# certifies nothing. A refusal is deliberately a FAILED row rather than a silent
# no-op: "this run did not certify anything" is exactly what the ledger should say
# about it, and gate_status.py already treats a non-PASSED row as no coverage.
# One class at a time, in the fixed order above, so two multi-class runs cannot deadlock.
for _cls in $GATE_LOCK_CLASSES; do
  _lrc=0
  "$PY" "$REPO_ROOT/scripts/gate_lock.py" acquire "$(gate_lock_file "$_cls")" \
    --phase "$PHASE" --owner "$GATE_LOCK_OWNER" || _lrc=$?
  if [ "$_lrc" -eq 3 ]; then   # gate_lock.py::EXIT_REFUSED: a live run holds it (TK-338)
    gate_fact "refused=lock-held:$_cls"
    echo "FAIL: refusing to start '$PHASE' while another gate run holds the '$_cls' lock."
    exit 1
  elif [ "$_lrc" -ne 0 ]; then # anything else is NOT a held lock (TK-338): say so, with the code
    gate_fact "refused=lock-error:$_cls"
    echo "FAIL: refusing to start '$PHASE': taking the '$_cls' lock failed (gate_lock.py rc=$_lrc; no other run is implied, see the error above)."
    exit 1
  fi
  GATE_LOCKS_HELD="${GATE_LOCKS_HELD:+$GATE_LOCKS_HELD }$_cls"
done
# The HEARTBEAT (TK-319, 2026-12-11): staleness is judged by the age of the lock's last beat,
# not of the run, because live tiles ran past 3600 s once phases could overlap (the 2026-12-11
# ledger: tests-tile:4/4 5120 s; scripts/gate_lock.py's docstring). It re-stamps every lock
# this run holds each GATE_HEARTBEAT_S, and exits by itself when this shell's pid is gone
# (verify.sh killed hard) or the locks are no longer ours; the EXIT trap also kills it. Its
# output goes nowhere, so it never holds the caller's pipe open. The default equals
# scripts/gate_lock.py::HEARTBEAT_S (pinned by tests/test_gate_lock.py).
GATE_HEARTBEAT_S="${ZANZIBAR_GATE_HEARTBEAT_S:-60}"
_hb_files=()
for _cls in $GATE_LOCKS_HELD; do _hb_files+=("$(gate_lock_file "$_cls")"); done
"$BASH" "$REPO_ROOT/scripts/gate_heartbeat.sh" "$$" "$GATE_LOCK_OWNER" "$GATE_HEARTBEAT_S" \
  "${_hb_files[@]}" </dev/null >/dev/null 2>&1 &
GATE_HEARTBEAT_PID=$!

# ---------------------------------------------------------------------------- #
# The hard-coded assurance floors.
# ---------------------------------------------------------------------------- #
# Minimum tests the conformance directory must COLLECT. Re-measured 2026-07-28 with
# `pytest formal/conformance/ -q --collect-only`: 464 (was 450 on 2026-07-27; +14
# from the two zero-coverage corpora `wildcard_userset` / `derived_tupleset_ttu`
# and their pins -- 6 spec-side + 8 in test_conformance_nary_strata.py).
# Every `conf-tile:I/K` phase
# asserts this against the live collection BEFORE tiling, so the global coverage
# floor is checked by each tile independently -- and each tile's own pass floor is
# then its exact tile size (all selected tests must pass).
# ADDING tests never trips this. LOWERING it must be a deliberate, reviewed edit
# here -- without a floor, shrinking GRAPH_FRAGMENT to a single corpus or deleting
# test_conformance_graph.py outright kept the gate green (ZT-P2-2).
# Re-measured 2026-08-11 with `pytest formal/conformance/ -q --collect-only`: 494.
# Re-measured 2026-08-16 after adding
# test_conformance_state.py::test_no_corpus_nests_a_pure_union_inside_an_impure_one: 495.
# Re-measured 2026-08-31b after the two `P20` guard modules landed: 515
# (+15 test_w4fragment_scope_pin.py, +5 test_leaf_namespace_correspondence.py).
# Raised deliberately to restore the ZERO-HEADROOM convention -- CLAUDE.md keeps
# these floors equal to the live collected count precisely so that DELETING a
# single test turns the gate red. Leaving 495 here would have silently bought 20
# tests of slack, which is the same hole the floor exists to close.
# Re-measured 2026-09-06b with `pytest formal/conformance/ -q --collect-only`: 546.
#   +5 were ALREADY unratcheted on HEAD 9f05fbf (TK56 added five
#   test_sorry_scan.py cases without touching this file -- the leak this comment
#   block warns about, caught by measuring a clean checkout: 520 against 515);
#   +26 test_conformance_bulk_state.py (P17: bulk build vs Python-graph state over
#   every GRAPH_FRAGMENT corpus, plus the coverage pin).
# Re-measured 2026-09-22 with `pytest formal/conformance/ -q --collect-only`: 582.
#   This is a GROWTH bump AND a DRIFT REPAIR in one, and the split matters:
#   +26 were ALREADY unratcheted before this session (live 572 against a floor of
#   546 on a clean checkout of d0deced) -- i.e. 26 conformance tests could have been
#   DELETED with the gate staying green. Same leak the 2026-09-06b block above warns
#   about, found the same way: by measuring instead of assuming.
#   +10 are TK94's: +9 corpus parametrizations from the new
#   `corpus.py::SCHEMAS['derived_userset_subject']` entry (1 random, 5 remove, 3 spec
#   -- enum and generated do NOT parametrize over SCHEMAS, see
#   docs/tk94-derived-userset-corpus-2026-09-22.md §2) and +1 for
#   `test_conformance_nary_strata.py::test_schemas_carries_a_derived_userset_subject`.
#   instrument check (the floor is live, not decorative): with MIN_CONF_ALL=583 and
#   MIN_CONF_REST=448, `bash formal/verify.sh conf-tile:1/5` fails at the global
#   collection floor -- observed literally:
#     FAIL: formal/conformance/ collects only 582 test(s); the gate floor is 583.
#   and rc=1. Restored to 582, which then passes.
# Re-measured 2026-09-24 with `pytest formal/conformance/ -q --collect-only`: 843.
#   DRIFT REPAIR + GROWTH, the same leak as 2026-09-22 found the same way: the live
#   count on a clean checkout of b08a262 was 777 against this floor of 582, i.e. 195
#   conformance tests (DW-1's test_conformance_fragment.py and the widened
#   test_w4fragment_scope_pin.py) could have been DELETED with the gate green. +66
#   are TK104's formal/conformance/test_graphadmission_scope_pin.py (777 + 66 = 843).
#   Instrument check: see docs/tk104-graphadmission-scope-2026-09-24.md sec 4.
# Re-measured 2026-09-25 (TK104 decider) with the same command: 990. All +147 are
#   formal/conformance/test_conformance_fragment.py's new GraphAdmission sections
#   (A')/(G)-(J): that module collects 332, up from 185. No drift this time. The floor
#   mechanism is unchanged, so the 2026-09-24 instrument check stands.
# Re-measured 2026-09-26 (ASK-1) with the same command: 1038. All +48 are
#   formal/conformance/test_conformance_fragment.py section (K), measured with
#   -k 'reported_failures_are_refused_by_both_parsers or refusal_sweep': 48. No drift.
# Re-measured 2026-09-26 (TK106) with the same command: 1081 (first-hand). The +43
#   is attributed by the conformance subagent (docs/tk106-agent-reports-2026-09-26.md
#   § B): test_conformance_fragment.py section (L) +47 parametrized and +1 anti-vacuity,
#   (H) -1, test_conformance_spec.py -3 (the refused `derived_tupleset_ttu` corpus left
#   the spec registries), test_conformance_nary_strata.py net 0. Heavy (remove) unchanged
#   at 135, so REST moves 903 -> 946 by the same +43.
# Re-measured 2026-10-04e (TK101) with the same command: 1085 (first-hand). All +4 are
#   formal/conformance/test_conformance_enum_objstar.py (four shapes, one node each).
#   1085 - 4 = 1081, so no drift. Heavy unchanged, so REST moves 946 -> 950.
# Re-measured 2026-10-05 (TK107) with the same command: 1087 (first-hand). The +2 are
#   formal/conformance/test_graphadmission_scope_pin.py::test_ttudirect_probe_is_refused_by_
#   the_graph_compiler_on_the_unchecked_ast (two rows); test_conformance_nary_strata.py is
#   net 0 (one test renamed). 1087 - 2 = 1085, so no drift.
# Re-measured 2026-10-12c (TK102) with the same command: 1093 (first-hand). DRIFT REPAIR
#   + GROWTH: HEAD 4d24031 already collected 1089, two over this floor, so two tests
#   could have been deleted with the gate green. The +2 are TK127 (7449537, 2026-10-07):
#   test_w4fragment_scope_pin.py went from 7 to 9 test functions. The +4 are TK102:
#   test_conformance_enum.py +2 (the `derived_userset_subject` shape and
#   test_every_shape_declares_its_graph_leg) +1 (the write-order pin), and
#   test_conformance_enum_state.py +1 (test_state_leg_excludes_exactly_the_py_differential;
#   the state parametrization stays at six). 1093 - 4 - 2 = 1087. The floor mechanism is
#   unchanged, so the 2026-09-24 instrument check stands.
# MECHANICAL FROM 2026-10-13 (TK99): `doc_counts --generate` ratchets HEAVY and REST
#   independently to their live counts (never lower) and writes this floor as their
#   SUM; see the MIN_TESTS_ALL comment and doc_counts.py::ratchet_floors for why ALL is
#   derived rather than ratcheted on its own. Measured 2026-10-13: 1093 == live, zero
#   headroom, so the ratchet changes nothing here on landing.
MIN_CONF_ALL=1297

# Minimum tests `tests/` must COLLECT. Measured 2026-07-27 with
# `pytest tests/ -q --collect-only`: 728.
#
# WHY THIS EXISTS AT ALL. Until 2026-07-27 the 728-test backend suite -- the 4-way
# validation matrix, the lookup-surface oracle gate, the hypothesis campaign, the
# compiled-RuleSet snapshot gate -- was OUTSIDE this script. `verify.sh` had no
# branch that ran it; the gate was an agent typing `pytest tests/` and eyeballing
# the tail. So none of the self-defence the conformance side gained on 2026-07-26
# applied to it: no count floor, no zero-tolerance skipped/xfailed/xpassed parse,
# no exit-code assertion, no proof a tile collected anything. `tests-tile:I/K`
# reuses the conformance machinery verbatim, so all of it now does.
#
# Note the Postgres leg (`tests/test_postgres_ha.py`) is dropped at COLLECTION
# when no ZANZIBAR_TEST_DSN is set, not skipped at run time -- otherwise its skips
# would have to be tolerated here, and a tolerated skip is how coverage leaks.
# Re-measured 2026-08-11 with `pytest tests/ -q --collect-only`: 867 (was 869, 857, 846,
# 823, and 763 before that). The schema-shape corpus (tests/test_schema_shapes.py)
# accounts for the recent steps: four fixtures covering shapes the .fga corpus could not
# express, their answer grids, the corpus feature+pair floors, and the derived
# boolean-routing pin in test_schema.py.
#
# ⚠ 869 -> 867 is a LOWERING, which this file says must be deliberate and reviewed --
# so here is the review. `test_fixture_earns_its_place` was a per-fixture parametrized
# assertion (4 node ids) that per-fixture UNIQUENESS must hold. It was replaced by two
# corpus-level tests (2 node ids): `test_subsumption_register_is_current` and
# `test_corpus_pair_coverage_does_not_regress`. Net -2 collected, and the coverage is
# STRONGER, not weaker: uniqueness reddened when a new fixture legitimately re-covered
# an old fixture's features (punishing corpus growth) and it masks itself under
# leave-one-out, whereas the pair floor protects all 839 co-occurrences at once. This
# is the only lowering in this file's history; treat a future one with more suspicion.
#
# Raised 867 -> 879 on 2026-08-14 (`pytest tests/ -q --collect-only`): +12 for
# `tests/test_residue_ref_index.py`, the ResidueRef reverse-index pins.
#
# Raised 879 -> 895 on 2026-08-17 (`pytest tests/ -q --collect-only`): +16 for
# `tests/test_gate_status.py`, which pins the gate's own status tool -- until that
# day the one assurance artifact in this repo with no tests at all, and it had
# four defects to show for it (board row `GS-1`).
# Raised 895 -> 903 the same day: +8 in the same file for per-phase input scoping
# (`GS-2`), which is a FAIL-OPEN surface -- every excluded input is one that can no
# longer invalidate a cached green -- so each exclusion is pinned in a PAIR with a
# control proving the scope still covers its neighbourhood.
#
# Raised 923 -> 943 on 2026-08-28d, and this one is a DRIFT REPAIR, not a growth
# bump. CLAUDE.md states the contract for this knob outright -- "MIN_CONF_ALL /
# MIN_TESTS_ALL have ZERO headroom -- they are set equal to the live collected
# counts" -- and it had silently stopped being true: 20 tests had been added since
# the last raise without the floor following them, so 20 could have been DELETED
# with the gate staying green. The conformance side had not drifted
# (MIN_CONF_ALL 495 == live 495); only this one had.
#   measurement:  pytest tests/ -q --collect-only  ->  `943 tests collected`
#   instrument check (the floor is live, not decorative): with MIN_TESTS_ALL=944,
#   `bash formal/verify.sh tests-tile:1/4` fails at the global collection floor --
#   observed literally:
#     FAIL: tests/ collects only 943 test(s); the gate floor is 944.
#   and rc=1. Restored to 943, which then passes. Without that check this edit
#   would be a number changed on faith.
# Zero headroom is the POINT: it is what makes deleting one test loud. Re-measure
# and raise this whenever you add tests; that direction is always free.
#   RAISED 943 -> 1035 on 2026-08-29d: tests/test_tasktool.py (+84, the task tool's
#   suite rescued out of gitignored .scratch/ -- 40 ported cases, 13 new, and 30
#   sabotage cases turned into permanent tests) plus 8 in
#   tests/test_handoff_lint_row_ids.py for handoff_lint's tree-aware mode. Re-measured
#   the same way: `pytest tests/ -q --collect-only` -> `1035 tests collected`.
#   Instrument check repeated at the new value: with MIN_TESTS_ALL=1036,
#   `bash formal/verify.sh tests-tile:1/4` fails at the global collection floor --
#   observed literally:
#     FAIL: tests/ collects only 1035 test(s); the gate floor is 1036.
#   and rc=1. Restored to 1035, which then passes.
#   RAISED 1035 -> 1036 on 2026-08-30: the banner-glyph check (lint check 12's fourth
#   clause) and its test. Re-measured with `pytest tests/ -q --collect-only`.
#   RAISED 1036 -> 1037 on 2026-09-05b: `tests/test_gate_status.py::
#   test_tree_id_survives_a_commit_of_a_deletion_or_rename` (GS-1 in the content
#   scheme: a pending deletion's `absent` marker moved the id at commit).
#   Re-measured with `pytest tests/ -q --collect-only` -> `1037 tests collected`.
#   RAISED 1037 -> 1053 on 2026-09-06b: +1 was already unratcheted on HEAD 9f05fbf
#   (TK56's `test_tasktool.py::test_new_ratchets_the_floor_to_the_measured_total_
#   and_never_lowers_it` landed without this file; clean checkout collected 1038),
#   +15 `tests/test_reg_empty_relation_name.py` (TK55: an empty declared relation
#   name is now refused by both parsers). Re-measured -> `1053 tests collected`.
#   RAISED 1053 -> 1089 on 2026-09-06c (Phase B-prime prerequisites): +30
#   `tests/test_handoff_lint_b_prime.py` (check 2's tree fallback, the new
#   check_session_receipt -- 24 of them the parametrised receipt shapes) and +6 in
#   `tests/test_tasktool.py` (ack adoption, lint check 13, newest-first `show`, and
#   their three sabotage twins). Re-measured -> `1089 tests collected`.
#   RAISED 1089 -> 1091 on 2026-09-06d (Phase B-prime cutover): net +2 in
#   `tests/test_tasktool.py` -- ten `sync`/`ack` tests became one 11-way parametrised
#   refusal test, plus the reappearing-BANNER.md and check-13-is-gone tests.
#   Re-measured -> `1091 tests collected`.
#   RAISED 1091 -> 1094 on 2026-09-08 (TK59, lint check 14): +2 in
#   `tests/test_tasktool.py` (`test_sabotage_rf_path`, `test_sabotage_rf_symbol`),
#   and +1 THAT WAS ALREADY UNRATCHETED on the committed tree -- a clean checkout
#   collected 1092 against this floor of 1091, so one test of headroom had
#   re-accumulated since 2026-09-06d without anyone raising it. That is the same
#   miss `tasks/config.json`'s min_tasks_parsed provenance records four consecutive
#   sessions of, in the same shape, and it is why the mechanical ratchet exists
#   there and not here. Re-measured with `pytest tests/ -q --collect-only` ->
#   `1094 tests collected`.
#   RAISED 1094 -> 1131 on 2026-09-10b (GL-1): +20 `tests/test_gate_lock.py` (the gate
#   run lock -- see scripts/gate_lock.py), and +17 THAT WERE ALREADY UNRATCHETED on the
#   committed tree: a clean checkout at 3ac7fd2 collected 1111 against this floor of
#   1094, so seventeen tests of headroom had re-accumulated since 2026-09-08. That is
#   now the THIRD consecutive raise to find pre-existing headroom (1 on 2026-09-08, 1 on
#   2026-09-06d's predecessor, 17 here) -- the miss is not occasional, and the honest
#   reading is that "re-measure and raise whenever you add tests" is a rule this repo
#   does not reliably keep by hand. `tasks/config.json`'s min_tasks_parsed solved the
#   same problem with a mechanical ratchet on the write path; there is no equivalent
#   here, and a session that only ADDS tests never sees a red to remind it. Carried as a
#   "Still owed" bullet in HANDOFF.md rather than fixed in the same change.
#   Re-measured with `pytest tests/ -q --collect-only` -> `1131 tests collected`.
#   RAISED 1131 -> 1209 on 2026-09-19 (TK82): +16 `tests/test_cascade_fixpoint_tier.py`
#   (the opt-in 'fixpoint' paranoia tier, its permanent reconciled-union sabotage and
#   its controls), and +62 THAT WERE ALREADY UNRATCHETED -- this tree collected 1193
#   before those 16 landed, against this floor of 1131. That is the FOURTH consecutive
#   raise to find pre-existing headroom, and by far the largest (1, 17, and now 62), so
#   the drift is accelerating rather than occasional: sixty-two tests could have been
#   deleted with the gate green. The "Still owed" bullet in HANDOFF.md asking for a
#   mechanical ratchet here -- the equivalent of tasks/config.json's min_tasks_parsed --
#   is now the fourth piece of evidence for itself and is NOT fixed in this change.
#   Re-measured with `pytest tests/ -q --collect-only` -> `1209 tests collected`.
# Re-measured 2026-09-22 with `pytest tests/ -q --collect-only`: 1279. This is a PURE
#   DRIFT REPAIR -- TK94 added nothing under `tests/` (measured: no module under
#   tests/ reads `formal.conformance.corpus` at all; the only reference into that
#   package is `tests/test_admission_rejected.py:410`, which imports `backends`), so
#   all 70 of the slack accumulated unratcheted and 70 tests could have been DELETED
#   with the gate staying green. Repaired here because TK94's own trap says to
#   re-measure this knob rather than estimate it, and measuring it is what found the
#   drift. The conformance side had drifted too, by 26 -- see MIN_CONF_ALL.
#   instrument check (the floor is live, not decorative): with MIN_TESTS_ALL=1280,
#   `bash formal/verify.sh tests-tile:1/4` fails at the global collection floor --
#   observed literally:
#     FAIL: tests/ collects only 1279 test(s); the gate floor is 1280.
#   and rc=1. Restored to 1279, which then passes.
# Re-measured 2026-09-25 with `pytest tests/ -q --collect-only`: 1288. +5 are TK104's
#   tests/test_graph_admission_report.py. The other +4 are DRIFT: with that file
#   --ignore'd the count is 1283, so four tests had accumulated unratcheted before this
#   session. Mechanism unchanged; the instrument check above stands.
# Re-measured 2026-09-26 (ASK-1) with the same command: 1328. +41 are the new
#   tests/test_schema_self_consistency.py (collect-only: 41), +1 is
#   test_generator_coverage.py's guard becoming a two-case parametrize, and -2 are
#   test_schema_shapes.py's two `via_undeclared` queries, removed with the fixture arm
#   ASK-1 made unparseable (41 + 1 - 2 = 40). No drift.
# Re-measured 2026-09-26 (ASK-2) with the same command: 1336. +8 are the new
#   tests/test_unproven_extension_warning.py (collect-only: 8). No drift.
# Re-measured 2026-09-26 (TK106) with the same command: 1405. MEASURED as a test-id diff
#   against HEAD 9d1bedf (collect-only in a throwaway worktree: 1328): 101 new, 24 gone.
#   New: test_tupleset_must_be_direct.py +75, test_unproven_extension_warning.py +8
#   (ASK-2, above), test_ttu_tupleset_parent_types.py +9, test_pure_union_ttu.py +4,
#   test_processor.py +2, test_generator_coverage.py +2 (two new rejection witnesses),
#   test_schema_ast.py +1. Gone: tupleset_shapes.fga's retirement (test_schema_shapes 5,
#   test_compile_snapshot 1, test_schema 1), RC1/RC2 pins rewritten or refused
#   (test_ttu_tupleset_parent_types 8), refused-shape tests converted (test_pure_union_ttu
#   4, test_processor 2), test_boolean_compile 1, test_hypothesis 1, the retired
#   `owc-on-derived-relation` witness 1. 1328 + 101 - 24 = 1405. No drift.
# Re-measured 2026-09-27 (TK108) with the same command: 1421. +7 are the new
#   tests/test_tk108_userset_tupleset_rewrite.py and +9 the new
#   tests/test_refused_shape_comments.py (collect-only: 7 and 9). The two moved genswarm
#   witnesses and the blind-audit test changed expectation, not count. 1405 + 16 = 1421.
#   No drift.
# Re-measured 2026-10-02b (TK111) with the same command: 1512. +5 are the new
#   tests/test_tk111_stall_aware_freshness.py (collect-only: 5). The other +86 are
#   DRIFT: with that file --ignore'd the count is 1507, which is exactly what
#   FINAL_REVIEW.md's generated block already said, so the block was regenerated after
#   1421 and this floor was not. The tests/ commits since are the 2026-09-27d session's
#   (5eff958 P12, aae414e + 57a05b7 P13, 5863a8e + 0d79995 TK96); NOT broken down per
#   file. TK99 (ratchet mechanically) is the row that would make this unnecessary.
# Re-measured 2026-10-03b (TK111 S5 + TK112) with the same command: 1530. +10 are the new
#   tests/test_tk111_path_count_bound.py and +8 the new tests/test_tk112_cap_policy.py
#   (collect-only: 10 and 8). test_tk111_stall_aware_freshness.py's fan-out stall pin was
#   REWRITTEN in place as the no-stall pin (still 5). 1512 + 18 = 1530. No drift.
# Re-measured 2026-10-03b (TK113) with the same command: 1575. +45 are the new
#   tests/test_tk113_remove_node_fence.py (collect-only: 45). 1530 + 45 = 1575. No drift.
# Re-measured 2026-10-04f (TK121) with the same command: 1744. +9 are the new
#   tests/test_tk121_stall_recovery.py (collect-only: 9). The other +160 are DRIFT, not
#   new loss or gain: with that file --ignore'd the count is 1735, exactly what
#   FINAL_REVIEW.md's generated block already said, so the 2026-10-04 sessions (TK114-
#   TK117, TK101) regenerated the block and did not ratchet this floor. NOT broken down
#   per file. 1735 + 9 = 1744.
# Re-measured 2026-10-04g (NEXT cap 3 -> 5) with the same command: 1745. +1 is the new
#   tests/test_handoff_lint_b_prime.py::test_next_cap_matches_the_shipped_tree_budget.
#   1744 + 1 = 1745. No drift.
# LOWERED 1745 -> 1717 on 2026-10-06 (TK120 commit A, user decision 2026-10-06b: delete
#   legacy/). DELIBERATE, not drift: exactly the 28 cases that ran only against the
#   deleted legacy indexes -- tests/test_index.py 7 functions x IndexV1/V2/V3Polyfill
#   (21) and tests/test_integration.py 7 functions x the `v3` backend (7). Each of those
#   14 functions still runs the identical body on the live graph index (GraphIndexPolyfill /
#   GraphIndexBackend), so no assertion on live code was lost (docs/tk120-repo-restructure-
#   2026-10-05.md sec 5.0). Re-measured: `pytest tests/ -q --collect-only` -> 1717.
# RAISED 1717 -> 1740 on 2026-10-06 (TK120 B-D). +4 are the new
#   tests/test_tk120_package_layout.py; +19 are tests/test_refused_shape_comments.py, whose
#   parametrization went from 3 fixed files to the globbed schema package (12 files x 2
#   per-file tests + 3 group floors + 1 anti-vacuity test = 28, was 9). 1717 + 23 = 1740,
#   re-measured: `pytest tests/ -q --collect-only` -> 1740.
# RAISED 1740 -> 1749 on 2026-10-07 (TK122). +6 are the new
#   tests/test_tk122_table_namespace.py (collect-only: 6); +3 are the new
#   tests/test_tk122_release_metadata.py (collect-only: 3). 1740 + 9 = 1749, re-measured:
#   `pytest tests/ -q --collect-only` -> 1749. No drift.
# MECHANICAL FROM 2026-10-13 (TK99): `python -m formal.conformance.doc_counts --generate`
#   raises this floor (and MIN_CONF_HEAVY / MIN_CONF_REST / MIN_CONF_ALL) to the live
#   collected count, UPWARD ONLY (doc_counts.py::ratchet_floors, max(floor, live), the
#   scripts/task.py::ratchet_min_parsed rule), and `--check` (step 4e) refuses a floor
#   below its live count (doc_counts.py::floor_headroom). Pinned with sabotage in
#   tests/test_tk99_floor_ratchet.py. Measured 2026-10-13 before it landed: this floor
#   1749 vs `pytest tests/ -q --collect-only` -> 2283, i.e. 534 tests of headroom (the
#   2026-10-12/13 sessions' tests/ additions, not broken down per file). Do not hand-
#   raise it any more; LOWERING stays a deliberate hand edit, followed by --generate.
# LOWERED 2026-12-29 (TK-372 step S10, the row form deleted): 8797 -> 8509, `--collect-only` on both trees. The 288
#   are the "rows" arms of the parametrized modules, tests/test_tk345_closure_blobs.py (44, its tool deleted),
#   tests/test_tk349_statement_lint.py (2, its statement deleted) and tests of rows-only behaviour.
# RAISED 2026-12-29 (TK-372 step S10) by one: tests/test_tk372_old_index_refused.py runs the delete statements for
#   the 0.1.x tables with foreign keys enforced. `pytest tests/ -q --collect-only` -> 8510.
# RAISED 2026-12-30 (TK-404 step 2) by tests/test_tk404_change_seq.py: 8563 -> 8597.
# LOWERED 2026-12-30 (TK-404 step 3, the change log removed; DEC-50): 8597 -> 8557, `--collect-only` on both trees.
#   126 ids went and 86 came; the ones that went for good tested retention, build markers, the log's rows,
#   cursors, `prune_outbox` and the guide page that followed the log.
# RAISED 2026-12-31 (TK-404 step 3 fix round): 8557 -> 8559, `--collect-only`; two savepoint ``close`` cases in
#   tests/test_tk404_changes_reported.py.
# LOWERED 2026-12-31 (TK-404, the tests that only served the change log): 8559 -> 8547, `--collect-only` on both trees.
#   13 ids went: 8 of tests/test_tk79_changes_replica.py (5 x test_drained_replica_matches_primary_closure,
#   test_late_gc_rows_are_load_bearing, both strip_arm ones), 4 of tests/test_graphindex.py::TestReportedChanges
#   (add_edge/remove_edge emits, transitive, delta_store_id) and
#   tests/test_tk370_pair_writes.py::test_the_same_history_gives_the_same_order_of_changes. 1 came:
#   tests/test_tk79_subject_gc_strip_arm.py, the rewrite of one of the 8.
MIN_TESTS_ALL=8547

# XFAIL BUDGET for `tests/` (and ONLY for `tests/`).
#
# `formal/conformance/` carries a hard zero: a divergence there is a bug to fix,
# not a marker to add. `tests/` is different, and the difference is DOCUMENTED --
# CLAUDE.md endorses a STRICT xfail as the legitimate way to PIN a genuine
# divergence while it is being fixed (that is how X1-X4 were tracked; see
# docs/spec-deviations.md and tests/test_lookup_oracle.py). A blanket zero here
# would silently override a project convention, and the first person to follow
# CLAUDE.md correctly would meet a red gate and be tempted to DELETE the pin
# instead of bumping a number -- a self-inflicted version of the exact erosion
# this script exists to stop.
#
# So: a DECLARED budget, asserted with -le. Raising it is a deliberate act and the
# commit should point at the filed divergence (docs/spec-deviations.md); it MUST
# come back down when the pin is flipped -- that is what closes the divergence out.
# `xpassed` / `skipped` / `deselected` stay at a hard zero for BOTH suites: an
# xpass means the pin is stale, which must be loud (the repo-root pytest.ini sets
# xfail_strict = true, so a stale pin also fails locally).
#
# BACK TO ZERO (2026-07-27, later the same day). It was briefly 1, for
# `tests/test_postgres_ha.py::test_open_instance_races_a_concurrent_commit` --
# `TupleSource.__init__` read the log watermark and THEN rebuilt the set engine,
# two statements that are atomic under a pinned SQLite-WAL snapshot and are not at
# PostgreSQL READ COMMITTED. `_consistent_rebuild` (optimistic wm1/rebuild/wm2 with
# a bounded retry, falling back to a SHARED lock on the SchemaRecord row) closed it, and
# the pin became a plain test. There are now ZERO live xfail markers in tests/.
#
# Keep it at 0 unless you are genuinely pinning a filed divergence. The budget
# exists so that pinning one is a VISIBLE, deliberate act -- not so that xfails are
# routine. Raise it with a commit that names the divergence; lower it the moment
# the pin flips.
MAX_TESTS_XFAILED=0

# Skip budget for `tests/`, and ONLY when ZANZIBAR_TEST_DSN is set (the default
# SQLite gate keeps a hard zero -- see the loop in run_conf). Measured 2026-07-27
# against PostgreSQL 17.10: exactly 3, all SQLite-only by nature --
#   test_connectedstore_multi_instance.py::test_stale_read_pinned_snapshot
#   test_connectedstore_multi_instance.py::test_token_not_visible_in_pinned_snapshot_raises
#   test_connectedstore_concurrency.py::test_reader_session_sees_consistent_snapshots
# The first two exercise the StaleRead pinned-snapshot path; the third asserts a
# replica never sees torn state. PostgreSQL at READ COMMITTED gives a reader no
# stable snapshot at all, so neither property EXISTS on the server -- they are
# SQLite-WAL inheritances, which is itself one of the 2026-07-27 findings. Tests
# that are meaningless on a dialect are skipped rather than made to lie; anything
# ABOVE the budget means a test that should have run did not.
# RAISED 3 -> 4 on 2026-12-23 (TK-343), measured on PostgreSQL 16.16 by the first `pg` run:
#   test_tk315_check_many.py::test_check_many_stale_read_on_a_pinned_snapshot_both_surfaces
# joined on 2026-12-10 and is the same pinned-snapshot StaleRead property as the first two
# (it borrows their `sqlite_only_pinned_snapshot` marker). The budget is per phase and the
# DSN tiles split the four between them, so no tile need ever have gone over it.
MAX_TESTS_SKIPPED_ON_RDBMS=4

# The `pg` phase (TK-343). Measured 2026-12-23 on PostgreSQL 16.16, now 82 modules (raised by TK-344, TK-347, TK-318, TK-332, TK-334, TK-349, TK-353, TK-357, TK-364, TK-365, TK-367, TK-360, TK-361, TK-366, TK-368, TK-369, TK-378, TK-370, TK-381, TK-371, TK-363, TK-386, TK-356, TK-372, TK-382, TK-391, TK-389, TK-390, TK-380, TK-387, TK-388, TK-392, TK-394, TK-383):
#   MIN_PG_ALL        tests the server-backed modules collect WITH a DSN (3097, with the lookup, builder and overlay tests). MIN_TESTS_ALL
#                     cannot guard them all: it is counted without a DSN, where
#                     tests/test_postgres_ha.py is not collected.
#   MIN_PG_ON_SERVER  tests that held a PostgreSQL connection (2478). The rest are SQLite-only skips, sqlite3-driver tests and
#                     tests that need no database.
# Raised by hand (doc_counts does not ratchet them); the phase prints the live numbers.
# RAISED 2026-12-25 (TK-28) by the new tests/test_tk28_streaming_build.py: 158 collected (1492 in
#   all, measured), of which 132 held a PostgreSQL connection (this file alone, PostgreSQL 16.16).
# RAISED again the same day by 26 more tests there, and to the measured count of one whole run of this
#   phase on PostgreSQL 16.16: 1514 passed, 4 skipped, 1254 held a connection (the old 1051 was a sum).
# 2026-12-26 (TK-343): both raised to the live counts, with NO headroom on purpose: any slack lets a
#   module fall back to SQLite inside one tile unseen. A test that stops using the server is red.
#   1725: collected with a DSN. 1430: 1394 (GitHub run 51869198492 and a local run, 45 modules) plus
#   35 of tests/test_tk349_cut_after_send.py and 1 of tests/test_tk349_statement_lint.py.
# RAISED 2026-12-26 (TK-357) by tests/test_tk357_cut_cascade.py: 46 collected, 45 of them held a
#   PostgreSQL connection (that file alone, PostgreSQL 16.16).
# RAISED 2026-12-26 (TK-364) by tests/test_tk364_pairsets.py: 48 collected, 38 of them held a
#   PostgreSQL connection (that file alone, PostgreSQL 16.16).
# RAISED 2026-12-26 (TK-365) by tests/test_tk365_pairstore.py: 27 collected, 4 of them held a
#   PostgreSQL connection (that file alone, PostgreSQL 16.16).
# RAISED 2026-12-26 (TK-349 joined with TK-357): 52 modules; 1904 collected, 1523 held a connection (a whole
#   run of the phase on PostgreSQL 16.16 had 1520; +3 are test_cascade_fixpoint_tier.py, run
#   alone) before TK-364 and TK-365 came in, which add 48 and 27 collected, 38 and 4 on the server.
# RAISED 2026-12-26 (TK-367) by tests/test_tk367_pair_builder.py: 106 collected, 105 of them held a
#   PostgreSQL connection, and by 3 more in tests/test_tk364_pairsets.py (those files alone, PostgreSQL 16.16).
# RAISED 2026-12-26 (TK-334) by 71 more tests in tests/test_tk334_full_scale.py, 10 of them on the server (20 in all;
#   that file alone, before and after, PostgreSQL 16.16).
# RAISED 2026-12-26 (TK-360) by tests/test_tk360_union_read.py: 15 collected, all 15 held a connection (alone).
# RAISED 2026-12-26 (TK-361) by tests/test_tk361_object_view.py: 29 collected, all 29 held a connection (alone), and by
#   1 more in tests/test_tk334_full_scale.py, which still holds 20 (that file alone, PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-366, TK-368) by tests/test_tk366_pair_path.py (5 collected, 3 held a connection) and
#   tests/test_tk368_pair_facts.py (48 collected, 47 held one), each file alone, PostgreSQL 16.16.
# RAISED 2026-12-27 (TK-369, TK-378) by tests/test_tk369_pair_reads.py (48) and tests/test_tk378_build_statistics.py (7):
#   every one collected held a connection (PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-370) by tests/test_tk370_pair_writes.py (85 collected, 84 held a connection) and by 2 more tests in
#   the pair modules; tests/test_tk366_pair_path.py now holds a connection in all 5, 3 before (PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-381) by tests/test_tk381_see_all.py: 36 collected, 32 held a connection (alone, PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-371) by tests/test_tk371_self_checks.py: 61 collected, 60 held a connection (alone, PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-363) by tests/test_tk363_full_scale_run.py: 63 collected, 10 held a connection (alone, PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-386) by tests/test_tk386_filtered_lookup.py: 23 collected, 21 held a connection (alone, PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-356) by tests/test_tk356_group_reads.py (41 collected, 37 held a connection) and 1 more, on the
#   server, in tests/test_tk349_lookup_once.py (nine modules before and after, PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-372) by tests/test_tk372_count_referee.py (16 collected, 14 held a connection) and 1 more, on the
#   server, in tests/test_tk368_pair_facts.py (each file alone, PostgreSQL 16.16).
# RAISED 2026-12-27 (TK-382) by tests/test_tk382_ref_sets.py (90, all of which held a connection; PostgreSQL 16.16).
# RAISED 2026-12-28 (TK-391) by tests/test_tk391_held_rows_read_current.py (6, all of which held a connection; PostgreSQL 16.16).
# RAISED 2026-12-28 (TK-389) by tests/test_tk389_scoped_residue_check.py (40) and seven more cases of tests/test_tk382_ref_sets.py, all of which held a connection (PostgreSQL 16.16).
# RAISED 2026-12-28 (TK-390) by tests/test_tk390_sync_read_behind_the_log.py: 71 collected, 65 of them held a connection (PostgreSQL 16.16).
# RAISED 2026-12-28 (TK-380, TK-387, TK-388, TK-392) by tests/test_tk380_rebuild_span.py (61, all of which held a connection), tests/test_tk387_writers_held_off.py (20 collected, 16 held a connection), tests/test_tk388_derived_edges_in_sets.py (53, all) and tests/test_tk392_stalled_cursor.py (20, all), and by 2 more tests in tests/test_tk28_streaming_build.py (0 more on the server) and 1 more in tests/test_tk349_edge_batch_guards.py (on the server) (four modules more; PostgreSQL 16).
# RAISED 2026-12-28 (TK-394) by tests/test_tk394_interrupted_post_commit_level.py: 3 collected, all 3 held a connection (alone, PostgreSQL 16).
# RAISED 2026-12-28 (TK-394) by seven more cases there, all of which held a connection (that file alone).
# CHANGED 2026-12-28 (TK-372, the new table names): two modules more, tests/test_tk372_old_tables_stay.py (3 collected, 1 held a
#   connection) and tests/test_tk372_old_index_refused.py (13, all); 4 upgrade tests of tests/test_postgres_ha.py and 1 of
#   tests/test_tk353_edge_foreign_keys.py are gone with the tables they altered (all 5 held one), and 1 SQLite-only test of
#   tests/test_tk157_store_adopt.py (held none). Measured on PostgreSQL 16 before and after: +10 collected, +9 on the server.
# RAISED 2026-12-28 (TK-383) by tests/test_tk383_levels.py, tests/test_tk383_lookups.py and tests/test_tk383_outbox_chunks.py
#   (three modules more). The whole leg measured on PostgreSQL 16 in three shards: 3091 collected, 3087 passed, 4 skipped,
#   2478 held a connection, 6 of them in those three files.
# RAISED 2026-12-28 (TK-383) by six more cases in tests/test_tk383_lookups.py, none of which holds a connection (that module
#   alone on PostgreSQL 16: 18 passed, 1 held one, as before); 3097 collected.
# RAISED 2026-12-28 (TK-400) by tests/test_tk400_no_orm_bulk_loads.py (10 collected, all held a connection).
# RAISED 2026-12-28 (TK-401) by tests/test_tk401_batched_dependents.py (14 collected with a DSN, 1 held a connection).
# RAISED 2026-12-29 (TK-400) by two chunk-border cases in tests/test_tk400_no_orm_bulk_loads.py (both held a connection).
# RAISED 2026-12-29 (TK-402) by tests/test_tk402_reopen.py (10 collected with a DSN, 2 held a connection, PostgreSQL 16).
# RAISED 2026-12-29 (TK-372) by tests/test_tk372_pair_reader.py (42 collected, 40 held a connection; PostgreSQL 16).
# RAISED 2026-12-29 (TK-372 step S9, sets by default) by tests/test_tk372_sets_default.py and by the cases that now run in
#   both forms. The whole leg measured on PostgreSQL 16, module by module: 3210 collected, 3206 passed, 4 skipped, 2567
#   held a connection.
# RAISED 2026-12-29 (TK-372 step S9) by one case in tests/test_tk388_derived_edges_in_sets.py, which holds a
#   connection (that module alone on PostgreSQL 16: 54 passed, 54 held one).
# LOWERED 2026-12-29 (TK-372 step S10, the row form deleted): 3211 -> 2996 collected, 2568 -> 2393 held a connection
#   (the rows arms and the tests of rows-only behaviour). Measured on PostgreSQL 16, module by module: 2996 collected,
#   2992 passed, 4 skipped, 2393 held a connection.
# RAISED 2026-12-29 (TK-372 step S10): 2996 -> 2997 collected, the delete statements for the 0.1.x tables. Held
#   stays 2393: that test holds a connection, and the residue-grant unit in tests/test_tk369_pair_reads.py now needs
#   none (PostgreSQL 16: 14 held of 14, and 37 of 38).
# RAISED 2026-12-30 (TK-403 step 1) by tests/test_tk403_bulk_steps.py: 5 collected, 1 holds a connection (that module
#   alone on PostgreSQL 16).
# RAISED 2026-12-30 (TK-403 step 2): 3002 -> 3007 collected, 2394 -> 2395 held a connection, five more tests in the
#   same module, one of them on the server.
# RAISED 2026-12-30 (TK-404 step 1) by tests/test_tk404_cascade_memory.py: 31 collected, all 31 held a connection
#   (PostgreSQL 16; the whole leg module by module: 3038 collected).
# RAISED 2026-12-30 (TK-404 step 1 fix round): nine tests, five in that module and four in tests/test_tk357_cut_cascade.py,
#   all holding a connection.
# RAISED 2026-12-30 (TK-404 step 1 last round): three tests in tests/test_tk404_cascade_memory.py, all holding a connection.
# RAISED 2026-12-30 (TK-404 step 2) by tests/test_tk404_change_seq.py: 34 collected, all 34 held a connection.
# LOWERED 2026-12-31 (TK-404 step 3, the change log removed): -12 collected, -11 on the server (PostgreSQL 16; 68 ids
#   went and 56 came), the same subjects as the MIN_TESTS_ALL entry above.
# RAISED 2026-12-31 (TK-404 step 3 fix round): +2 collected, +2 on the server (PostgreSQL 16), the same two cases.
# LOWERED 2026-12-31 (TK-404, log-only tests): -1 collected, -1 on the server (PostgreSQL 16),
#   tests/test_tk370_pair_writes.py::test_the_same_history_gives_the_same_order_of_changes (that module alone held 82,
#   holds 81). The other removed ids are in no server-backed module.
MIN_PG_ALL=3073
MIN_PG_ON_SERVER=2462

# Legacy file-carve split. Measured 2026-07-26 (per-file wall clock):
#   test_conformance_remove.py   80 tests, ~170 s   -> conf-heavy
#   test_conformance_enum.py      6 tests, ~380-475 s (the real hog inside conf-rest;
#     the 2026-07-19g note blamed test_conformance_remove_graph.py, which is ~27 s)
HEAVY_CONF="formal/conformance/test_conformance_remove.py"
# Re-measured 2026-08-11: test_conformance_remove.py collects 104; 494 - 104 = 390.
# 2026-08-31b: the two `P20` guard modules are both in the REST tile (HEAVY_CONF is
# exactly one file and did not change), so all +20 land here: 515 - 104 = 411.
# 2026-09-06b: HEAVY_CONF re-measured at 104 (unchanged); test_sorry_scan.py's +5 and
# test_conformance_bulk_state.py's +26 are both REST: 546 - 104 = 442. (The identity
# check below is what caught this -- the first MIN_CONF_ALL ratchet left it at 515.)
# 2026-09-22: BOTH re-measured, and HEAVY had drifted hardest -- `pytest
# formal/conformance/test_conformance_remove.py -q --collect-only` -> `135 tests
# collected`, against a floor of 104, so 31 of the gate's heaviest tests could have
# been deleted silently. 5 of the 31 are TK94's new corpus parametrizations; the
# other 26 accumulated unratcheted. REST measured the same way with
# `--ignore=formal/conformance/test_conformance_remove.py` -> `447 tests collected`,
# and 135 + 447 == 582 == MIN_CONF_ALL, which the identity check below re-asserts.
# 2026-09-24 (TK104): HEAVY re-measured at 135 (unchanged); REST measured with the same
#   --ignore construction -> `708 tests collected`, and 135 + 708 == 843 == MIN_CONF_ALL.
#   All +261 are REST (DW-1's +195 unratcheted, TK104's +66).
# 2026-09-25 (TK104 decider): HEAVY re-measured at 135 (unchanged), REST at 855 by the
#   same --ignore construction; 135 + 855 == 990 == MIN_CONF_ALL.
# 2026-09-26 (ASK-1): HEAVY re-measured at 135 (unchanged), REST at 903 by the same
#   --ignore construction; 135 + 903 == 1038 == MIN_CONF_ALL. All +48 are REST.
# 2026-09-26 (TK106): HEAVY re-measured at 135 (unchanged), REST at 946 by the same
#   --ignore construction; 135 + 946 == 1081 == MIN_CONF_ALL. All +43 are REST.
# 2026-10-05 (TK107): HEAVY re-measured at 135 (unchanged), REST at 952 by the same
#   --ignore construction; 135 + 952 == 1087 == MIN_CONF_ALL. Both new tests are REST.
# 2026-10-12c (TK102 + the TK127 drift): HEAVY re-measured at 135 (unchanged), REST at
#   958 by the same --ignore construction; 135 + 958 == 1093 == MIN_CONF_ALL. All REST.
# 2026-10-13 (TK99): from here on doc_counts --generate ratchets HEAVY and REST, each to
#   max(floor, live), and sets MIN_CONF_ALL to their sum, so the identity below holds by
#   construction. A test moving from REST into HEAVY_CONF leaves REST's floor where it
#   was, so the gate goes red: lower REST by hand if that move was intended.
MIN_CONF_HEAVY=150
MIN_CONF_REST=1147

# Machine-enforced tiling identity for the legacy split: the two floors must add up
# to the whole-directory floor, so nobody can bump one and quietly leave a hole in
# the other. This is the arithmetic shadow of the --ignore construction.
if [ "$(( MIN_CONF_HEAVY + MIN_CONF_REST ))" != "$MIN_CONF_ALL" ]; then
  echo "FAIL: verify.sh conformance floors are inconsistent --"
  echo "      need MIN_CONF_HEAVY + MIN_CONF_REST == MIN_CONF_ALL"
  echo "      ($MIN_CONF_HEAVY + $MIN_CONF_REST vs $MIN_CONF_ALL)"
  echo "      (conf-heavy and conf-rest tile the conformance dir; their floors must tile too)"
  exit 1
fi

# Number of audited theorems (`#print axioms` reports) that MUST be observed
# (ZT-P2-1). The old gate only compared OBSERVED to a count grepped out of the very
# file being audited, so deleting `#print axioms graph_correct` from Audit.lean --
# or reducing Audit.lean to one trivial line -- kept the gate green. Measured
# 2026-07-26: exactly 455 `#print axioms` commands in Audit.lean. Asserted with -ge
# so ANOTHER agent adding audited theorems does not fail the gate; LOWERING this
# number must be a deliberate, reviewed edit to this file (and should be justified
# in formal/history/, e.g. if a known-vacuous audit line is retired).
EXPECTED_MIN_AUDITS=460

# Minimum number of project .lean files the soundness scan must cover (ZT-P2-4).
# Measured 2026-07-26: 65 files under formal/lean excluding .lake/** (it was 64 when
# the scan pointed at formal/lean/ZanzibarProofs and so missed the library root
# ZanzibarProofs.lean). A little slack for renames/merges; a collapse to a handful of
# files means the scan lost the tree and its clean 0 is not evidence.
MIN_SCANNED_LEAN_FILES=64

# ---------------------------------------------------------------------------- #
# ZT-P2-5 (2026-07-27): the audit was a COUNT, not an identity or a statement pin.
# Two erosions kept the gate fully green:
#   (i)  delete `#print axioms graph_correct`, add `#print axioms Nat.add_comm`
#        -- OBSERVED == EXPECTED == 457 still, so nothing noticed;
#   (ii) restate `theorem graph_correct : True := trivial` -- it BUILDS, the
#        token-level sorry_scan finds nothing (it scans TOKENS, not STATEMENTS),
#        and the audit prints a perfectly clean report.
# ZT-P3-2 already proved that vacuous audited lemmas are not hypothetical: this
# very Audit.lean knowingly carries a superseded UNSATISFIABLE pair.
# ---------------------------------------------------------------------------- #
# (a) IDENTITY. The checked-in name list every audit run must still cover. The
# live `#print axioms` extraction must be a SUPERSET of it, so ADDING audits is
# free and swapping a headline theorem out for a filler one FAILS.
AUDIT_PIN="$REPO_ROOT/formal/audited_theorems.txt"
# ...and a floor on the PIN itself, or emptying the pin file would make the
# superset test vacuously true (the ZT-P2-1 shape, one level up). Measured
# 2026-07-27: 457 names.
MIN_PINNED_AUDITS=460

# (c) DEFINITION pin (ZT-P5-LEG0, 2026-07-27). The statement pin (4b) closed
# `theorem graph_correct : True := trivial`. It does NOT close the strictly-weaker
# restatement made from UNDERNEATH: `graph_correct`'s entire proved scope is
# carried by `(hA : GraphAdmission S T) (hF : W4Fragment S T)`, recorded in
# headline_statements.txt BY NAME. Both are `structure`s. Delete
# `W4Fragment.twoStrata` -- one line in FullScope.lean -- and the theorem claims
# something strictly weaker over a strictly larger class of schemas, while its
# pinned statement line stays BYTE-IDENTICAL and no declaration name changes, so
# 4a is blind too. The same hole existed for `sem` and `GraphModel.check`, i.e.
# for the `check := sem` model the project's own honesty norm forbids.
# formal/headline_definitions.txt pins the text of every project declaration the
# headline statements transitively depend on (closure measured to converge at
# depth 9 inside the project), plus the `variable`/`open` ambient context of the
# files hosting them (7). Floor measured 2026-07-27: 139 rows.
DEF_PIN="$REPO_ROOT/formal/headline_definitions.txt"
MIN_PINNED_DEFS=139

# The HEADLINE theorems -- the ones FINAL_REVIEW.md §2 states in English. Two
# extra rules apply to exactly these:
#   * each MUST appear in the audit output at all (also covered by the identity
#     pin, deliberately belt-and-suspenders), and
#   * "does not depend on any axioms" is SUSPICIOUS for them. A genuine theorem
#     over this development goes through Classical.choice / propext / Quot.sound;
#     a `: True := trivial` restatement depends on nothing, which is precisely
#     the tell the old gate ignored. (12 lemmas elsewhere in Audit.lean legitimately
#     report no axioms -- structural facts proved by `rfl`/`cases` -- which is why
#     this rule is scoped to the headline set rather than applied globally.)
# TK144 (2026-10-17): the second group is the same claims restated over `semR`, the
# spec with OpenFGA's implicit userset self-relation (FINAL_REVIEW.md §2); the driver
# prints `graphModeAnswersR`, so `graphModeAnswersR_eq_semR` is the live capstone.
# SABOTAGED 2026-10-17 (formal/probes/tk144_headline_loop_sabotage_2026_10_17.sh: the loop
# below, extracted verbatim, over a PASSED lean run's audit lines): unmodified -> passes;
# drop graphModeAnswersR_eq_semR's report -> "FAIL: headline theorem
# 'graphModeAnswersR_eq_semR' produced NO audit report."; report semR_fuel_stable
# axiom-free -> "FAIL: headline theorem 'semR_fuel_stable' depends on NO axioms:".
HEADLINE_AUDITS="setEngine_correct sem_fuel_stable stratify_none_iff_cycle
stratify_topological pathCount_addEdge pathCount_removeEdge runCascade2_no_abort
cascade2_drains graph_correct graph_correct_public graph_reached_inv
backend_equivalence exclusion_effective no_ghost_grant graphRun_reached
graphRun_check_eq_sem graphModeAnswers_eq_sem
semR_fuel_stable setEngine_correctR graph_correctR graph_correct_publicR
backend_equivalenceR exclusion_effectiveR no_ghost_grantR graphRun_check_eq_semR
graphModeAnswersR_eq_semR"

BUILD_LOG="$(mktemp)"   # removed by gate_on_exit, which was installed far above:
                        # the trap has to precede the floor-consistency checks,
                        # or a failure there leaves a log file and no row.

# Fail EARLY (before any long build) if the resolved interpreter cannot run, or if
# the environment would silently under-test.
preflight_py() {
  "$PY" -c "import sys" >/dev/null 2>&1 \
    || { echo "FAIL: Python interpreter not runnable: $PY"; \
         echo "      override with ZANZIBAR_PY=/path/to/env/python.exe (conda env '$ENV_NAME')"; \
         exit 1; }
  # TK-319: the read-scope guard (scripts/read_scope_guard.py) is what keeps the tiles' key
  # (t2c) honest about the files it leaves out. Disarming it is its sabotage switch, never a
  # gate setting, so a gate run refuses every way of turning it off:
  #  * PYTEST_ADDOPTS, any non-empty value: `--noconftest`, `--confcutdir=tests` or
  #    `-p no:...` would each unload it, and nothing in this repo sets PYTEST_ADDOPTS (the
  #    gate passes its pytest flags itself);
  #  * the guard's own env switch, judged by the guard's OWN `_armed()`, so this check cannot
  #    drift from the words the guard accepts.
  if [ -n "$(printf '%s' "${PYTEST_ADDOPTS:-}" | tr -d '[:space:]')" ]; then
    echo "FAIL: PYTEST_ADDOPTS is set ('${PYTEST_ADDOPTS}'). A gate run passes its own pytest"
    echo "      flags, and --noconftest / --confcutdir / -p no:... would disarm the read-scope"
    echo "      guard. Unset PYTEST_ADDOPTS and re-run."
    exit 1
  fi
  local _guard_rc=0
  ( cd "$REPO_ROOT" && "$PY" -c "import sys; from scripts.read_scope_guard import _armed; sys.exit(0 if _armed() else 3)" ) \
    || _guard_rc=$?
  if [ "$_guard_rc" = 3 ]; then
    echo "FAIL: the read-scope guard is disarmed (ZANZIBAR_SCOPE_GUARD='${ZANZIBAR_SCOPE_GUARD:-}',"
    echo "      judged by scripts/read_scope_guard.py::_armed). A gate run must run with it"
    echo "      armed. Unset ZANZIBAR_SCOPE_GUARD and re-run."
    exit 1
  elif [ "$_guard_rc" != 0 ]; then
    echo "FAIL: could not ask scripts/read_scope_guard.py whether the guard is armed (rc=$_guard_rc)"
    exit 1
  fi
  gate_fact "guard=on"
  echo "  read-scope guard: armed"
  "$PY" -c "import pytest, sqlmodel, hypothesis" >/dev/null 2>&1 \
    || { echo "FAIL: resolved interpreter is missing declared deps: $PY"; \
         "$PY" -c "import pytest, sqlmodel, hypothesis" 2>&1 | tail -2; \
         echo "      pip install pytest sqlmodel hypothesis pyroaring   (conda env '$ENV_NAME')"; \
         echo "      or point ZANZIBAR_PY at the right interpreter"; \
         exit 1; }
  echo "  interpreter: $PY"
  # ZT-P2-6: a missing pyroaring makes src/zanzibar/setengine/setops.py fall back to PySets
  # SILENTLY (RoaringSets = None), so every "both SetOps" leg of the matrix and of
  # the conformance suite quietly halves. Nothing detected that. Now it FAILS.
  ( cd "$REPO_ROOT" && "$PY" -c "
import sys
from zanzibar.setengine.setops import RoaringSets, ALL_SETOPS, DEFAULT_SETOPS
if RoaringSets is None or len(ALL_SETOPS) < 2 or DEFAULT_SETOPS.name != 'roaring':
    sys.stderr.write('  set-engine SetOps available: %r (default %r)\n'
                     % ([o.name for o in ALL_SETOPS], DEFAULT_SETOPS.name))
    sys.exit(1)
" ) \
    || { echo "FAIL: pyroaring is missing -- the set engine silently fell back to PySets"; \
         echo "      (src/zanzibar/setengine/setops.py: RoaringSets is None => DEFAULT_SETOPS = PySets)."; \
         echo "      Every 'both SetOps' leg would then run ONE backend and the gate"; \
         echo "      would pass having tested half of what it claims."; \
         echo "      Fix: pip install pyroaring   (into conda env '$ENV_NAME')"; \
         exit 1; }
  echo "  set engine: RoaringSets present (both SetOps legs will really run)"
}

# ---------------------------------------------------------------------------- #
# Lean gate: steps 1-4 (build, soundness-hole scan, zcli, axiom audit)
# ---------------------------------------------------------------------------- #
run_lean() {
  echo "=== [1/5] lake build (library) ==="
  ( cd "$LEAN_DIR" && lake build 2>&1 | tee "$BUILD_LOG" ) || { echo "FAIL: lake build"; exit 1; }

  echo "=== [2/5] soundness-hole inventory (HARD gate: must be 0) ==="
  # Token-level scan (formal/conformance/sorry_scan.py, unit-tested by
  # test_sorry_scan.py): count every `sorry` / `admit` / `sorryAx` / `native_decide`
  # TOKEN and every custom `axiom` DECLARATION in the .lean sources OUTSIDE comments
  # (`--` line, nested `/- -/` block, `/-- -/` docstring) and string literals -- an
  # inline `:= sorry` counts, a prose mention does not. An unterminated string literal
  # (tokenizer desync -> the rest of that file invisible) is itself a violation.
  # The scanner prints the count on stdout, findings + a coverage summary on stderr,
  # and exits nonzero on any violation OR a coverage shortfall.
  #
  # ZT-P2-4: the root is $LEAN_DIR, NOT $LEAN_DIR/ZanzibarProofs -- the latter missed
  # the sibling library root ZanzibarProofs.lean entirely. The scanner skips every
  # dot-directory, which is what keeps the ~9.3k vendored .lean files under
  # formal/lean/.lake/** (mathlib/aesop/batteries) out of the scan.
  SORRY_SCAN="$REPO_ROOT/formal/conformance/sorry_scan.py"
  SORRIES=$("$PY" "$SORRY_SCAN" --min-files "$MIN_SCANNED_LEAN_FILES" "$LEAN_DIR")
  SCAN_RC=$?
  # A non-numeric result means the scanner itself errored (e.g. a traceback), which is
  # distinct from "found holes" (a numeric, possibly-nonzero count) -- the scanner
  # exits nonzero in BOTH cases, so distinguish them by the shape of stdout here.
  case "$SORRIES" in
    ''|*[!0-9]*) echo "FAIL: soundness-hole scanner errored"; exit 1;;
  esac
  # Belt and suspenders: the compiler's own verdict (Lake replays cached logs).
  # 2026-09-05: Lean 4.31 prints the warning with BACKTICKS -- "declaration uses `sorry`" --
  # so the straight-quote pattern this line carried since ZT-P2-4 matched NOTHING: the belt
  # was dead and only the token scan above stood. Controlled before the edit on a real
  # staged-sorry build log (/tmp/b10.log, 4 warnings): old pattern 0, dot-wildcard 4.
  # The pattern is dot-wildcarded rather than backticked so a future quote-style change
  # cannot kill it the same way again (scope doc §11.13 trap (u)).
  WARNED=$(grep -c "declaration uses .sorry." "$BUILD_LOG" || true)
  echo "  tracked holes: $SORRIES (token scan), $WARNED (build-log warnings)"
  gate_fact "holes=$SORRIES"
  [ "$SORRIES" = "0" ] || { echo "FAIL: soundness-hole count is $SORRIES (gate requires 0)"; exit 1; }
  [ "$WARNED" = "0" ] || { echo "FAIL: lake build reported $WARNED 'declaration uses sorry' warning(s)"; exit 1; }
  # The scanner's own exit status also covers the file-coverage floor (a clean 0 from a
  # scan that stopped finding files is not evidence) and any internal error.
  [ "$SCAN_RC" = "0" ] \
    || { echo "FAIL: soundness-hole scanner exited $SCAN_RC with count=$SORRIES"; \
         echo "      -- see its stderr above (coverage floor short, or scanner error)"; \
         exit 1; }

  echo "=== [3/5] lake build zcli (conformance CLI) ==="
  # ZT-P2-4: Cli.lean is NOT reachable from the default lake target, so step 1 never
  # builds it and its warnings never reached $BUILD_LOG -- and this build's output was
  # not captured at all. A `declaration uses 'sorry'` in the binary that IS the
  # conformance ground truth therefore reached no check. Tee it into the same log and
  # re-run the grep over the combined log.
  ( cd "$LEAN_DIR" && lake build zcli 2>&1 | tee -a "$BUILD_LOG" ) || { echo "FAIL: lake build zcli"; exit 1; }
  WARNED_ZCLI=$(grep -c "declaration uses .sorry." "$BUILD_LOG" || true)
  echo "  build-log 'declaration uses sorry' warnings (library + zcli): $WARNED_ZCLI"
  [ "$WARNED_ZCLI" = "0" ] \
    || { echo "FAIL: the library+zcli build log reports $WARNED_ZCLI 'declaration uses sorry' warning(s)"; \
         grep -n "declaration uses .sorry." "$BUILD_LOG" | head -20; \
         exit 1; }

  echo "=== [4/5] axiom audit (ZanzibarProofs.Audit; HARD gate: standard axioms only) ==="
  AUDIT_LEAN="$LEAN_DIR/ZanzibarProofs/Audit.lean"
  AUDIT_OLEAN="$LEAN_DIR/.lake/build/lib/lean/ZanzibarProofs/Audit.olean"
  # Self-heal a prior interrupted run: step 4 does `rm -f Audit.olean` then rebuilds,
  # so a kill in between leaves the olean missing (and a plain `lake build` does NOT
  # rebuild the Audit target). Rebuild it here if absent, THEN assert it is at the
  # expected path. This preserves the layout-drift guard: if the build path has
  # drifted, `lake build ZanzibarProofs.Audit` writes to the NEW path and this
  # expected-path check still fails (and the OBSERVED_AUDITS floor / ==EXPECTED guards
  # below independently catch a vacuous cache-hit audit).
  [ -f "$AUDIT_OLEAN" ] || ( cd "$LEAN_DIR" && lake build ZanzibarProofs.Audit >/dev/null 2>&1 )
  [ -f "$AUDIT_OLEAN" ] \
    || { echo "FAIL: audit olean not at expected path: $AUDIT_OLEAN"; \
         echo "      (layout drift, or the Audit target does not build -- the rm would be a"; \
         echo "       no-op and the rebuild a cache hit auditing nothing)"; \
         exit 1; }
  # Expected number of audit reports = number of real `#print axioms` COMMANDS in
  # Audit.lean: lines that START with `#print axioms ` at column 0. This deliberately
  # excludes the single prose backtick-mention inside the file docstring (indented,
  # not column 0) and would exclude any `-- #print axioms` comment (there are none today).
  EXPECTED_AUDITS=$(grep -cE '^#print axioms ' "$AUDIT_LEAN")
  AUDIT_OUT=$( cd "$LEAN_DIR" && rm -f "$AUDIT_OLEAN" \
    && lake build ZanzibarProofs.Audit 2>&1 ) || { echo "FAIL: audit build"; exit 1; }
  echo "$AUDIT_OUT" | grep -iE "depends on axioms|does not depend on any axioms"
  # Positive-audit assertion: each `#print axioms` emits exactly one report line
  # (`... depends on axioms: [...]` OR `... does not depend on any axioms`). Count the
  # reports actually observed and require it (a) EQUAL to the command count -- a vacuous
  # rebuild (cache hit / olean drift) shows zero reports and fails -- and (b) at least
  # the hard-coded EXPECTED_MIN_AUDITS floor, so DELETING audited theorems from
  # Audit.lean now fails instead of silently lowering "expected" along with it (ZT-P2-1).
  OBSERVED_AUDITS=$(echo "$AUDIT_OUT" | grep -icE "depends on axioms|does not depend on any axioms")
  echo "  audit reports: $OBSERVED_AUDITS observed, $EXPECTED_AUDITS expected (#print axioms commands), floor $EXPECTED_MIN_AUDITS"
  gate_fact "audits=$OBSERVED_AUDITS"
  [ "$OBSERVED_AUDITS" -gt 0 ] \
    || { echo "FAIL: axiom audit produced ZERO report lines (vacuous -- rebuild was likely a cache hit)"; exit 1; }
  [ "$OBSERVED_AUDITS" = "$EXPECTED_AUDITS" ] \
    || { echo "FAIL: audit reported $OBSERVED_AUDITS lines but Audit.lean has $EXPECTED_AUDITS '#print axioms' commands"; exit 1; }
  [ "$OBSERVED_AUDITS" -ge "$EXPECTED_MIN_AUDITS" ] \
    || { echo "FAIL: axiom audit covered only $OBSERVED_AUDITS theorem(s); the gate floor is $EXPECTED_MIN_AUDITS."; \
         echo "      Audited coverage SHRANK -- a '#print axioms' line was removed from Audit.lean."; \
         echo "      If that is intended (e.g. retiring a known-vacuous audit line), lower"; \
         echo "      EXPECTED_MIN_AUDITS in formal/verify.sh deliberately and say why in formal/history/."; \
         exit 1; }
  # The allowlist lives in formal/audit_axiom_filter.sh so that
  # tests/test_gate_axiom_filter.py can exercise the REAL filter rather than a
  # reimplementation. It rejoins Lean's ~100-column line wrapping before matching:
  # a long declaration name used to end the head line at `[propext,` with no closing
  # bracket, which the anchored allowlist read as a non-standard axiom (2026-09-13e,
  # `TK68`). See that script's header for the verbatim observed output and for why
  # loosening the anchor instead would have made the guard blind to a wrapped `sorryAx`.
  BAD=$(echo "$AUDIT_OUT" | sh "$REPO_ROOT/formal/audit_axiom_filter.sh")
  if [ -n "$BAD" ]; then
    echo "FAIL: non-standard axioms in the audit:"
    echo "$BAD"
    exit 1
  fi

  # -------------------------------------------------------------------------- #
  # 4a. IDENTITY pin (ZT-P2-5). WHICH theorems are audited, not just how many.
  # -------------------------------------------------------------------------- #
  echo "--- [4a/7] audit IDENTITY pin (formal/audited_theorems.txt) ---"
  [ -f "$AUDIT_PIN" ] \
    || { echo "FAIL: audit identity pin missing: $AUDIT_PIN"; \
         echo "      regenerate with: bash formal/regen_audit_pin.sh"; exit 1; }
  PINNED_AUDITS=$(grep -cvE '^#|^[[:space:]]*$' "$AUDIT_PIN")
  [ "$PINNED_AUDITS" -ge "$MIN_PINNED_AUDITS" ] \
    || { echo "FAIL: $AUDIT_PIN lists only $PINNED_AUDITS name(s); floor is $MIN_PINNED_AUDITS."; \
         echo "      The pin itself was gutted -- a SUPERSET test against an empty pin"; \
         echo "      passes vacuously, which is the very failure mode this closes."; \
         exit 1; }
  LIVE_AUDIT_NAMES=$(grep -oE '^#print axioms [^[:space:]]+' "$AUDIT_LEAN" \
                     | awk '{print $3}' | LC_ALL=C sort -u)
  MISSING_AUDITS=$(LC_ALL=C comm -23 \
    <(grep -vE '^#|^[[:space:]]*$' "$AUDIT_PIN" | LC_ALL=C sort -u) \
    <(printf '%s\n' "$LIVE_AUDIT_NAMES"))
  gate_fact "pinned=$PINNED_AUDITS"
  echo "  audited-name identity: $PINNED_AUDITS pinned, $(printf '%s\n' "$LIVE_AUDIT_NAMES" | grep -c . ) live (live must be a SUPERSET)"
  if [ -n "$MISSING_AUDITS" ]; then
    echo "FAIL: pinned audited theorem(s) are NO LONGER audited by Audit.lean:"
    printf '%s\n' "$MISSING_AUDITS" | sed 's/^/        /' | head -30
    echo "      The audit COUNT can be held constant by adding filler lines"
    echo "      (\`#print axioms Nat.add_comm\`), which is why the count alone was"
    echo "      never evidence. If a removal is intended, regenerate the pin"
    echo "      deliberately (bash formal/regen_audit_pin.sh) and say why in"
    echo "      formal/history/."
    exit 1
  fi

  # Headline theorems: present, and NOT axiom-free (a `: True := trivial`
  # restatement depends on nothing at all).
  for _t in $HEADLINE_AUDITS; do
    _line=$(printf '%s\n' "$AUDIT_OUT" | grep -E "'(Zanzibar\.)?${_t}' (depends on axioms|does not depend)" || true)
    [ -n "$_line" ] \
      || { echo "FAIL: headline theorem '$_t' produced NO audit report."; \
           echo "      Either its '#print axioms' line is gone or the theorem is."; exit 1; }
    case "$_line" in
      *"does not depend on any axioms"*)
        echo "FAIL: headline theorem '$_t' depends on NO axioms:"
        echo "        $_line"
        echo "      Every real theorem over this development is routed through"
        echo "      propext / Classical.choice / Quot.sound. An axiom-free headline"
        echo "      theorem is the signature of a VACUOUS restatement (e.g."
        echo "      ': True := trivial'), which builds and audits clean."
        exit 1;;
    esac
  done
  echo "  headline theorems: $(printf '%s\n' $HEADLINE_AUDITS | grep -c .) audited, all axiom-dependent"

  # -------------------------------------------------------------------------- #
  # 4b. STATEMENT pin (ZT-P2-5 (ii)). WHAT the headline theorems say.
  # 4c. DEFINITION pin (ZT-P5-LEG0). What those words MEAN. Same script, two
  #     goldens -- the second closes the hole the first one's docstring used to
  #     concede: `graph_correct`'s scope is carried by `(hF : W4Fragment S T)`,
  #     recorded BY NAME, so deleting the `twoStrata` FIELD of that structure
  #     weakens the theorem while leaving the pinned statement byte-identical and
  #     changing no declaration name (so 4a is blind too). See
  #     formal/conformance/statement_pin.py's docstring for the recursion depth,
  #     the churn measurement behind it, and -- read this part -- what it still
  #     cannot see.
  # -------------------------------------------------------------------------- #
  echo "--- [4b/7] headline STATEMENT pin (formal/headline_statements.txt) ---"
  echo "--- [4c/7] headline DEFINITION pin (formal/headline_definitions.txt) ---"
  # The golden's own floor, asserted here as well as inside the script, exactly as
  # MIN_PINNED_AUDITS is for the identity pin: a truncated or emptied golden makes
  # the comparison pass over nothing, which is the ZT-P2-1 shape one level down.
  [ -f "$DEF_PIN" ] \
    || { echo "FAIL: definition pin missing: $DEF_PIN"; \
         echo "      regenerate with: \"\$PY\" formal/conformance/statement_pin.py --generate"; \
         exit 1; }
  PINNED_DEFS=$(grep -cvE '^#|^[[:space:]]*$' "$DEF_PIN")
  [ "$PINNED_DEFS" -ge "$MIN_PINNED_DEFS" ] \
    || { echo "FAIL: $DEF_PIN lists only $PINNED_DEFS row(s); floor is $MIN_PINNED_DEFS."; \
         echo "      The definition pin was gutted -- a comparison over a truncated"; \
         echo "      golden passes vacuously. If definitions genuinely left the"; \
         echo "      headline statements' dependency closure, lower MIN_PINNED_DEFS"; \
         echo "      here (and in statement_pin.py) deliberately and say why in"; \
         echo "      formal/history/."; \
         exit 1; }
  "$PY" "$REPO_ROOT/formal/conformance/statement_pin.py" \
    || { echo "FAIL: headline statement/definition pin (see above)"; exit 1; }
  echo "  definition pin rows: $PINNED_DEFS (floor $MIN_PINNED_DEFS)"
  gate_fact "defs=$PINNED_DEFS"

  # 4a2. CLOSURE-SPLIT pin (TK-103, 2026-12-10). WHICH audited names the HEADLINE theorems
  # rest on (union dependency closure, formal/probes/tk103_audited_vs_headline_2026-12-10.lean)
  # versus audited-but-not-load-bearing. A pinned name leaving the closure, or a new audited
  # name entering it, FAILS until formal/audited_closure.txt is regenerated deliberately.
  # SABOTAGED 2026-12-10: pin line deleted -> "entered the headline closure"; a root dropped
  # from the probe -> "left the headline closure"; negative control made a root -> CONTROL FAIL.
  # The probe roots are also pinned EQUAL to HEADLINE_AUDITS (added name in one list only -> FAIL).
  # Map: docs/tk103-audited-vs-headline-closure-2026-12-10.md.
  echo "--- [4a2/7] audited-vs-headline CLOSURE split pin (formal/audited_closure.txt) ---"
  "$PY" "$REPO_ROOT/formal/conformance/closure_split_pin.py"     || { echo "FAIL: audited-vs-headline closure split pin (see above)"; exit 1; }

  # -------------------------------------------------------------------------- #
  # 4d. CORRESPONDENCE.md anchor pin. The model<->code map had NO drift detector:
  # it was rebuilt onto ~349 file::symbol anchors on 2026-07-26, hand-verified
  # once, and nothing checked it afterwards -- against an unchanged ~3,000
  # lines/2-weeks drift rate that had already destroyed its predecessor's line
  # numbers. Cheap (~1 s, no Lean toolchain), so it rides the `lean` phase.
  # -------------------------------------------------------------------------- #
  echo "--- [4d/7] CORRESPONDENCE.md anchor pin ---"
  "$PY" "$REPO_ROOT/formal/conformance/anchor_check.py" \
    || { echo "FAIL: CORRESPONDENCE.md anchors (see above)"; exit 1; }

  # -------------------------------------------------------------------------- #
  # 4d2 / 4d3. CORRESPONDENCE.md CLAIM-ROT gate (P13, 2026-09-27). Step 4d keeps
  # the map NAVIGABLE and nothing else: a 2026-08-16 audit found a retracted
  # "82/82 derived keys agree" still live in a row and two rows describing a model
  # that had since changed, all green. formal/conformance/claim_rot.py adds:
  #   4d2  CONTENT pin -- a hash of every anchored symbol's BODY (Lean def text /
  #        theorem statement; Python code minus docstrings; a class's shell) in
  #        formal/correspondence_anchor_pin.txt. A body edit under an unchanged
  #        name is RED and names the rows citing it; --generate is the deliberate
  #        re-read step.
  #   4d3  PROSE-NUMBER lint -- every N/M or "N of M" in the map cites a test or
  #        the generated counts block, or carries a date AND a pastness word, in
  #        its own sentence (4e's contract, sentence-scoped).
  # Neither verifies a row is TRUE; they turn silently-stale into loudly-must-look
  # (the module docstring says what each still cannot see). Pure Python, no Lean
  # toolchain, ~6 s -- it rides `lean` for the reason 4d/4e do.
  # SABOTAGE (docs/p13-claim-rot-gate-2026-09-27.md, and permanent in
  # tests/test_claim_rot_gate.py): a one-token edit to the BODY of
  # GraphIndex/Leaf.lean::persistedLeaves turned 4d2 red while 4d stayed green;
  # re-inserting "82/82 derived keys agree" into the PLeaf row turned 4d3 red.
  # -------------------------------------------------------------------------- #
  echo "--- [4d2/7] CORRESPONDENCE.md anchor CONTENT pin + [4d3/7] prose-number lint ---"
  "$PY" "$REPO_ROOT/formal/conformance/claim_rot.py" --check \
    || { echo "FAIL: CORRESPONDENCE.md claim-rot gate (see above)"; exit 1; }

  # 4e (FINAL_REVIEW.md counts pin) and 4f (handoff board lint) MOVED to the `records` phase
  # on 2026-12-11 (TK-319): they are the only lean steps that read records, so keeping them
  # here keyed lean on every file and made each close, task write or doc freeze cost a Lean
  # rebuild. Their history comments travel with them, in run_records below.
  echo "--- [4e/7] + [4f/7] MOVED to the records phase (TK-319): bash formal/verify.sh records ---"

  # -------------------------------------------------------------------------- #
  # 4g. THE TASK TREE LINT. Since the 2026-09-06 cutover the tree under tasks/ is
  # the SOLE authority on open work -- and until this step landed (2026-09-07b,
  # TK57) exactly ONE of its lint checks reached the gate, indirectly, through
  # check_priority_capacities' tree fallback riding 4f. Everything else the tool
  # polices -- deps resolve, parents exist and are open, filenames match ids, the
  # closed field agrees with the directory, labels are in vocabulary, min_parsed,
  # the BANNER.md tombstone, parent depth -- reached the gate only via the pytest
  # tiles, which run the tool's UNIT TESTS against synthetic corpora and never
  # lint the live tree. A tool whose tests are gated and whose corpus is not is
  # a tool that is correct about nothing in particular.
  #
  # This was promised repeatedly and never landed: the deleted .scratch/tasktool/
  # carried it as graduation condition 21, as a same-commit requirement, and as
  # THE open dependency in two proof documents. Filed as TK57 when that directory
  # went; landing it here closes it.
  #
  # It rides `lean` for the reason 4d/4e/4f do -- pure Python, no Lean toolchain,
  # sub-second -- and NOT as an eleventh phase, which would mean propagating a new
  # phase count through CLAUDE.md and the gate runbook for a check with no
  # toolchain of its own. Same consequence as 4e/4f, now extended: a tasks/-only
  # edit needs `lean` green before push. (History: the step is retired, below, and since
  # TK-319 the record checks run in the `records` phase, the eleventh after all.)
  #
  # Deliberately NOT restated here: how many checks the tool runs. task.py's
  # LINT_CHECKS is the home for that number (check 13 was retired at the cutover
  # and its number is never reused), and a count in this comment would be wrong
  # at the next renumbering -- which is the very defect class TK58 exists to stop.
  #
  # SABOTAGE (docs/sabotage-procedure.md), run 2026-09-07b. The FIRST sabotage
  # attempted was a second NOW row, and it was DISCARDED as non-attributable: 4f
  # catches that too (check_priority_capacities' tree fallback), so the phase would
  # have gone red one step earlier and proved nothing about 4g. The sabotage has to
  # break something ONLY this step sees. Used instead: a dangling dep, `deps: []` ->
  # `deps: [NOSUCH1]` on one task file. Observed, both steps run on that same tree::
  #
  #     4f  handoff_lint: clean (11 checks)                              rc=0
  #     4g  --- [4g/7] task tree lint (scripts/task.py lint) ---
  #         task lint: 1 violation(s)
  #           FAIL: .../tasks/TK66-....md: dep 'NOSUCH1' resolves to no task (open or
  #           closed). ... a dep that resolves to nothing blocks forever.
  #
  # Use a NON-MINTED-SHAPE id for this. The first run used `TK999`, and writing that
  # into the session ledger turned
  # tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example red: it
  # pins, with zero headroom, that exactly ONE `TK`-shaped token repo-wide resolves
  # to no task. That pin is correct and caught this; do not add an exemption to it.
  #         FAIL: task tree lint (see above)                             rc=1
  #
  # 4f green and 4g red on ONE tree is the whole point of the step: it is coverage
  # 4f does not have. The `=== lean phase ... PASSED ===` line did NOT print, which
  # is the wiring being tested here -- the `||` aborts before the phase can declare
  # success.
  #
  # INSTRUMENT CONTROL: on the restored tree this step prints `task lint: clean` at
  # rc=0, so the red is attributable to the sabotage and not to a tree that was
  # already dirty.
  # -------------------------------------------------------------------------- #
  # RETIRED 2026-11-03 (context-engine CE-167). The record engine owns tasks/ since its adoption:
  # its records are not task.py's format, and task.py refuses a tree with the engine's config
  # beside it (scripts/task.py::refuse_engine_tree). The tree's lint is now `context-engine lint`
  # (schema, ids, aliases, the NOW/NEXT caps, deps), the gate's last step (CLAUDE.md § Gate). Since
  # TK-319 the `records` phase runs it (R4) where the engine env exists; CI runs it as gate.yml's
  # `engine-lint` job, since CI does not install the engine. The step keeps its number so the
  # records above still read; task.py's own tests still run in the tiles.
  echo "--- [4g/7] task tree lint: RETIRED 2026-11-03 (the record engine's lint, CLAUDE.md § Gate) ---"

  # -------------------------------------------------------------------------- #
  # 4h  lint + type check (TK182, docs/tk182-lint-typecheck-plan-2026-10-30.md):
  #     ruff (correctness rules, pyproject [tool.ruff.lint]) over the repo and mypy over
  #     src/zanzibar, at the versions pinned EXACTLY in pyproject's `lint` extra.
  #     scripts/lint_gate.py refuses a missing tool or another version -- never a skip.
  # -------------------------------------------------------------------------- #
  echo "--- [4h/7] lint + type check (scripts/lint_gate.py: ruff, mypy) ---"
  ( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/lint_gate.py" )        || { echo "FAIL: lint + type check (see above)"; exit 1; }

  echo "=== lean phase (steps 1-4) PASSED (holes=$SORRIES, audits=$OBSERVED_AUDITS, pinned=$PINNED_AUDITS) ==="
}

# ---------------------------------------------------------------------------- #
# The records phase (TK-319, 2026-12-11; plan docs/tk328-records-vs-gate-2026-12-11.md,
# option C; build record docs/tk319-records-phase-2026-12-11.md). Every gate check that
# READS a record -- a board file, the session ledgers, a doc -- lives here and nowhere else
# in the proof chain, and the phase is keyed on EVERY file (scripts/gate_status.py, `records`
# -> the all scope). So a close, a task write or a doc freeze after a green gate costs this
# ~1-2 min phase instead of lean's Lean rebuild, and no record edit can reach a COVERED
# verdict without every reader having run on it. Pinned by tests/test_gate_status.py
# (::test_records_phase_runs_every_record_reader).
# ---------------------------------------------------------------------------- #
run_records() {
  # -------------------------------------------------------------------------- #
  # 4e. FINAL_REVIEW.md COUNTS pin. `ZT-P3-5` found every number in every claim
  # doc stale with NOTHING enforcing any of them. It was hand-fixed 2026-07-26,
  # hand-fixed again 2026-07-28 (`7fce0f1`), and was stale AGAIN on 2026-07-29 --
  # including FINAL_REVIEW's own header stating two different values for the same
  # quantity, the exact defect its text diagnoses. Three hand-fixes of one defect
  # is this repo's signal to build a refusal instead. The governing doc's counts
  # are now GENERATED and checked here. ~30 s, so it rode the `lean` phase until TK-319 with
  # the other pins. COST BREAKDOWN (measured 2026-08-05, warm, this machine):
  # ~24-28 s of that is 17 pytest --collect-only SUBPROCESSES (Windows spawn
  # overhead, not collection work), plus ~5 s for the state-gate projection ledger
  # (23 corpora driven through the real graph index). This comment said "~4 s"
  # until 2026-08-05; it was never re-measured after the per-file table landed,
  # which is the same hand-maintained-number defect the step itself exists to fix
  # -- noted here rather than quietly corrected.
  # Scope, stated honestly: this pins ONE block in ONE file. Prose counts
  # elsewhere are still hand-maintained -- but there is now an authoritative
  # machine-checked place to check them against, and extending the block is one
  # row in doc_counts.py::measure.
  # -------------------------------------------------------------------------- #
  echo "--- [4e/7] FINAL_REVIEW.md counts pin ---"
  ( cd "$REPO_ROOT" && "$PY" -m formal.conformance.doc_counts --check ) \
    || { echo "FAIL: FINAL_REVIEW.md counts pin (see above)"; exit 1; }

  # -------------------------------------------------------------------------- #
  # 4f. THE HANDOFF LINT. The board files carry capacities that are prose until
  # something checks them: exactly one NOW row, the NEXT cap (tasks/config.json), a trap
  # budget, line ceilings, a liveness declaration on every history file, and the
  # bold-caps ratchets. It rode the `lean` phase until TK-319 (2026-12-11), keyed on every
  # file, so a HANDOFF-only edit needed a Lean rebuild. Now it runs here, in `records`, the
  # gate's eleventh phase, keyed on the all scope: a HANDOFF-only (or tasks/-only, or any
  # record) edit needs `records` green before push, and nothing else. See
  # docs/gate-runbook.md § Push gate.
  # -------------------------------------------------------------------------- #
  echo "--- [4f/7] handoff board lint (scripts/handoff_lint.py) ---"
  ( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/handoff_lint.py" )     || { echo "FAIL: handoff board lint (see above)"; exit 1; }

  # R3. The reader tests: every test that reads a path the tiles' key (t2c) leaves out. They
  # also run in the tiles, but a tile verdict is keyed on t2c, so it cannot see such an edit;
  # here they run on the all-scope key. The list's one home is RECORDS_READERS; a stale entry
  # makes pytest exit nonzero ("not found"). Every selected node must pass (floor = count).
  local READERS=() READER_N
  mapfile -t READERS < <( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/gate_status.py" --records-readers | tr -d '\r' )
  READER_N=$( cd "$REPO_ROOT" && "$PY" -m pytest -p no:cacheprovider "${PYTEST_CFG[@]}" "${READERS[@]}" -q --collect-only 2>&1 | grep -cE '^[^[:space:]]+\.py::' || true )
  echo "--- [R3] record-reader tests: ${#READERS[@]} entr(y/ies), $READER_N node id(s) ---"
  [ "${#READERS[@]}" -gt 0 ] && [ "$READER_N" -ge "${#READERS[@]}" ] \
    || { echo "FAIL: RECORDS_READERS gave ${#READERS[@]} entr(y/ies) collecting $READER_N test(s)"; exit 1; }
  gate_fact "readers=$READER_N"
  SUITE_KIND=records run_conf "$READER_N" "RECORDS_READERS ($READER_N node ids)" "${READERS[@]}"

  # R4. context-engine lint, where the engine's own env exists (it is never installed into
  # this repo's env, and CI has none: CI runs it as gate.yml's `engine-lint` job instead).
  # Said out loud either way, so a records PASSED is never read as "engine lint ran".
  local CE_PY=""
  for cand in "$REPO_ROOT/.context-engine/env/python.exe" "$REPO_ROOT/.context-engine/env/bin/python"; do
    [ -x "$cand" ] && CE_PY="$cand" && break
  done
  if [ -n "$CE_PY" ]; then
    echo "--- [R4] context-engine lint ($CE_PY) ---"
    ( cd "$REPO_ROOT" && CE_ACTOR="${CE_ACTOR:-gate/verify.sh}" CE_SESSION="${CE_SESSION:-gate}" \
        "$CE_PY" -m context_engine lint ) \
      || { echo "FAIL: context-engine lint (see above)"; exit 1; }
    gate_fact "engine_lint=ran"
  else
    echo "--- [R4] context-engine lint: NOT RUN HERE -- no engine env at .context-engine/env"
    echo "         (CI runs it in .github/workflows/gate.yml's engine-lint job; locally, build"
    echo "          the env per CLAUDE.md § The record engine and re-run this phase) ---"
    gate_fact "engine_lint=absent"
  fi
  echo "=== records phase PASSED (readers=$READER_N) ==="
}

# ---------------------------------------------------------------------------- #
# The PostgreSQL phase (TK-343, 2026-12-23): the tests/ modules whose mechanisms (FOR UPDATE,
# READ COMMITTED, out-of-order log ids) SQLite cannot exercise, on a real server. The module
# list is DERIVED by scripts/pg_leg.py. One pytest process runs its tests one after another,
# because each test wipes the one database. CI runs it in tiles, one server each, and
# gate.yml's `postgres` job merges them.
# ---------------------------------------------------------------------------- #
# The server, the module list and the floor on what they collect. Sets MODS, PG_NODES, PG_N.
pg_prepare() {
  local MODS_OUT PG_VERSION COL_OUT
  [ -n "${ZANZIBAR_TEST_DSN:-}" ] \
    || { echo "FAIL: the pg phase needs ZANZIBAR_TEST_DSN: a PostgreSQL database it may WIPE."; \
         echo "      bash scripts/pg_local.sh start   prints one, or read the 'postgres-tile' jobs of"; \
         echo "      the branch's GitHub gate, which run these tests on every push."; \
         gate_fact "pg=no-dsn"; exit 1; }
  export ZANZIBAR_PG_REQUIRED=1     # tests/dbengine.py: a lost DSN is an error, not SQLite
  PG_VERSION=$( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/pg_leg.py" --probe 2>&1 ) \
    || { echo "$PG_VERSION"; echo "FAIL: ZANZIBAR_TEST_DSN does not reach a PostgreSQL server"; exit 1; }
  echo "  server: PostgreSQL $PG_VERSION"
  gate_fact "pg=${PG_VERSION%% *}"
  MODS_OUT=$( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/pg_leg.py" --modules 2>&1 ) \
    || { echo "$MODS_OUT"; echo "FAIL: cannot derive the server-backed modules"; exit 1; }
  mapfile -t MODS < <(printf '%s\n' "$MODS_OUT" | tr -d '\r')
  COL_OUT=$( cd "$REPO_ROOT" && "$PY" -m pytest -p no:cacheprovider "${PYTEST_CFG[@]}" "${MODS[@]}" -q --collect-only 2>&1 ) \
    || { printf '%s\n' "$COL_OUT" | tail -20; echo "FAIL: pytest --collect-only failed on the server-backed modules"; exit 1; }
  PG_NODES=$(printf '%s\n' "$COL_OUT" | tr -d '\r' | grep -E '^[^[:space:]]+\.py::')
  PG_N=$(printf '%s\n' "$PG_NODES" | grep -c '::' || true)
  echo "--- [pg] ${#MODS[@]} server-backed module(s), $PG_N node id(s) (floor $MIN_PG_ALL) ---"
  printf '  %s\n' "${MODS[@]}"
  gate_fact "pg_modules=${#MODS[@]}"; gate_fact "collected=$PG_N"
  [ "$PG_N" -ge "$MIN_PG_ALL" ] \
    || { echo "FAIL: the server-backed modules collect only $PG_N test(s); the floor is $MIN_PG_ALL."; \
         echo "      If the drop is intended, lower MIN_PG_ALL in formal/verify.sh and say why."; \
         exit 1; }
  mkdir -p "$GATE_RUNS_DIR"
}

run_pg() {
  local MODS=() PG_NODES PG_N PG_PROOF
  local EVIDENCE="$GATE_RUNS_DIR/pg-evidence.json"
  pg_prepare
  rm -f "$EVIDENCE"                 # an earlier run's proof must never stand in for this one's
  export ZANZIBAR_PG_EVIDENCE="$EVIDENCE"
  SUITE_KIND=pg run_conf "$PG_N" "server-backed modules ($PG_N node ids)" -p scripts.pg_leg "${MODS[@]}"
  PG_PROOF=$( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/pg_leg.py" --check-evidence "$EVIDENCE" \
                --min-tests "$MIN_PG_ON_SERVER" 2>&1 ) \
    || { echo "$PG_PROOF"; echo "FAIL: the pg tests passed, but not on the server"; exit 1; }
  gate_fact "pg_on_server=${PG_PROOF%% *}"
  echo "=== pg phase PASSED ($PG_PROOF; floor $MIN_PG_ON_SERVER) ==="
}

# Tile I of K of the pg tests (TK-343). A tile sees only part of a module, so it cannot make the
# whole-leg check: it writes what it saw to pg-tile-IofK.json for `pg-merge:K`, only when green.
run_pg_tile() {
  local i="$1" k="$2" MODS=() PG_NODES PG_N PG_PROOF COMMIT NEED
  local NODES=() tilen ARGREL
  local STEM="$GATE_RUNS_DIR/pg-tile-${i}of${k}"
  rm -f "$STEM.json" "$STEM.evidence" "$STEM.collected"
  pg_prepare
  COMMIT=$(git -C "$REPO_ROOT" rev-parse HEAD) || { echo "FAIL: cannot read HEAD"; exit 1; }
  select_tile "$i" "$k" "$PG_NODES" "$PG_N" "the server-backed modules"
  printf '%s\n' "$PG_NODES" > "$STEM.collected"
  export ZANZIBAR_PG_EVIDENCE="$STEM.evidence"
  SUITE_KIND=pg run_conf "$tilen" "pg-tile:$i/$k ($tilen of $PG_N node ids)" -p scripts.pg_leg "@$ARGREL"
  # An early red for a tile that fell back to SQLite wholesale: half the floor's share of the
  # tile. The floor itself, and the per-module rule, are pg-merge's.
  NEED=$(( tilen * MIN_PG_ON_SERVER / MIN_PG_ALL / 2 ))
  [ "$NEED" -ge 1 ] || NEED=1
  PG_PROOF=$( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/pg_leg.py" --write-tile "$STEM.json" \
                --tile "$i" --tiles "$k" --commit "$COMMIT" --tree "$GATE_TREE" \
                --collected "$STEM.collected" --selected "$REPO_ROOT/$ARGREL" \
                --evidence "$STEM.evidence" --min-tests "$NEED" \
                --skipped "$RUN_SKIPPED" --xfailed "$RUN_XFAILED" 2>&1 ) \
    || { echo "$PG_PROOF"; echo "FAIL: the pg tests passed, but not on the server"; exit 1; }
  gate_fact "pg_on_server=${PG_PROOF%% *}"
  echo "=== pg-tile $i/$k PASSED ($PG_PROOF; early floor $NEED; the leg is judged by pg-merge:$k) ==="
}

# The whole-leg check over the K tiles' files: the same floors and budgets as `pg`, and no tile
# missing, doubled, or from another commit or tree (TK-343).
run_pg_merge() {
  local k="$1" COMMIT PG_PROOF
  COMMIT=$(git -C "$REPO_ROOT" rev-parse HEAD) || { echo "FAIL: cannot read HEAD"; exit 1; }
  PG_PROOF=$( cd "$REPO_ROOT" && "$PY" "$REPO_ROOT/scripts/pg_leg.py" --merge "$GATE_RUNS_DIR" \
                --tiles "$k" --commit "$COMMIT" --tree "$GATE_TREE" \
                --min-all "$MIN_PG_ALL" --min-tests "$MIN_PG_ON_SERVER" \
                --max-skipped "$MAX_TESTS_SKIPPED_ON_RDBMS" --max-xfailed "$MAX_TESTS_XFAILED" 2>&1 ) \
    || { echo "$PG_PROOF"; echo "FAIL: the $k pg tiles do not add up to a green pg leg"; exit 1; }
  gate_fact "pg_on_server=${PG_PROOF%% *}"
  echo "=== pg-merge:$k PASSED ($PG_PROOF; floor $MIN_PG_ON_SERVER) ==="
}

# ---------------------------------------------------------------------------- #
# Conformance gate: step 5.
#   run_conf <min_passed> <label> <pytest target...>
# ---------------------------------------------------------------------------- #
run_conf() {
  local min_passed="$1" label="$2"; shift 2
  case "${SUITE_KIND:-conf}" in
    tests) echo "=== [5/5] Python backend suite (matrix / parity / lookup oracle / hypothesis) ===" ;;
    pg) echo "=== [pg] the server-backed tests (on ZANZIBAR_TEST_DSN) ===" ;;
    records) echo "=== [R3] the record-reader tests (scripts/gate_status.py::RECORDS_READERS) ===" ;;
    *)     echo "=== [5/5] Python conformance (sem vs oracle vs set engine vs graph model) ===" ;;
  esac
  echo "  target: $label   (minimum passed: $min_passed)"
  # Preflight: the zcli binary MUST exist. Without it every Lean-comparison test calls
  # pytest.skip (runner.ZcliUnavailable), so the "hard gate" can pass having compared
  # NOTHING. Assert the binary is present before running pytest. (Built by the `lean`
  # phase / step 3 -- run that first.) `tests/` never shells out to zcli, so the
  # preflight is conformance-only.
  local cand ZCLI_BIN=""
  if [ "${SUITE_KIND:-conf}" = "conf" ]; then
    for cand in "$LEAN_DIR/.lake/build/bin/zcli" "$LEAN_DIR/.lake/build/bin/zcli.exe"; do
      [ -f "$cand" ] && ZCLI_BIN="$cand"
    done
    [ -n "$ZCLI_BIN" ] \
      || { echo "FAIL: zcli binary not found under $LEAN_DIR/.lake/build/bin (expected zcli or zcli.exe)"; \
           echo "      -- conformance would skip every Lean comparison and pass vacuously"; \
           echo "      -- run 'bash formal/verify.sh lean' first (it builds zcli)"; \
           exit 1; }
    echo "  zcli binary: $ZCLI_BIN"
  fi
  # Capture pytest output, echo it through, then gate on the summary line.
  # The slowest tests are printed before it: a tile that took 48 minutes in place of 12 said nothing about why.
  local CONF_OUT CONF_RC CONF_SUMMARY CONF_PASSED CONF_ACCOUNTED word n
  CONF_OUT=$( cd "$REPO_ROOT" && "$PY" -m pytest -p no:cacheprovider "${PYTEST_CFG[@]}" "$@" -q --durations=12 --durations-min=5 2>&1 )
  CONF_RC=$?
  echo "$CONF_OUT"
  [ "$CONF_RC" = "0" ] || { echo "FAIL: ${SUITE_KIND:-conf} (pytest rc=$CONF_RC)"; exit 1; }
  # Parse the final pytest summary line (last non-blank line, e.g.
  # "98 passed in 111.00s" or "2 passed, 3 skipped in 1.2s").
  CONF_SUMMARY=$(printf '%s\n' "$CONF_OUT" | grep -vE '^[[:space:]]*$' | tail -1)
  echo "  ${SUITE_KIND:-conf} summary: $CONF_SUMMARY"
  # ZERO TOLERANCE for any outcome that means "this comparison did not happen".
  # ZT-P2-2: the old parse looked only for `N skipped`, and pytest reports xfail as a
  # DISTINCT word -- so slapping @pytest.mark.xfail on a newly-failing comparison
  # yielded "329 passed, 1 xfailed" and the gate printed PASSED. `xpassed` means an
  # xfail marker is stale (the comparison passes but is marked expected-to-fail), and
  # `deselected` means a -k/-m filter silently dropped tests.
  # `xfailed` is the ONE outcome with a declared budget, and only for `tests/`
  # (MAX_TESTS_XFAILED, 0 today) -- see the comment on that variable. Everything
  # else, and everything in formal/conformance/, is a hard zero.
  local budget budget_knob XFAILED_N=0 SKIPPED_N=0
  for word in skipped xfailed xpassed deselected; do
    budget=0; budget_knob="(none -- $word is never acceptable)"
    # `pg` runs modules of tests/, so it carries the same two budgets.
    if [ "$word" = "xfailed" ] && [[ "${SUITE_KIND:-conf}" = @(tests|pg) ]]; then
      budget="$MAX_TESTS_XFAILED"; budget_knob=MAX_TESTS_XFAILED
    fi
    # The ONE legitimate skip budget, and it exists only in the PostgreSQL
    # configuration. A few tests in the shared HA modules are SQLite-only BY
    # NATURE, not by omission: most pin the `StaleRead` pinned-snapshot path and one
    # pins the "a replica never sees torn state" property -- and PostgreSQL at READ
    # COMMITTED (the only level admitted) gives a reader NO stable snapshot, so
    # those properties do not exist there to be tested. They are `skipif`-ed on
    # `ZANZIBAR_TEST_DSN`, so the DEFAULT SQLite gate still sees a hard zero.
    # Declared here rather than tolerated silently: without it, running the gate
    # against a real server -- the thing we most want people to do -- goes red for
    # a non-reason, and the obvious "fix" is to delete the skipped/xfailed check.
    if [ "$word" = "skipped" ] && [[ "${SUITE_KIND:-conf}" = @(tests|pg) ]] \
       && [ -n "${ZANZIBAR_TEST_DSN:-}" ]; then
      budget="$MAX_TESTS_SKIPPED_ON_RDBMS"; budget_knob=MAX_TESTS_SKIPPED_ON_RDBMS
    fi
    n=$(printf '%s\n' "$CONF_SUMMARY" | grep -oE "[0-9]+ $word" | grep -oE '^[0-9]+' || true)
    n=${n:-0}
    [ "$n" -le "$budget" ] \
      || { echo "FAIL: ${SUITE_KIND:-conf} reported $n $word test(s) (budget $budget) -- the gate must"; \
           echo "      COMPARE, not skip / expect-to-fail / filter out. formal/conformance/"; \
           echo "      carries zero xfails by design: a divergence there is a bug to fix,"; \
           echo "      not a marker to add. In tests/, CLAUDE.md DOES endorse a strict xfail"; \
           echo "      as a PIN on a genuine divergence, and a dialect-only skip is"; \
           echo "      legitimate on the PostgreSQL leg -- but each needs a DECLARED"; \
           echo "      budget, not silence. The knob for '$word' is $budget_knob."; \
           echo "      Raise it in formal/verify.sh deliberately, point the commit at the"; \
           echo "      filed divergence (docs/spec-deviations.md), and lower it again when"; \
           echo "      the pin is flipped. Do NOT delete the pin to get green."; \
           exit 1; }
    if [ "$word" = "xfailed" ]; then XFAILED_N="$n"; fi
    if [ "$word" = "skipped" ]; then SKIPPED_N="$n"; fi
  done
  RUN_XFAILED="$XFAILED_N"; RUN_SKIPPED="$SKIPPED_N"     # for run_pg_tile
  CONF_PASSED=$(printf '%s\n' "$CONF_SUMMARY" | grep -oE '[0-9]+ passed' | grep -oE '^[0-9]+' || true)
  CONF_PASSED=${CONF_PASSED:-0}
  # Suite-prefixed, because `verify.sh all` runs run_conf twice (tests/ then
  # conformance) into ONE row -- bare `passed=` twice would read as a typo or,
  # worse, as one number.
  local _k="${SUITE_KIND:-conf}"
  gate_fact "${_k}_passed=$CONF_PASSED"; gate_fact "${_k}_xfailed=$XFAILED_N"
  gate_fact "${_k}_skipped=$SKIPPED_N"; gate_fact "${_k}_floor=$min_passed"
  [ "$CONF_PASSED" -gt 0 ] \
    || { echo "FAIL: ${SUITE_KIND:-conf} passed ZERO tests (nothing was actually run)"; exit 1; }
  # ZT-P2-2: the count FLOOR. Without it, shrinking GRAPH_FRAGMENT to a single corpus
  # -- or deleting test_conformance_graph.py outright -- kept the gate green.
  # A budgeted xfail (tests/ only, see MAX_TESTS_XFAILED) is COUNTED here: the test
  # still ran and still asserted, it just asserted a pinned divergence. Without this
  # the budget would be dead letter -- the tile floor (= the tile's exact size) would
  # fail on the very xfail the budget just allowed.
  # The floor is the tile's exact size, so every outcome that was BUDGETED above has
  # to count toward it -- otherwise the budget is a dead letter: allowing an xfail or
  # a dialect-only skip past the zero-tolerance loop and then failing the floor for
  # that same test would just move the red one line down.
  CONF_ACCOUNTED=$(( CONF_PASSED + XFAILED_N + SKIPPED_N ))
  [ "$CONF_ACCOUNTED" -ge "$min_passed" ] \
    || { echo "FAIL: ${SUITE_KIND:-conf} passed $CONF_PASSED test(s) (+$XFAILED_N budgeted xfail, +$SKIPPED_N budgeted skip), below this phase's floor of $min_passed."; \
         echo "      Comparison coverage SHRANK: a corpus, a parametrization or a whole file"; \
         echo "      went away."; \
         echo "      * If the count GREW you would never see this -- the floors are -ge, so"; \
         echo "        ADDING tests is always safe. Bump MIN_CONF_ALL when convenient."; \
         echo "      * If the drop is INTENDED, lower MIN_CONF_ALL (and the legacy"; \
         echo "        MIN_CONF_HEAVY/MIN_CONF_REST, which are cross-checked to sum to it)"; \
         echo "        in formal/verify.sh deliberately, and record why."; \
         exit 1; }
  # Not yet a verdict for `pg`: run_pg still has to prove the tests used the server.
  [ "${SUITE_KIND:-conf}" != "pg" ] || { echo "  pg tests passed; checking that they used the server"; return 0; }
  echo "=== ${SUITE_KIND:-conf} phase PASSED ($CONF_SUMMARY; floor $min_passed) ==="
}

# Picks tile I of K (collection index mod K) out of `nodes`, `total` ids from `what`; sets the
# caller's NODES, tilen and ARGREL (the pytest argument file).
select_tile() {
  local i="$1" k="$2" nodes="$3" total="$4" dir="$5" expected
  # Partition arithmetic: tile i (1-based) takes collection indices i-1, i-1+k, ...
  # so its size is floor((total - i) / k) + 1. Assert the awk selection agrees --
  # a mismatch would mean the tiling is not a partition and coverage has a hole.
  expected=$(( (total - i) / k + 1 ))
  mapfile -t NODES < <(printf '%s\n' "$nodes" | awk -v i="$((i - 1))" -v k="$k" '(NR - 1) % k == i')
  tilen=${#NODES[@]}
  echo "  tile $i/$k: $tilen node id(s) (partition arithmetic expects $expected)"
  gate_fact "selected=$tilen"
  [ "$tilen" = "$expected" ] \
    || { echo "FAIL: tile $i/$k selected $tilen node(s) but the partition arithmetic says"; \
         echo "      $expected -- the K tiles would NOT partition $dir (coverage hole)."; \
         exit 1; }
  [ "$tilen" -gt 0 ] || { echo "FAIL: tile $i/$k is empty (K larger than the test count?)"; exit 1; }
  # Every selected node must PASS: the tile's own floor is its exact size.
  # The tile's node ids go to pytest through an ARGUMENT FILE (`@path`, argparse
  # fromfile_prefix_chars, honoured by pytest >= 8.2), not argv. 2026-10-03b: with
  # 1575 tests/ ids each K=4 tile's argv reached ~34k chars and Windows refused to
  # launch the interpreter ("Argument list too long", the 32767-char CreateProcess
  # limit) -- the suite had been within ~1k chars of that for a while. The file lives
  # under the gitignored .gate-runs/ (NOT /tmp: Git Bash's /tmp is not the Windows
  # interpreter's), one fixed name per phase; concurrent runs are refused by the lock.
  ARGREL=".gate-runs/tile-args-${SUITE_KIND:-conf}-${i}of${k}.txt"
  mkdir -p "$REPO_ROOT/.gate-runs"
  printf '%s\n' "${NODES[@]}" > "$REPO_ROOT/$ARGREL"
  [ "$(grep -c '::' "$REPO_ROOT/$ARGREL")" = "$tilen" ] \
    || { echo "FAIL: tile argument file $ARGREL does not hold the $tilen selected ids"; exit 1; }
}

# Tile I of K over the WHOLE conformance directory (1-based I).
#
# Union coverage is structural: the node ids are collected from $CONF_DIR at run time
# and assigned to tile ((index) mod K), so every collected test -- including any file,
# corpus or parametrization added later -- is in exactly one tile. Nothing is named by
# hand, so nothing can be dropped by forgetting to update a list.
run_conf_tile() {
  local i="$1" k="$2"
  local dir="${3:-$CONF_DIR}" floor="${4:-$MIN_CONF_ALL}"
  local COL_OUT COL_RC nodes total
  echo "=== [5/5] ${SUITE_KIND:-conf} tile $i/$k of $dir ==="
  COL_OUT=$( cd "$REPO_ROOT" && "$PY" -m pytest -p no:cacheprovider "${PYTEST_CFG[@]}" "$dir" -q --collect-only 2>&1 )
  COL_RC=$?
  [ "$COL_RC" = "0" ] \
    || { echo "FAIL: pytest --collect-only failed (rc=$COL_RC) on $dir"; \
         printf '%s\n' "$COL_OUT" | tail -20; exit 1; }
  nodes=$(printf '%s\n' "$COL_OUT" | grep -E '^[^[:space:]]+\.py::')
  total=$(printf '%s\n' "$nodes" | grep -c '::' || true)
  echo "  collected: $total node id(s) (global floor $floor)"
  gate_fact "collected=$total"
  # The GLOBAL coverage floor, asserted by EVERY tile phase -- so you cannot lose
  # coverage by only ever running one tile.
  [ "$total" -ge "$floor" ] \
    || { echo "FAIL: $dir collects only $total test(s); the gate floor is $floor."; \
         echo "      Coverage SHRANK (a corpus, a parametrization or a whole file went"; \
         echo "      away). If intended, lower the floor in formal/verify.sh deliberately"; \
         echo "      (for conformance, keep MIN_CONF_HEAVY + MIN_CONF_REST == MIN_CONF_ALL)"; \
         echo "      and record why. Adding tests never trips this (the check is -ge)."; \
         exit 1; }
  local NODES=() tilen ARGREL
  select_tile "$i" "$k" "$nodes" "$total" "$dir"
  run_conf "$tilen" "${SUITE_KIND:-conf}-tile:$i/$k ($tilen of $total node ids)" "@$ARGREL"
}

preflight_py
case "$PHASE" in
  lean)       run_lean ;;
  records)    run_records ;;
  pg)         run_pg ;;
  pg-tile:*)  run_pg_tile "$TILE_I" "$TILE_K" ;;
  pg-merge:*) run_pg_merge "$PG_K" ;;
  conf-heavy) run_conf "$MIN_CONF_HEAVY" "$HEAVY_CONF" "$HEAVY_CONF" ;;
  conf-rest)  run_conf "$MIN_CONF_REST" "$CONF_DIR minus $HEAVY_CONF" \
                "$CONF_DIR" --ignore="$HEAVY_CONF" ;;
  conf-tile:*)  run_conf_tile "$TILE_I" "$TILE_K" "$CONF_DIR" "$MIN_CONF_ALL" ;;
  tests-tile:*) run_conf_tile "$TILE_I" "$TILE_K" "$TESTS_DIR" "$MIN_TESTS_ALL" ;;
  all)        run_lean
              run_records
              SUITE_KIND=tests run_conf "$MIN_TESTS_ALL" "$TESTS_DIR" "$TESTS_DIR"
              run_conf "$MIN_CONF_ALL" "$CONF_DIR" "$CONF_DIR" ;;
esac

echo ""
GATE_REACHED_END=1            # the ONLY assignment; gate_on_exit turns a missing
                              # one into INCONSISTENT rather than PASSED.
echo "=== verify.sh: phase '$PHASE' PASSED ==="
[ -z "${ZANZIBAR_GATE_RUN_LOG:-}" ] \
  || echo "    run log: ${ZANZIBAR_GATE_RUN_LOG#$REPO_ROOT/}   (ledger: .gate-runs/ledger.tsv)"
