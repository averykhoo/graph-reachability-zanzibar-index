---
type: Task
id: TK-346
title: Store loses a retried write when the caller rolls back an outer transaction
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-26a
---

A `Store` on a `Session` bound to a `Connection` loses a retried write when the caller rolls back the connection's OUTER transaction: the retry is dropped as a duplicate, never stored, and a lost block ALLOWs after a reopen.

Found 2026-12-23 by the TK-344 author (RUN on 0.1.3 and 0.1.4, evidence in docs/evidence/tk344-upgrade-note-2026-12-23/). Older than TK-341; not a regression.

## What
- src/zanzibar/setengine/write_journal.py undoes in-memory writes when the SESSION's transaction ends uncommitted. Here the session's commit succeeds inside the caller's transaction, so the journal is dropped, and the later outer rollback reaches no session hook.
- Options: follow the connection's own rollback event; keep the journal until the outermost transaction ends; or refuse a session joined to an outside transaction. The SQLAlchemy test-suite recipe uses this shape, so refusing breaks users' tests.
- Pin it live against reopened, on SQLite and PostgreSQL, both join modes, and a plain TupleSource and SetEngine too.

## Until then
- The 0.1.4 CHANGELOG discloses it.

## Log

- 2026-12-26a (claude-code/cloud): 8ea6669: TK-346: filed, retry lost after an outer rollback
