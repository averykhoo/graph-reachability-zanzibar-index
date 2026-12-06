---
type: Task
id: TK-288
aliases: [P21]
title: a fourth zcli mode so a fragment predicate can be DIFFERENTIALLY checked, not mirrored
brief: zcli has 3 modes and no channel for a Prop; a 4th makes the mirror a real differential
pri: LATER
state: closed
size: M
deps: []
related: []
parent:
labels: [formal]
source: board
source_hash: ea8db643136e
created: 2026-08-31
taskpy_created: 2026-08-31b
taskpy_moved: '2026-10-14'
taskpy_updated: '2026-10-14'
moved: 2026-12-05c
updated: 2026-12-05c
status: deprecated
closed: 2026-12-05c
---

`formal/conformance/test_leaf_namespace_correspondence.py` checks that no schema Python
accepts violates Lean's `LeafRules.lean::NoLeafSubjects`. It cannot ASK Lean: `zcli` exposes
exactly three modes (`spec` / `graph` / `graph-state`, `Cli.lean:14`, rc 4 for anything else)
and has no channel to evaluate an arbitrary `Prop`. So the file **re-implements** the
predicate in Python and says so in its own docstring. **The residual that leaves open: the
mirror can be wrong in the SAME direction as the model, and nothing notices.** A fourth
`zcli` mode taking an encoded `Schema` and printing the decision of
`Decidable (NoLeafSubjects S)` (the instance already exists, `LeafRules.lean:605`) turns
every such mirror into a real differential over the 50-schema corpus.

Filed 2026-08-31b out of `P20`. It generalises: the same three-mode ceiling blocks a
differential for **every** `W4Fragment` field, which is what makes the LOUD 0 / MIXED 3 /
SILENT 7 classification in `test_w4fragment_scope_pin.py::W4FRAGMENT_SCOPE` an argued table
rather than a measured one. Doing this well probably means a generic
"decide-this-fragment-predicate" mode, not one hard-wired to `NoLeafSubjects`.

## Traps

* ⚠ **Do not describe the existing mirror as machine-checked while this is open.** Its
  docstring names the requirement deliberately; weakening that wording is how a
  re-implementation gets mistaken for a differential.
* ⚠ **A new zcli mode is a Lean change**: request decoder, output shape, a `runner.run_*`
  parser, and a `lake build zcli`. It is not a Python-only test.
* ⚠ Adding a mode touches `Cli.lean`'s closed exit-code set (0-5, rc 4 = unrecognized mode).
  Check what asserts that set before extending it.

## Read first

* `formal/conformance/test_leaf_namespace_correspondence.py` module docstring -- it states
  the requirement in the words this item has to satisfy.
* `formal/lean/ZanzibarProofs/Cli.lean` -- the three modes and the exit-code contract.
* `formal/conformance/runner.py::invoke_zcli` -- how a request reaches the binary.
* `formal/history/PROOF_STATUS.md` `## Session 2026-08-31b` sec 3(ii).

## Log

### 2026-09-06b

source: hand -> board by HAND EDIT 2026-09-06b, the route docs/tasktool-spec.md sec 3.1 prescribes for a wrong source value ('a hand edit plus a Log entry saying so'). Reason: this task was filed by hand AND given a board row in the same session under the dual-update contract, so sync reconciles it against the board (it reported BODY drift '(never reconciled)') while ack REFUSED it as hand-sourced (rc 2, task.py::op_ack:3175) -- a permanent red with no verb to clear it (trial friction A7 item 1). The tool's own remedy (delete the file, new --id --source board) would delete a committed task file, which sec 4 forbids, and would reset created. Body left as-is: it already matches the board cell.

First reconciliation against the board row filed 2026-08-31b: cell and task body agree (fourth zcli mode so a fragment predicate is differentially checked, not mirrored; Cli.lean:14 three modes, rc 4 otherwise).

### 2026-09-23d

Half-absorbed by DW-1 (2026-09-23d). A fourth zcli mode now EXISTS: mode=fragment (Cli.lean::fragmentJson, runner.run_fragment). It decides W4Fragment per field, and the differential pattern is proved out in formal/conformance/test_conformance_fragment.py. What remains for this row is NoLeafSubjects: add a key to fragmentJson (the Decidable instance exists, LeafRules.lean) and turn test_leaf_namespace_correspondence.py mirror into a differential against it. Likely S now, not M. The exit-code set gained no new code; fragment mode reuses rc 5 for an ops stream.

### 2026-10-04g

Closability sweep 2026-10-04g (agent report, UNVERIFIED first-hand unless marked; the session did not act on it): NEARLY CLOSABLE, size now S. The channel exists: Cli.lean::fragmentJson emits an admission object incl. noLeafSubjects (AdmissionDecide.lean admNoLeafSubjectsB, from TK104), and formal/conformance/test_conformance_fragment.py::test_lean_admission_verdict_matches_the_prediction compares it to Python. Residual: tests/test_leaf_namespace_correspondence.py still says zcli exposes exactly three modes and is still a hand mirror. Re-point that test at the Lean verdict, then close.

### 2026-10-13d

Sprint re-rank 2026-10-13d (user-approved in chat): stays LATER, first in line after HS-5 when a NEXT slot frees. TK3 gave its slot to TK123 (user put the rename in NEXT); P21 gave its slot to TK138.

### 2026-10-14

From TK119 (closed 2026-10-14, commit e3581aa; challenge X8 in docs/tk119-leaf-rules-differential-2026-10-14.md). zcli now has a "leaf-rules" mode (formal/lean/ZanzibarProofs/Cli.lean::leafRulesJson) that prints schemaRewrites S and leafRewrites S as JSON, differentially checked against compile_ruleset by formal/conformance/test_conformance_leaf_rules.py. That is the channel this row wants for NoLeafSubjects over schemaRewritesL: the predicate can be evaluated on the emitted rules instead of mirrored. Left for this row on purpose (its Traps): the "exactly three modes" wording in the test_leaf_namespace_correspondence.py follow-up; do not call the mirror machine-checked until this row makes it so.
- 2026-11-20a (claude-code/claude-opus-5-5): rerank 2026-11-20a: LATER -> NEXT. HONEST: replace a hand mirror of a Lean predicate with a differential check. The owner's 2026-10-13d order put it second, 'first in line after HS-5 when a NEXT slot frees' (HS-5 is TK-275, now NOW). Size disputed: frontmatter M, the 2026-10-04g sweep says S (UNVERIFIED).
- 2026-11-25a (claude-code/claude-opus-5-5): rerank 2026-11-25a, applying the 2026-11-24b proposal on the owner yes (ASK-13): NEXT -> LATER. Real honesty gain but a Lean change (M); the mirror docstring already says it is a mirror, so nothing is overclaimed meanwhile; DEC-22 defers Lean. First LATER row to come back.
- 2026-12-03a (claude-code/claude-opus-5-5): Plan 2026-12-03: zcli already has 5 modes incl. fragment (formal/lean/ZanzibarProofs/Cli.lean), so the row premise of a missing mode is stale. The ask for a NoLeafSubjects decider still stands (verify doc docs/atlassian-integration-verify-2026-12-03.md section f).
- 2026-12-05c (claude-code/claude-opus-5-5): closed: differential of the Python noLeafSubjects mirror against Lean admission over the corpus (d033b55)
  residual risk: RISK-14
