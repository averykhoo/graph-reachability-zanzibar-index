---
type: Decision
id: DEC-36
title: Catch citation-format slips with a fast lint, and report the case as engine feedback
actor: owner
decided: 2026-12-07
session: 2026-12-07a
decision_status: ACCEPTED
body_sha: sha256:f987f87c1de0c4d092e8be843b75518f744dd84827d9801a89b71fe704a47e3b
---

Owner, 2026-12-07, verbatim, after the gate went red on a `TK[-]305` citation (no hyphen) in the ledger entry written by the 2026-12-05c clean close:

> we should use lint to catch that earlier in the future

and, on the proposal to move the minted-token check into `scripts/handoff_lint.py` and report the gap upstream:

> put this into the context engine feedback too with the cited example

Reading (agent's): the citation-format check now held only by `tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example` (late in the gate, `tests-tile:2/4`) also runs in a fast lint (`scripts/handoff_lint.py`, the gate's `lean` phase and the clean close), sabotaged red before it is believed; the case goes into `docs/context-engine-feedback.md` with the cited example.

## Amendments

- **2026-12-07a (claude-code/claude-opus-5-5):** corrected: at 61 (+3) inserted "[-]" after "gate went red on a `TK"
