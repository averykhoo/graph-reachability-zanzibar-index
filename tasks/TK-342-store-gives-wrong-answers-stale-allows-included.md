---
type: Task
id: TK-342
title: Store gives wrong answers, stale ALLOWs included, on a Session with autoflush=False
brief: live fail-open on a common Session setting; do after TK-341
pri: LATER
state: closed
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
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

- 2026-12-23a (claude-code/cloud): Fixed and merged into claude/zealous-cray-qr926i (a9f2e76) after an independent PASS at 086f894: 3,000 SQLite and 300 PostgreSQL histories against the oracle, 0 wrong (base about 1 in 3 and 1 in 6); identical SQL under autoflush=True. Mechanism: src/zanzibar/_autoflush.py::own_autoflush on every entry point that writes, builds or verifies. Accepted side effect, documented with its recovery (userdocs/how-to/errors.md): on an autoflush=False session those calls send the caller's own pending rows. RELEASED VERSIONS AFFECTED, run 2026-12-23: v0.1.1, v0.1.2 and v0.1.3 each 75/200 histories wrong, 5 of them stale ALLOW (docs/evidence/store-autoflush-off-2026-12-23.py run against each tag's src); older tags not run. REPAIR, run: 200 SQLite stores written by v0.1.3 on autoflush=False, opened with the new code: 30 final states wrong (1 ALLOW); after rebuild_index: 0. OWED: branch gate; a release decision by the owner.
- 2026-12-23a (claude-code/cloud): closed: Branch gate green on 435df2a (run 51268861340, 12 of 12 jobs, the PostgreSQL job included); master fast-forwarded to it 2026-12-23 on the owner word (DEC-44).
