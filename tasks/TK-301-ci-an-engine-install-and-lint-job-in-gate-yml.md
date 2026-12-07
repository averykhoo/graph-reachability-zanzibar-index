---
type: Task
id: TK-301
title: 'CI: an engine-install-and-lint job in gate.yml, pinned to the engine ref'
brief: Own change, CI config only; pin the same engine ref CLAUDE.md names; sabotage it red first (DEC-14)
pri: NOW
state: closed
deps: []
source: session 2026-11-04a
created: 2026-11-04
moved: 2026-12-07b
updated: 2026-12-07b
status: deprecated
closed: 2026-12-07b
---

Add an engine-install-and-lint job to zanzibar's CI (`.github/workflows/gate.yml`), as its own change. Decided by the owner: DEC-14 (answering context-engine `ASK-30`, "30 ok").

Since the 2026-11-03 adoption (context-engine CE-167), `context-engine lint` checks this repo's records (tasks, decisions, ledger, the contract, the routes), but CI neither installs the engine nor runs it, so a red record is only caught by a local gate run.

- The job installs the engine into its own env, never this repo's (the contract's § Environment), pinned to the same ref `CLAUDE.md` § The record engine names (today `309641bd84837277ef9ddc7251b851a4e815dbe5`), then runs `python -m context_engine lint` from the repo root.
- One change of its own: a CI config change, kept off feature branches (`~/.claude/CLAUDE.md` § Git).
- Sabotage it (`CLAUDE.md` / contract: no guard is believed until seen red): corrupt a record on a scratch branch and watch the job fail for the right reason.

## Traps
- The pinned ref is written in two places once this lands (`CLAUDE.md` and gate.yml); an engine upgrade must move both, or a test should hold them equal.
- A Linux runner and this Windows machine can disagree (line endings, paths): run the job's steps on Linux before trusting a green local lint.

## Read first
- `.github/workflows/gate.yml`
- `CLAUDE.md` § The record engine
- `docs/framework/contract.md` § Gate

## Log

- 2026-11-20a (claude-code/claude-opus-5-5): rerank 2026-11-20a (stays LATER, near the top): the engine ref this body pins, 309641bd, is stale; CLAUDE.md now names 989982a953c47b849d1397e0d385602c477ed86c. Use the CLAUDE.md ref at pickup.
- 2026-12-05c (claude-code/claude-opus-5-5): PROVISIONAL coordinator call: no scratch-branch push. Prove "corrupted record fails engine lint" locally on a clean Linux clone in WSL running the job's commands. The CI half of that criterion stays OWED; row not closed as fully proven unless acceptance allows a local proof.
- 2026-12-05c (claude-code/claude-opus-5-5): LANDED: engine-lint job in gate.yml + tests/test_tk301_engine_ref_pin.py + docs/tk301-engine-lint-job-2026-12-07.md. Local Linux (docker py3.12) proof: clean clone lint rc=0; corrupted stamped DEC body rc=1 (G-D10). OWED: CI half (job green on master, red on a corrupted record in CI; python 3.13 runner), needs push. Row left OPEN (NOW) for that. Verifier PASS (verdict-301.md).
- 2026-12-05c (claude-code/claude-opus-5-5): CI half 1 DONE 2026-12-07: engine-lint job SUCCESS on pushed c03c0f2 (gate run 47695584224, job about 30 s). CI half 2 OWED: a red run on a corrupted record in CI needs a push of a deliberately broken branch, which the coordinator ruled out without the owner word (local docker proof rc=1 is in docs/tk301-engine-lint-job-2026-12-07.md). Next action: owner decides whether a scratch-branch push is allowed, or accepts the local proof.
- 2026-12-07b (claude-code/claude-opus-5-5): Owner, 2026-12-07, verbatim (one-off grant for the CI half): "yes you can push the broken branch, record the outcome somehow then remove the branch and keep only the record". Plan: a commit off origin/master with one word changed in a stamped decision body, pushed to a scratch branch, gate.yml dispatched on it (push triggers are master-only), engine-lint expected red on G-D10; outcome recorded in docs/tk301-engine-lint-job-2026-12-07.md; branch deleted.
- 2026-12-07b (claude-code/claude-opus-5-5): closed: both halves proven: engine-lint green on master (c03c0f2, 4aadbb5) and red on a corrupted stamped record in CI (run 47763867995, G-D10); record in docs/tk301-engine-lint-job-2026-12-07.md
  residual risk: none
