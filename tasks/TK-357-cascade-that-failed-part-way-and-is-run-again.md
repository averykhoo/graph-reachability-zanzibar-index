---
type: Task
id: TK-357
title: Cascade that failed part way and is run again commits a stale ALLOW (lower-layer API)
brief: 'Blocks TK-344: in every published 0.1.x; a caller must roll back'
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

A `DeltaProcessor.run_cascade` that fails part way with an ordinary exception (the fan-out cap, for example), is caught, run again and committed, leaves a stale ALLOW. A public, documented route of the lower layer; `Store` is not affected.

Found 2026-12-26 by the checker of the TK-349 debts (random harness, seed 90002), adjudicated by a second agent (RUN, SQLite): also in aa487bf, 706bcea and the published 0.1.0 and 0.1.3.

## What
- Cause: a change to a residue only writes no outbox row. Its dependents are known only from `DeltaProcessor._bumped`, which `_fan_out_bumped` empties before they are reconciled. An exception there loses them; the second cascade finds the lower key unchanged and never schedules them.
- `advance_index` called again without a rollback does it too, when the failing log row is an add.
- `userdocs/how-to/backends-direct.md`, `userdocs/reference/exceptions.md` and the `CascadeNotRun` message tell the caller to run the cascade again; `_interrupt.py` says roll back.

## Decision (agent's call, PROVISIONAL)
- Refuse, do not repair: a cascade that raised marks the session, and commits and further writes raise `InterruptedWrite` until the rollback (a savepoint rollback counts). Restoring `_bumped` was rejected: it misses a new processor, a new process and parked recursive groups.
- `InterruptedWrite` is reused, with wider wording: no new public name.
- The direct entry points `reconcile`, `reconcile_subjects` and `backfill` get the same mark if they can lose dependents the same way.

## Traps
- A legal refusal inside `Store` must stay retryable: it rolls back itself.

## Read first
- docs/tk347-interrupted-write-2026-12-23.md; `src/zanzibar/_interrupt.py`

## Log

- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "357 - doesn't a cancelled transaction rollback fully? Shouldn't this mean that nothing is lost, then a retry will correctly remove it? I have probably zero users so just put it in the changelog". So: no separate notice for 0.1.x users, the changelog entry of 0.1.4 is enough. A rollback and retry is indeed right; the fault needs a caller that catches the error and does NOT roll back.
- 2026-12-26a (claude-code/cloud): Repair 72dd6c0 checked by a third agent: PASS. No wrong answer in about 8,000 random histories on both databases with fresh seeds; with the fix switched off the same fuzz finds stale ALLOWs. Six test gaps found; their tests go in with the joined branch wt/glue (TK-349). Merged into the work branch now.
- 2026-12-26a (claude-code/cloud): closed: Refusal built and merged (5b56767), checked twice, gate green on GitHub (run 51946516365, 16 of 16 jobs)
  residual risk: RISK-21
