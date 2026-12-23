---
type: Task
id: TK-341
title: 'SetEngine keeps a rolled-back write in memory: a retried add is lost, and a lost block ALLOWs after reopen'
pri: LATER
state: open
deps: []
source: session 2026-12-22a
created: 2026-12-23
moved: 2026-12-22a
updated: 2026-12-22a
---

SetEngine keeps a rolled-back write in memory: the retried write is lost.

Found by the TK-332 attack and fix agents (2026-12-23), by running a probe on the unchanged SetEngine. Not
re-run by the coordinator or an independent verifier.

- After `add` and `session.rollback()`, the engine's in-memory state still holds the tuple, so the retried `add`
  returns False and stores nothing. A rolled-back remove cannot be retried either.
- The security shape: a rolled-back BLOCK (a `but not` tuple) that is retried returns False. The live engine
  denies, but nothing is stored, so an engine reopened from the rows ALLOWS.
- Second finding, same probe: with `Session(autoflush=False)`, add then remove raises `UnmappedInstanceError`.

Reported for a SetEngine used directly. Whether `TupleSource` / `Store` can reach it is UNVERIFIED: check that first,
since it decides the priority. Probe and context: branch `tk332-bitmap-engine`,
`docs/evidence/tk332-333-agent-reports-2026-12-23.md` (report "fix") and
`docs/evidence/tk332-attack-2026-12-23/rb.py`.

## Traps
- none yet

## Read first
- `src/zanzibar/setengine/engine.py`, `src/zanzibar/store/source.py`

## Log

- 2026-12-22a (claude-code/claude-opus-5-6): Repro script: docs/evidence/tk332-attack-2026-12-23/setengine-rollback.py on branch tk332-bitmap-engine. Its log read by the coordinator: retried block -> False; live ok -> False, reopened ok -> True.
