---
type: Task
id: TK-228
aliases: [R6-1]
title: set-engine lookup re-runs check with a fresh memo per candidate (91.4% of lookup)
brief:
pri: NOW
state: closed
size: L
deps: []
related: []
parent: R6
labels: [perf]
source: docs/perf-round6-audit-2026-08.md
source_hash:
created: 2026-08-15
taskpy_moved: 2026-09-22b
taskpy_updated: 2026-09-22b
moved: 2026-12-10a
updated: 2026-12-12b
status: deprecated
closed: 2026-12-10a
---

`src/zanzibar/setengine/engine.py::SetEngine.lookup`

**Measured (2026-08-17 motivating-measurement pass):** **74.1 `check` calls per `lookup`** and **91.4%** of lookup wall time; `lookup` degrades **2.5×** from scale 400→1600 while `check` stays flat. The biggest read ceiling in the round — and it is last in the land order anyway, on purpose.

**Verdict: MOTIVATED — still to land.** Position **10 of 10** in the audit’s recommended order (`R6-6 → R6-11 → R6-5 → R6-4 → R6-9 → R6-18 → R6-16 → R6-7 → R6-8 → R6-1`). That order is a RECOMMENDATION and is deliberately NOT encoded as `deps`; neither is `R6-16`’s co-design requirement, which is simultaneity rather than precedence and lives in the traps of `R6-16`/`R6-7`/`R6-8`. **No row in this round has `deps`.**

## Traps

⚠ **Read your id’s entry in [`perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) — INCLUDING its verifier corrections — and that file’s §"Traps the numbers do not carry", before taking this id.** The audit’s own rule: *do not implement from titles alone*. Eighteen findings survived adversarial verification with **0 refuted**, but several impacts were downgraded, several fix sketches were corrected, and one fix was refuted outright while its finding stood.

⚠ **`R6-1` has the biggest read ceiling in round 6 and must NOT be landed from it.** The profile proves `check` *dominates*; it does not prove sharing *eliminates* — the redundant fraction is **unmeasured**. The naive shared memo is a **correctness bug by this audit’s own counterexample**: the finding stood, the proposed fix was REFUTED. Prototype the two-tier design in the verdict behind a measurement; do not land off the percentage.

⚠ Owes a `CORRESPONDENCE.md` §7 log entry even though forward `lookup` is unmodeled.

⚠ **Decompose every cumulative share before quoting it as a target.** `R6-10`’s headline 59.8% was CUMULATIVE; decomposed it was `_direct_incoming` 28.4% + `_nodes_by_ids` 30.7%, and the realised win came from the two SELECTs, not the headline. `R6-19` is the same trap caught earlier.

## Read first

- [`docs/perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) §`### R6-1` — the entry, **including its verifier corrections**
- the same file, §"Traps the numbers do not carry" — the round-wide traps. Read the section; it is short, and it is the only home for how many there are. (This line used to say "the five", attributed to the tree generator recounting them at generation time. That generator was deleted with `.scratch/tasktool/` on 2026-09-07, so the attribution named a mechanism that could not run — `TK61`, reworded 2026-09-07b. A bare "five" with no attribution would have been worse: that is an unsourced restated count.)
- [`R6_PROFILE_2026-08-17.md`](benchmarks/results/R6_PROFILE_2026-08-17.md) — verdicts, method, and the two honest limits (in-memory SQLite understates statement-count wins; cProfile depresses throughput)
- `src/zanzibar/setengine/engine.py::SetEngine.lookup` — the code
- [`docs/perf-next-round.md`](docs/perf-next-round.md) — the fence and the reopening rule
- `python scripts/task.py show R6` — the parent: round-wide order, traps and the re-run recipe (`python -m benchmarks.profile_r6[_write] --target <t>`, never beside another bench or a pytest run)

## Log

### 2026-08-21

**Migrated by `migrate.py`, and this row is a CORRECTION.** The first migration pass classified every id whose disposition string was not literally `closed` as retired, which wrote this live item into `retired-ids.txt` — an irreversible sink, since `task.py` refuses to re-mint a retired id. Its true disposition (`MOTIVATED, unlanded`) is taken from `docs/perf-round6-audit-2026-08.md`, the audit that owns these ids, not from the `R6` board row’s summary prose (which undercounts the land list by one and overcounts the declines by one). `parent: R6` makes the round a rollup: closing the last child is what reports that `R6` itself can close. **`created` (`2026-08-15`) is RECORDED, not approximated** — it is the date the audit doc that minted these ids states for itself; `moved` is the `R6` board row’s value.

### 2026-09-22b

2026-09-22b LEAN VERDICT + the standing refusal, restated because the percentage keeps
attracting sessions.

LEAN: no def change IF standalone `check` answers are preserved, but a sec 7 entry is owed
regardless. `CORRESPONDENCE.md` sec 2 pins `SetEngine/Eval.lean::SetEngineModel.check`
answer-for-answer against `SetEngine.check` and states it is explicitly NOT an algorithm twin;
it anchors the closures `::SetEngine.check.sat`, `.sat_expr`, `.direct_leaf`,
`.member_via_usersets`, `.ttu_leaf` -- RENAMING ANY OF THEM FAILS `verify.sh lean`, and the
two-tier promotion logic lands inside `.sat`. Forward `lookup` is unmodelled (sec 7 P1/N17);
`_instances_of_type` has zero anchors.

DO NOT LAND THIS FROM THE 91.4%. That figure proves `check` DOMINATES; it does not prove sharing
ELIMINATES, and the redundant fraction is UNMEASURED. The naive shared memo is a correctness bug
by the audit's own counterexample (`x: [user] but not y` / `y: [user] but not x`): the lowlink
guard is `if my_low >= depth:`, so it memoizes a frame that is the root of its own cycle -- a
root-context cycle-broken answer, not a root-independent truth. This is the only fix in the
round that was REFUTED OUTRIGHT while the finding stood.

SO THE FIRST DELIVERABLE IS A MEASUREMENT SESSION, not a change session: instrument the
redundant fraction, then prototype the two-tier design behind it. Realistically two sittings
minimum, three likely. The hard part is proving the clean-sharing promotion rule sound against
non-monotone Exclusion on a schema class (`CyclicDerivedDependency`, ruleset-less) the engine
deliberately admits; `tests/test_lookup_oracle.py` is what would go red.

UNVERIFIED, for the next session to re-grep before sizing: a subagent census this session
reported THREE `self.check(...)` sites in `src/zanzibar/setengine/engine.py` (`:1544`/`:1599`/`:1624`) where
this row's evidence block names two. Not re-verified first-hand.

Full audit: docs/r6-sizing-census-2026-09-22.md
- 2026-11-20a (claude-code/claude-opus-5-5): rerank 2026-11-20a: LATER -> SOMEDAY. Perf work: docs/architecture/decision-log.md, section The project goal, 'Rejected: perf as the goal'; the goal is an honest, legible assurance surface (user 2026-09-22c). When perf reopens, its first move is TK-34.
- 2026-11-25a (claude-code/claude-opus-5-5): rerank 2026-11-25a, applying the 2026-11-24b proposal on the owner yes (ASK-13): SOMEDAY -> LATER. The only perf row that might breach DEC-22 'not much slower than brute force'; first step (S) is a measurement against brute force, not a fix. A naive shared memo is a correctness bug.
- 2026-12-05c (claude-code/claude-opus-5-5): FINDING from TK-34 canary (MEASURED 2026-12-07, gdrive/demorgans small scale, paranoia off): graph check ~16x slower than the set engine, demorgans reverse ~60-90x, build 40-110x, lookup ~1x. The DEC-22 absolute bar "not much slower than brute force" reads red at this scale; likely per-query SQLAlchemy overhead (REASONED, not measured). See docs/tk34-canary-2026-12-07.md. Owner call whether the bar is a goal at this scale.
- 2026-12-07b (claude-code/claude-opus-5-5): DEC-37 (owner): read DEC-22 "not much slower" in absolute terms, milliseconds scaled to a DB query latency, not as a graph/set ratio at small scale. Next action: propose the reference (e.g. one primary-key SELECT round trip on the same backend and connection) and the multiple, measure graph check/lookup/build latency against it on SQLite and PostgreSQL, confirm the bar with the owner.
- 2026-12-08b (claude-code/claude-opus-5-5): Rerank 2026-12-08b: in NEXT as a MEASUREMENT session first (no naive shared memo; the row calls that a correctness bug). Driver: docs/tk314-scale-results-2026-12-06.md section 3.2, set-engine lookups 317-563 s per user at tenant scale; RISK-5 has no remedy chosen.
- 2026-12-09b (claude-code/claude-sonnet-5-5): TK-228 round-3 fixes applied, doc only, UNCOMMITTED: docs/tk228-lookup-measurement-2026-12-09.md (untracked, with benchmarks/tk228_lookup_measure.py and results/tk228_lookup_2026-12-09_s*.jsonl). Edits: 6.4 item 2 W/checks ranges, 3 item 4c ranges plus explicit statement that the depth guard catches only the all-roots hook (depth2 ghost 0.2087-0.3846 vs true 0.5616-0.746), 6c title/body restated (per-lookup shared memo, taint only if in-stack hit reachable) and criterion (c) requires the hook-independent control. Harness not changed. RED/owed: the hook-independent control (memo-at-return cross-check) is not built. Nothing in src/. Next action: add that control to measure_subject, see it red under depth2, then file TK-228a.
- 2026-12-09b (claude-code/claude-sonnet-5-5): Committed b20489a (no src/test change). Docs: docs/tk228-lookup-measurement-2026-12-09.md, docs/tk-228-verify-2026-12-09.md; harness benchmarks/tk228_lookup_measure.py, results benchmarks/results/tk228_lookup_2026-12-09_*.jsonl. LANDED: measurement plus control. BUILDS: harness runs clean, lint_gate rc=0. RED: none known. Next: full gate (coordinator).
- 2026-12-09b (claude-code/claude-opus-5-5): Measurement step DONE (b20489a, gate green 2026-12-10): docs/tk228-lookup-measurement-2026-12-09.md section 6: 77-95% of sat evaluations in a lookup are repeats, check is 89-96% of lookup wall, ~0.2 ms per raw id, linear in result size (5 s at 24k ids, 41 s at 243k). Row stays open as the implementation row (PROVISIONAL, coordinator: no new id). Next action: build the section 6c design (per-lookup shared memo; taint machinery only if step 1 finds an in-stack hit reachable) behind the oracle grid, re-measure s3/s5/s7, CORRESPONDENCE section 7 entry, full gate. Owner question with it: the DEC-37 multiple (doc proposes <=1 PK-SELECT yardstick per returned id).
- 2026-12-10a (claude-code/claude-opus-5-5): closed: Per-call shared check memo in lookup/lookup_reverse/expand (engine.py::_LookupShared, call-local + in-stack taint); 21-test pin tests/test_tk228_lookup_shared_memo.py, verifier sabotages A/B/C/E red, 15,750-comparison fuzz 0 mismatches. Advisory: no test pins that the memo is actually consulted (losing the speed-up passes). DEC-37 per-id SELECT bar still owed to owner. Commit 60a8472; gate green 29c9922.
  residual risk: none
- 2026-12-12b (claude-code/claude-opus-5-5): Owed DEC-37 bar now set by the owner: DEC-42 (0.5 s target per lookup, >1 s slow, ~1 s fine for 100-1,000 results). Superseeds the <=1 PK-SELECT per id proposal. Post-memo lookup numbers not yet re-measured: TK-325.
