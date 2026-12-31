---
type: Task
id: TK-233
aliases: [R6-7]
title: I10 outbox-sanity rescans the WHOLE outbox every commit despite a watermark (20.7%)
brief: 'CO-DESIGN TRIPLE with R6-16 + R6-8: take all three in one session or none -- see R6-16'
pri: LATER
state: closed
size: S
deps: []
related: [R6-8, R6-16]
parent: R6
labels: [perf]
source: docs/perf-round6-audit-2026-08.md
source_hash:
created: 2026-08-15
taskpy_moved: 2026-09-22b
taskpy_updated: 2026-09-22b
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

`src/zanzibar/graphindex/invariants.py::_check_outbox_sanity`

**Measured (2026-08-17 motivating-measurement pass):** **20.7%** of a paranoid build, and the decisive figure: per-commit cost grows **14.14×** from first to last quartile over 336 commits — the only per-commit term that grows without bound. `check_invariants` overall is **64.1%**. `PARANOIA_FULL` never runs in production, but it IS the `tests/` default, so this is gate wall-clock.

**Verdict: MOTIVATED — still to land.** Position **8 of 10** in the audit’s recommended order (`R6-6 → R6-11 → R6-5 → R6-4 → R6-9 → R6-18 → R6-16 → R6-7 → R6-8 → R6-1`). That order is a RECOMMENDATION and is deliberately NOT encoded as `deps`; neither is `R6-16`’s co-design requirement, which is simultaneity rather than precedence and lives in the traps of `R6-16`/`R6-7`/`R6-8`. **No row in this round has `deps`.**

## Traps

⚠ **Read your id’s entry in [`perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) — INCLUDING its verifier corrections — and that file’s §"Traps the numbers do not carry", before taking this id.** The audit’s own rule: *do not implement from titles alone*. Eighteen findings survived adversarial verification with **0 refuted**, but several impacts were downgraded, several fix sketches were corrected, and one fix was refuted outright while its finding stood.

⚠ **This item rewrites an ASSURANCE CHECKER**, so [`docs/sabotage-procedure.md`](docs/sabotage-procedure.md) binds it: the rewritten check must be sabotaged red before it is trusted. A faster checker that no longer checks is this repo’s house failure mode.

⚠ **Co-design with `R6-16` — do not take this one alone** (see its entry): they touch the same outbox emit/consume pair, and the audit states the co-design as a requirement, not a preferred order. No `deps` edge encodes it, deliberately: `deps` means precedence and this is simultaneity (see `R6-16`’s second trap for why the edge was removed on 2026-08-21).

⚠ **Decompose every cumulative share before quoting it as a target.** `R6-10`’s headline 59.8% was CUMULATIVE; decomposed it was `_direct_incoming` 28.4% + `_nodes_by_ids` 30.7%, and the realised win came from the two SELECTs, not the headline. `R6-19` is the same trap caught earlier.

## Read first

- [`docs/perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) §`### R6-7` — the entry, **including its verifier corrections**
- the same file, §"Traps the numbers do not carry" — the round-wide traps. Read the section; it is short, and it is the only home for how many there are. (This line used to say "the five", attributed to the tree generator recounting them at generation time. That generator was deleted with `.scratch/tasktool/` on 2026-09-07, so the attribution named a mechanism that could not run — `TK61`, reworded 2026-09-07b. A bare "five" with no attribution would have been worse: that is an unsourced restated count.)
- [`R6_PROFILE_2026-08-17.md`](benchmarks/results/R6_PROFILE_2026-08-17.md) — verdicts, method, and the two honest limits (in-memory SQLite understates statement-count wins; cProfile depresses throughput)
- `src/zanzibar/graphindex/invariants.py::_check_outbox_sanity` — the code
- [`docs/perf-next-round.md`](docs/perf-next-round.md) — the fence and the reopening rule
- `python scripts/task.py show R6` — the parent: round-wide order, traps and the re-run recipe (`python -m benchmarks.profile_r6[_write] --target <t>`, never beside another bench or a pytest run)

## Log

### 2026-08-21

**Migrated by `migrate.py`, and this row is a CORRECTION.** The first migration pass classified every id whose disposition string was not literally `closed` as retired, which wrote this live item into `retired-ids.txt` — an irreversible sink, since `task.py` refuses to re-mint a retired id. Its true disposition (`MOTIVATED, unlanded`) is taken from `docs/perf-round6-audit-2026-08.md`, the audit that owns these ids, not from the `R6` board row’s summary prose (which undercounts the land list by one and overcounts the declines by one). `parent: R6` makes the round a rollup: closing the last child is what reports that `R6` itself can close. **`created` (`2026-08-15`) is RECORDED, not approximated** — it is the date the audit doc that minted these ids states for itself; `moved` is the `R6` board row’s value.

### 2026-09-22b

2026-09-22b LEAN VERDICT (mechanical anchor census): no def edit, but a sec 7 divergence log IS
owed. `_check_outbox_sanity` and `check_invariants` each have 1 `CORRESPONDENCE.md` anchor --
to `GraphIndex/State.lean::Quiescent` and `::Inv` respectively. Scoping the checker to `id > wm`
narrows a MODELLED WHOLE-STATE PREDICATE, which is why the log entry is owed even though
evaluation semantics are untouched and the names survive, so `verify.sh lean` stays green.

As isolated code this is the cheapest change in the round -- 4 touch points, one file
(`src/zanzibar/graphindex/invariants.py`), no migration. BUT R6-16's co-design trap forbids taking it alone
("Take all three in one session, or take none of them"), because `ParanoiaGuard.before_commit`
passes the watermark only to `verify_outbox_deltas`; gating emission without gating this
consumer makes the checker silently vacuous. A solo win here needs an explicit recorded decision
to break the triple.

Two things to carry into a sitting: the 20.7% is GATE WALL-CLOCK, not production (PARANOIA FULL
never runs in production but IS the `tests/` default), and the fix removes the unbounded-growth
term while the checker stays O(live store) per commit. Direct callers (tests, the `bulk_build`
one-shot verification) must keep `after_id=0` -- a small but real caller sweep. Sabotage is
mandatory: insert a malformed row ABOVE the watermark and watch the existing I10 pin in
`tests/test_invariants_derived.py` go red.

Full audit: docs/r6-sizing-census-2026-09-22.md
- 2026-11-25a (claude-code/claude-opus-5-5): rerank 2026-11-25a, applying the 2026-11-24b proposal on the owner yes (ASK-13): LATER -> SOMEDAY. Gate-speed perf only; a checker rewrite needs its own sabotage.
- 2026-12-12a (claude-code/claude-opus-5-5): rerank 2026-12-12a: NEXT on the owner word (DEC-41: "Promote the three"); milestone iteration speed. Profile figures are from 2026-08-17: re-measure on today's tree first (TK-331 profiling).
- 2026-12-22a (claude-code/claude-opus-5-6): Plan for the triple landed 2026-12-22a: docs/r6-triple-plan-2026-12-22.md (ACTIVE-PLAN; nothing built, nothing measured). Verdict: build TK-233/234/238 together, but MEASURE FIRST; thresholds and commands in its section 6 (emission under 3% of suite time and under 10% of graph-write drops TK-238 and its worklist). Repair first: test_paranoia_runs_delta_verifier_per_commit fails on I10, so it never tests the verifier. Lean: log a CORRESPONDENCE.md 7.1 gap plus two small theorems, no model change. Next action: the re-measure, on an idle laptop.
- 2026-12-26a (claude-code/cloud): closed: The check it would speed up is gone with the change log (TK-404 step 3, DEC-50).
  residual risk: none
