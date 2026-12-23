---
type: Task
id: TK-341
title: 'SetEngine keeps a rolled-back write in memory: a retried add is lost, and a lost block ALLOWs after reopen'
pri: NOW
state: closed
deps: []
source: session 2026-12-22a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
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
- 2026-12-23a (claude-code/cloud): Reachability settled first-hand: Store recovers (commit failure sync and async, KeyboardInterrupt); TupleSource fails open unless the caller refreshes, savepoint rollback included; SetEngine fails open. Fix 14bc365 on wt/tk341 (write journal). Independent verifier: 3,200 SQLite fuzz cases and the PostgreSQL runs clean, but two stale-ALLOW gaps: driver autocommit (a regression) and an undo that raises. Both sent back; not merged.
- 2026-12-23a (claude-code/cloud): Owner picked this as NOW, 2026-12-23 (chat, "okay" to "Shall I make TK-341 the NOW task?").
- 2026-12-23a (claude-code/cloud): Round two (88cf381) FAILED its independent check and is not merged: the new autocommit refusal misread psycopg2 (isolation_level None = unset) and refused a plain PostgreSQL engine; a failed undo kept a dead watermark; an interrupted undo skipped the other engines. Its state fuzz was clean (2,900 cases, SQLite and PostgreSQL). Round three, agent call, PROVISIONAL: after a failed undo the engine refuses until rebuild(), instead of rebuilding itself on the next read.
- 2026-12-23a (claude-code/cloud): Merged into claude/zealous-cray-qr926i after an independent PASS on the merged tree (round three; about 2,450 fuzz cases on SQLite and PostgreSQL, 1,134 ways of opening a store accepted exactly as on 6f98ca9, no regression) plus the verifier's one-line fix (6730f0f: a lost engine also drops its pending log row). Mechanism: src/zanzibar/setengine/write_journal.py; a failed undo makes the engine refuse (SetEngineStateLost) until rebuilt; real driver autocommit is refused by TupleSource. Declared limits: another engine that read uncommitted rows on the same session, and a pending row that is expunged, are not undone. Write cost not settled (noisy: +7 to 10% on round one). OWED: branch gate, fuzz and the PostgreSQL leg on the final tree, then close.
- 2026-12-23a (claude-code/cloud): Branch gate green on 4ad251e (run 51258151872, all 11 jobs): includes TK-341 and TK-332. Still owed: the PostgreSQL leg on the merged tree (wt/tk343 is moving it into the gate) and fuzz on master.
- 2026-12-23a (claude-code/cloud): closed: Branch gate green on 435df2a (run 51268861340, 12 of 12 jobs, the PostgreSQL job included); master fast-forwarded to it 2026-12-23 on the owner word (DEC-44).
