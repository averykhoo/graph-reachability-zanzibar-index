---
type: Task
id: TK-407
title: 'Graph index: closing a savepoint after a cascade in it can leave a stale answer'
brief: savepoint.close() undoes the cascade; a commit with no new cascade then leaves a stale ALLOW
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-30
moved: 2026-12-26a
updated: 2026-12-26a
---

Graph index: closing a savepoint after a cascade in it can leave a stale answer.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-26a (claude-code/cloud): Found by the verifier of TK-404 step 1 (RUN, SQLite), the same on 9df6d8a and with the step: ban a user; sp = session.begin_nested(); run_cascade(); sp.close(); session.commit() with no new cascade commits the old answer. close() undoes the savepoint, as rollback() does, but the cascade counts as run (cascade_mark). After sp.close(), a second run_cascade() was not the failing case. Next: find why cascade_mark does not give the debt back on close(), and add a test. Repro: the two sp.close() lines of p2.py in the verifier scripts, to be tracked with the step 1 evidence.
