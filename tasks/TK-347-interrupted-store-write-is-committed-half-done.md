---
type: Task
id: TK-347
title: 'Interrupted Store write is committed half done by the next call: stale ALLOW'
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-26a
---

A `Store` write or `catch_up()` cut off by an exception that is not an `Exception` (Ctrl-C, SystemExit, a timeout signal) stays half done in the session; the next call commits it, and a blocked user is ALLOWED, after a reopen too.

Found 2026-12-23 by the TK-344 verifier; confirmed by the coordinator (RUN, 0.1.3 and the 0.1.4 candidate 02489e0): "bob" viewer, a block interrupted inside DeltaProcessor.run_cascade, retried without `session.rollback()`: the retry returns a token, the tuple is stored, lag 0, the set engine denies, the graph index ALLOWS, live and reopened. `rebuild_index` repairs it. The verifier's 150 real signals on the candidate: 11 silent cases.

## What
- Cause: src/zanzibar/store/_store.py handles `except Exception` only, so an interrupt skips the rollback and the staged half stays pending.
- Fix at every Store entry point that stages rows, and in build_index / rebuild_index / adopt: an interrupted call never leaves work that a later call can commit. Cover an interrupt that lands inside the recovery itself.
- Decide and document what TupleSource, SetEngine and the graph index classes do, whose transaction is the caller's.
- Real-signal test plus an exhaustive one (interrupt at every statement of a write), live against reopened against the oracle, SQLite and PostgreSQL, sync and async.

Blocks TK-344 (0.1.4).

## Log

- 2026-12-23a (claude-code/cloud): Fixed on wt/tk347 (27b0358), merged: the session is marked before the first staged row and commits are refused while the mark stands. Author RUN: 19,060 interrupted SQLite runs over 13,663 boundaries, 0 inconsistent; every boundary on PostgreSQL; 28 mutants red. Coordinator RUN after the merge: norollback, sigint (150 signals, 0 wrong), nr2 and nr3_stored agree. Not covered: raw Connection commits, outer transactions (TK-346), a SetEngine interrupted inside the caller own commit (documented), BitmapEngine has no mark (roaring plan). Independent check and gate running.
- 2026-12-26a (claude-code/cloud): 5884cdb: TK-347: interrupted Store write committed half done, filed with repros; holds TK-344
- 2026-12-26a (claude-code/cloud): b829472: TK-347: evidence and state after the merge
