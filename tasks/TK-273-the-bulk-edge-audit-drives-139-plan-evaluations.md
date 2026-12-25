---
type: Task
id: TK-273
aliases: [R6-19]
title: the bulk edge audit drives ~139 plan evaluations per object reconcile (2.0% self)
brief:
pri: SOMEDAY
state: closed
size: '?'
deps: []
related: []
parent: R6
labels: [perf]
source: docs/perf-round6-audit-2026-08.md
source_hash:
created: 2026-08-18
taskpy_moved: 2026-09-22b
taskpy_updated: 2026-09-22b
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
---

`src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill._reconcile_subject_edge`

**Measured (2026-08-17 motivating-measurement pass):** **145,560 calls; cum 25.4%, but tottime only 2.0%** — 145,560 calls over 1,050 `_reconcile` calls = **~138.6 bare-entity audit members per object reconcile**, each paying a full `plan.check_fn` evaluation. **The honest statement is that this call site is the DENOMINATOR**, not that the function is a quarter of a bulk build.

**Filed 2026-08-18, outside the audit’s two-phase workflow**, because 25.3% of a bulk build belonged to no candidate and an unowned number is how a finding gets lost. Filing it is a claim that the number has an owner, not that the work is justified.

**What it owes before it is worth landing, in order** (the first two are cheap): (1) instrument the duplicate-evaluation rate — if it is near zero on real corpora the item is finished, declined; (2) hoist the `_residue_state` read out of the per-subject loop and measure, since it needs no soundness argument at all; (3) only then design the memo, with the interleaved-write argument written down.

## Traps

⚠ **Read your id’s entry in [`perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) — INCLUDING its verifier corrections — and that file’s §"Traps the numbers do not carry", before taking this id.** The audit’s own rule: *do not implement from titles alone*. Eighteen findings survived adversarial verification with **0 refuted**, but several impacts were downgraded, several fix sketches were corrected, and one fix was refuted outright while its finding stood.

⚠ **Optimizing anything INSIDE this function has a 2.0% ceiling.** The only material win is evaluating the audit set fewer times, or over fewer members. This is the decomposition trap caught at filing time rather than after a landing.

⚠ **The memo that looks obvious is not obviously sound.** `check_fn` closures read live `bf` state, and both `_reconcile` and `_reconcile_subject_edge` *write* residues between the two evaluation points, so a `(subject) → bool` memo needs an argument that no interleaved write can change the answer — not just the observation that the arguments match. That argument has not been made.

⚠ **Weaker provenance than `R6-1`..`R6-18`:** self-filed 2026-08-18, not from the two-phase workflow — no finder wrote it, no verifier adversarially reviewed it. And it **overlaps declined `R6-14`** (already measured at a 5.0% ceiling) while `R6-10` is the incremental-path twin of the same memoization idea: read both verdicts first.

⚠ **Decompose every cumulative share before quoting it as a target.** `R6-10`’s headline 59.8% was CUMULATIVE; decomposed it was `_direct_incoming` 28.4% + `_nodes_by_ids` 30.7%, and the realised win came from the two SELECTs, not the headline. `R6-19` is the same trap caught earlier.

## Read first

- [`docs/perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) §`### R6-19` — the entry, **including its verifier corrections**
- the same file, §"Traps the numbers do not carry" — the round-wide traps. Read the section; it is short, and it is the only home for how many there are. (This line used to say "the five", attributed to the tree generator recounting them at generation time. That generator was deleted with `.scratch/tasktool/` on 2026-09-07, so the attribution named a mechanism that could not run — `TK61`, reworded 2026-09-07b. A bare "five" with no attribution would have been worse: that is an unsourced restated count.)
- [`R6_PROFILE_2026-08-17.md`](benchmarks/results/R6_PROFILE_2026-08-17.md) — verdicts, method, and the two honest limits (in-memory SQLite understates statement-count wins; cProfile depresses throughput)
- `src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill._reconcile_subject_edge` — the code
- [`docs/perf-next-round.md`](docs/perf-next-round.md) — the fence and the reopening rule
- `python scripts/task.py show R6` — the parent: round-wide order, traps and the re-run recipe (`python -m benchmarks.profile_r6[_write] --target <t>`, never beside another bench or a pytest run)

## Log

### 2026-08-21

**Migrated by `migrate.py`, and this row is a CORRECTION.** The first migration pass classified every id whose disposition string was not literally `closed` as retired, which wrote this live item into `retired-ids.txt` — an irreversible sink, since `task.py` refuses to re-mint a retired id. Its true disposition (`MOTIVATED, unlanded`) is taken from `docs/perf-round6-audit-2026-08.md`, the audit that owns these ids, not from the `R6` board row’s summary prose (which undercounts the land list by one and overcounts the declines by one). `parent: R6` makes the round a rollup: closing the last child is what reports that `R6` itself can close. **`created` (`2026-08-18`) is RECORDED, not approximated** — but it is recorded by a DIFFERENT source than the other thirteen children: the audit doc states `2026-08-15` for itself and explicitly disclaims this id (*"NOT a product of the 2026-08-15 audit — no finder wrote it, no verifier adversarially reviewed it"*). `2026-08-18` is the filing date its own `### R6-19` entry heading carries. `moved` is the `R6` board row’s value.

### 2026-09-22b

CORRECTION 2026-09-22b: step (2)'s claim that the `_residue_state` hoist "needs no soundness
argument at all" is WRONG AS WRITTEN, verified first-hand.

`src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill._residue_state` (`:390`) returns FRESH COPIES --
`return e.stars, set(e.neg), set(e.upos)` -- and the loop body in `::_reconcile_subject_edge`
MUTATES AND WRITES BACK: `(neg.add if want_neg else neg.discard)(skey)` then
`self._store_residue(o_type, rel, o_name, stars, neg, upos)` (`:706-707`, dated 2026-09-22).
So today each subject reads a snapshot that INCLUDES the previous subject's committed `neg`
change; hoisting the read out of the loop replaces per-subject snapshots with one shared mutable
set across the whole loop. That may well be equivalent -- but it is an argument, not a no-op,
and it is the sizing-comes-in-low pattern appearing inside the CHEAPEST sub-step of the cheapest
row. `formal/conformance/test_conformance_bulk_state.py` is the differential gate that would
catch a residue-ordering change.

WORTH IT, BUT TO CLOSE IT. The honest framing is already on this row: the call site is the
DENOMINATOR, and optimizing inside it has a 2.0% self ceiling. Step (1) is "instrument the
duplicate-evaluation rate -- if it is near zero on real corpora the item is finished, DECLINED".
It overlaps already-declined R6-14 (5.0% ceiling). Scope a session to step (1) only; do not
drift into step (3), the memo. This is the cheapest row to close and the worst to optimize.

LEAN: zero cost. `_reconcile_subject_edge` has ZERO `CORRESPONDENCE.md` anchors (mechanical
census this session); the bulk build/backfill path has no Lean model, being pinned by a
Python-to-Python differential identity gate instead.

PROVENANCE TRAP (unchanged, restated because it bears on the decline): self-filed 2026-08-18
outside the two-phase workflow -- no finder wrote it, no verifier adversarially reviewed it. It
is the only R6 row with no adversarial review.

Full audit: docs/r6-sizing-census-2026-09-22.md

STEP (1) IS DONE, AND IT SAVES THE ROW RATHER THAN CLOSING IT. The user asked this session to
close R6-19 if I was "pretty sure" it was no good. Measuring first was cheap and the measurement
REVERSED the answer, so it is not closed.

Probe: `benchmarks/probe_r6_19_dup_eval.py` (tracked), demorgans_law_2 bulk build at scale 40,
980 raw tuples. It wraps every compiled `plan.check_fn` and counts (plan, key) multiplicity,
answer stability, and -- the part that decides the item -- whether a duplicate falls inside ONE
`_reconcile` invocation or across two. Literal output:

  total plan.check_fn evaluations : 5,168
  distinct (plan, key) pairs      : 340
  redundant evaluations           : 4,828 (93.4% of all evaluations)
  pairs whose ANSWER CHANGED      : 80
  _reconcile calls observed       : 140
  evaluations OUTSIDE a _reconcile: 0 (0.0%)
  redundant WITHIN one _reconcile : 1,440 (27.9%)   <- memoizable
  redundant ACROSS _reconcile     : 3,388 (65.6%)   <- fixpoint re-asking, NOT memoizable

THE DECLINE CONDITION IS NOT MET. This row says "if it is near zero on real corpora the item is
finished, declined". 93.4% is not near zero, and even the SOUND part -- 27.9% -- is not. Taking
the call site's 25.4% cum, a perfect intra-reconcile memo is worth roughly 7% of a bulk build,
which is ABOVE the 5.0% ceiling at which R6-14 was declined. So the round's own standard does not
retire this one.

AND THE TRAP'S SOUNDNESS WORRY IS NOW EVIDENCE, NOT SUSPICION. 80 of 340 pairs change their
answer (False -> True) within a single build, so a `(subject) -> bool` memo held ACROSS
`_reconcile` calls would serve a stale answer. That is step (3) refuted empirically for the
cross-call form -- which is exactly the 65.6%. What survives is the intra-reconcile memo only,
and it still owes the interleaved-write argument, because `_reconcile_subject_edge` mutates and
stores residues WITHIN one reconcile too (see the 2026-09-22b correction above).

INSTRUMENT CONTROL: `_reconcile_subject_edge` is also called from the edge-apply path
(`bulk_backfill.py:801`) outside any `_reconcile`, which would have invented memoizable
duplicates by bucketing them with the previous reconcile. The probe gives every such evaluation
its own scope id so it can never pair. On this corpus that count is 0 -- i.e. the workload does
not exercise that path, so the split is honest here but the corpus is NOT proof the path never
fires. A wider corpus is the obvious next refinement.

NET: step (1) discharged, step (3)'s cross-call form refuted, and the item now has a measured
basis it has never had since it was self-filed in 2026-08-18. Remaining scope is narrower and
better defined: an intra-reconcile memo worth <= 27.9% of evaluations, owing the interleaved-write
argument. Still do step (2) -- the hoist -- with the soundness note above, not as a free win.
- 2026-11-20a (claude-code/claude-opus-5-5): rerank 2026-11-20a: LATER -> SOMEDAY. Perf work: docs/architecture/decision-log.md, section The project goal, 'Rejected: perf as the goal'; the goal is an honest, legible assurance surface (user 2026-09-22c). When perf reopens, its first move is TK-34.
- 2026-12-23a (claude-code/cloud): closed: Obsolete: the function lived in bulk_backfill.py, which TK-28 deleted (merge bf3855e). The streaming builder works the closure out as sets and has no such scan or audit.
  residual risk: none
