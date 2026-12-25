---
type: Task
id: TK-355
title: 'Lookups under constant commits: the last attempt is not verified'
brief: After three interrupted attempts a graph-index lookup returns an answer that can mix two moments
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-25
moved: 2026-12-23a
updated: 2026-12-23a
---

## What
- `lookup` / `lookup_reverse` on the graph index read the database in several statements. The TK-349 speedup checks before and after that nothing was committed in between and starts again, three times at most; the third answer is returned unverified. If a commit lands during all three attempts it can mix two moments and list someone who had access at neither: a stale ALLOW. The code before the speedup had this whenever one lookup was hit once. Checker's figures (RUN): SQLite 1 in 574, PostgreSQL 11 in 324, with a commit forced into every attempt.
- A read-only REPEATABLE READ snapshot on PostgreSQL would close it. CLAUDE.md allows only READ COMMITTED, so the owner has to see the wording of that exception first.
- Other way out: raise a retryable error after the last attempt; a busy site would then see lookups fail.
