---
type: Task
id: TK-258
aliases: [P15]
title: the remaining fragment leaves -- PDerivedTTU arms, and the twoStrata cap
brief:
pri: SOMEDAY
state: open
size: L
deps: []
related: []
parent:
labels: [formal]
source: board
source_hash: 0d3f09053315
created: 2026-08-16
taskpy_moved: 2026-10-13d
taskpy_updated: 2026-10-13d
updated: 2026-12-09a
---

the remaining fragment leaves — `PDerivedTTU` arms, and the `twoStrata` cap

## Traps

None recorded. This row sits below `NEXT`, so it never had an item block; traps for it, if any, live at the pointer below.

## Read first

- [`formal/HANDOFF.md`](../formal/HANDOFF.md) — **first, for any formal item**: the proof frontier, what is proved and what the next lemma is (`HANDOFF.md`’s pointer rule. Enforced by nothing since 2026-09-07, when the checker was deleted with `.scratch/tasktool/`; `TK59` is the row that would re-enforce it.)
- [`FINAL_REVIEW.md`](formal/FINAL_REVIEW.md) §4(c)(ii) + §3.1 item 3

## Log

### 2026-08-21

Migrated from the `HANDOFF.md` board by `migrate.py` (SPEC.md section 7). **`created` is an approximation**: the board never recorded one, so it is set to this row’s `moved` value (`2026-08-16`), which is an upper bound on the real creation date, not a measurement. Body is the board cell: summary line plus the row’s pointer.

### 2026-10-13d

Sprint re-rank 2026-10-13d (user-approved in chat): LATER -> SOMEDAY. The row widens the formal surface, against the current goal (user 2026-09-22c: make the assurance surface honest and legible, not wider). Revisit only on a concrete need.
- 2026-12-08b (claude-code/claude-sonnet-5-5): TK-312 (2026-12-08, step 6): the graph index now accepts positive recursion through derived relations (SCC least fixpoint, DEC-25), so the shipped compiler is looser than Lean Spec/Stratify.lean stratify_* and CascadeStrata.lean runCascade2 has no SCC branch. Nothing proved is false: W4Fragment.twoStrata already excludes the shape. SOMEDAY (XL): model the SCC fixpoint (over-delete the downstream region, re-derive to the least fixpoint, park until lower strata drain) and the audit_fixpoint from-scratch comparison. Declared gap: formal/CORRESPONDENCE.md 7.1 (2026-12-08 entry); plan docs/tk312-scc-fixpoint-plan-2026-12-08.md.
- 2026-12-08b (claude-code/claude-sonnet-5-5): Correction (2026-12-09, TK-312 fix round 6 review): the 2026-12-08b log entry here says W4Fragment.twoStrata already excludes the shape. That is FALSE and was dropped from formal/CORRESPONDENCE.md 7.1. The real boundary is W4Fragment computedOrDirect / directArmsBare. Do not rely on the earlier claim.
- 2026-12-08b (claude-code/claude-opus-5-5): Correction 2026-12-09 (TK-312 fix round 6 review): the 2026-12-08b entry above says W4Fragment.twoStrata already excludes the TK-312 recursive shape. That is FALSE as measured: twoStrata holds on both B_multi and D_self (src/zanzibar/schema/reports.py::w4_fragment_report counts only computed refs, not TTU targets or usersets). Every admitted positive derived cycle is out of the fragment via computedOrDirect (a TTU in the cycle) or directArmsBare (a [T#p] userset in the cycle); verifier sweep found 0 counterexamples. formal/CORRESPONDENCE.md 7.1 is corrected; see docs/tk-312-verify-2026-12-08.md "Fix round 6 review".
- 2026-12-09a (claude-code/claude-opus-5-5): Owner 2026-12-09 (verbatim), on modelling the TK-312 SCC fixpoint in Lean (RISK-19) and keeping recursive schemas out of the Lean leaf-rule corpus: "Not sure about the lean, we'll leave that unwritten and look into it when the next opus or fable release since if they can solve the Riemann hypothesis they can probably model this thing". So: no Lean model for now; revisit on a new model release. The corpus exclusion stands as is.
