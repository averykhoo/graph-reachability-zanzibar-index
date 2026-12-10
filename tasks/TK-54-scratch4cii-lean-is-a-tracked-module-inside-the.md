---
type: Task
id: TK-54
aliases: [TK54]
title: Scratch4cii.lean is a tracked module inside the gated proof tree -- delete or justify
brief: found 2026-09-05b while landing P3; sorry-free, source of the linter warnings; pre-existing, untouched
pri: LATER
state: closed
size: S
deps: []
related: [P5]
parent:
labels: [formal]
source: board
source_hash: 746043b9a68a
created: 2026-09-05
taskpy_created: 2026-09-05b
taskpy_moved: 2026-09-06b
taskpy_updated: 2026-09-06b
updated: 2026-12-10a
status: deprecated
closed: 2026-12-10a
moved: 2026-12-10a
---

`formal/lean/ZanzibarProofs/GraphIndex/Scratch4cii.lean` is a TRACKED module INSIDE the gated
lake package (committed at `a55a433`; sorry-free; it is the source of the build's linter
warnings). Found 2026-09-05b while landing `P3`, left untouched. Decide: delete it (its
content is either already in `LeafRules.lean`/`Leaf.lean` or belongs in `formal/history/`),
or rename it to say what it pins and give it a docstring that justifies its place in the
build. Whichever: the job count (1089) and `MIN_SCANNED_LEAN_FILES` move — re-measure, do not
difference. Related: `P3` (closed), `formal/history/PROOF_STATUS.md` `2026-09-05b` §9.5.

## Log

### 2026-09-06b

source: hand -> board by HAND EDIT 2026-09-06b, the route docs/tasktool-spec.md sec 3.1 prescribes for a wrong source value ('a hand edit plus a Log entry saying so'). Reason: this task was filed by hand AND given a board row in the same session under the dual-update contract, so sync reconciles it against the board (it reported BODY drift '(never reconciled)') while ack REFUSED it as hand-sourced (rc 2, task.py::op_ack:3175) -- a permanent red with no verb to clear it (trial friction A7 item 1). The tool's own remedy (delete the file, new --id --source board) would delete a committed task file, which sec 4 forbids, and would reset created. Body left as-is: it already matches the board cell.

First reconciliation against the board row filed 2026-09-05b: cell and task body agree (Scratch4cii.lean tracked inside the gated package since a55a433; delete or justify; job count and MIN_SCANNED_LEAN_FILES move -- re-measure).
- 2026-12-10a (claude-code/claude-sonnet-5-5): DECISION (PROVISIONAL, claude-sonnet-5-5): rename + justify, not delete. First-hand READ: of 72 decls in Scratch4cii.lean only 4 names occur elsewhere (bare_publicOfLeaf_none, bare_subject_not_leafNode twins in Leaf.lean; derNodeB mention; strong_shadow_false_at_d_own_sigma0 cite), the rest (derNodeB_correct, clsB/termB/shadowB_correct(_weak), strong_shadow_false_at_raw/_mixed, mixed_is_strict_superset, battery pins) exist nowhere else, so deleting loses the UntaintedShadow regression floor. 0 sorry; no audited_theorems/CORRESPONDENCE/verify.sh reference. DONE (uncommitted): git mv to GraphIndex/ShadowBattery.lean (namespace ShadowBattery, header paragraph justifying its place), live refs retargeted in ZanzibarProofs.lean, Leaf.lean, LeafRules.lean, CascadeStable.lean. Counts re-measured: MIN_SCANNED_LEAN_FILES=64 unchanged (rename), lake 2164 jobs, 0 sorry, audit 745/745, anchors 877/877. verify.sh lean green through 4d3; step 4e FINAL_REVIEW counts pin red from OTHER rows tests (doc 4715/5979 vs tree 4720/5984): regenerate at integration. Next: verifier, then commit.
- 2026-12-10a (claude-code/claude-sonnet-5-5): Correction (fix round 1): the earlier comment's 'lake 2164 jobs' is the `lake build zcli` count. The library build the row asked about (1089 at filing) is 1097 jobs, rc=0. No tracked docs/tk54-*-2026-12-10.md exists: the 72-decl census and the keep-and-justify decision live only on this task record (acceptable for an S row). Fix round 1 also restored the old file name 'Scratch4cii.lean' inside the recorded literal build-error text in ShadowBattery.lean (observations of a build under that name), rewrote the stale 'absorbed or deleted' comment above the import in ZanzibarProofs.lean, and replaced the stale line-range cite in Leaf.lean with ShadowBattery.lean::bare_publicOfLeaf_none / ::bare_subject_not_leafNode.
- 2026-12-10a (claude-code/claude-opus-5-5): closed: Scratch4cii.lean renamed to GraphIndex/ShadowBattery.lean (namespace Zanzibar.ShadowBattery; only 4 of 72 decls exist elsewhere, so renamed rather than deleted, PROVISIONAL); cites retargeted; lake build ok, 0 holes. Commit 10136c7; integration gate green 29c9922.
  residual risk: none
