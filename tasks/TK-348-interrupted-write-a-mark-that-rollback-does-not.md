---
type: Task
id: TK-348
title: 'Interrupted write: a mark that rollback does not clear, in a window of a few bytecodes'
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
---

An interrupt in a window of a few bytecodes of the write mark leaves a session that refuses every later commit; found by the TK-344 verifier (RUN, stuck.py). Loud, never a wrong answer; 0 of 810 real interrupts hit it.

## What
- N1: src/zanzibar/_interrupt.py::run_owned, an interrupt between setting the mark and entering the `try` (or on entry to `_end` after success) leaves an `owned` mark that `session.rollback()` does not clear, although the message says it does. `run_marked` has the same gap for one commit. Fix: set the mark inside the `try` and end it in a `finally`-safe way.
- N2: after an interrupt in build_index / rebuild_index that falls back to `close()`, ANOTHER Store on that session raises on every call and `refresh()` does not help; SQLAlchemy can also refuse `close()`. Correct the comment that says close() works from every state.
- Workaround for both: a new session and a new Store.

## Log

- 2026-12-23a (claude-code/cloud): N3 (verifier, RUN; coordinator reproduced, spsrc_advice.py): SQLite, a savepoint that is the first statement of the transaction and an interrupt caught inside it: RELEASE stores the half before commit refuses, so a blocked user stays ALLOWED until a rebuild. Also in 0.1.3; disclosed in the 0.1.4 notes. Cause: the SQLite driver opens no transaction before SAVEPOINT. Candidate fix: refuse the savepoint release while a mark stands, or refuse or repair at the next write. This is a stale ALLOW: take it first. Also add tests for Store._settle on another object mark and complete starting True (2 of 12 sabotages stayed green).
