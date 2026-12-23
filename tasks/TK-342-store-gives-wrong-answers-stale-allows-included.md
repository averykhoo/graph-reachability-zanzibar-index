---
type: Task
id: TK-342
title: Store gives wrong answers, stale ALLOWs included, on a Session with autoflush=False
brief: live fail-open on a common Session setting; do after TK-341
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
---

Store gives wrong answers, stale ALLOWs included, on a Session with autoflush=False.

`Session(engine, autoflush=False)` is a common application setting. On it a `Store` whose every write is committed answers wrongly from the graph index, while the set engine is right. First-hand (coordinator, 2026-12-23, `docs/evidence/store-autoflush-off-2026-12-23.py`, code of 6f98ca9 plus the TK-325 benchmark merge, SQLite, 200 seeds of up to 5 writes against `tests/oracle.py`):

- autoflush=True: 0/200 bad.
- autoflush=False: 75/200 bad (70 wrong deny, 5 stale ALLOW), the same with sync=True and with sync=False plus `catch_up`.
- Shortest: `add user:* v` on a fresh store denies `ok` to user a. Shortest stale ALLOW: `add b v`, `add * v`, `add * b`, then `ok` (v but not b) ALLOWs a.

Cause: REASONED, not traced: the index write path reads back rows it has only staged (`session.add`), relying on autoflush. Nothing in src/ or userdocs mentions the setting. Found by the TK-341 verifier; older than TK-341.

Direction (PROVISIONAL, agent call): make the answer independent of the caller's setting where the index and store own the work (their public write, apply, build and verify entry points), rather than refuse the setting; a refusal is the fallback if some entry point cannot be covered. Then a parity leg with autoflush=False, so a new unflushed read is caught.

## Traps
- `TupleSource`, `SetEngine`, `WildcardIndex` + `DeltaProcessor` and `build_index` / `rebuild_index` are public too: census them all, on PostgreSQL as well.
- Touches the files of TK-341: do it after that merges.

## Read first
- docs/evidence/store-autoflush-off-2026-12-23.py; src/zanzibar/store/_store.py; src/zanzibar/graphindex/core.py

## Log
