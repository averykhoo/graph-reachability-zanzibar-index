---
type: Task
id: TK-410
title: 'Graph index: open a store without loading the set engine'
brief: Saves about 4 GB of memory when opening a full-size graph index store
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-31
moved: 2026-12-26a
updated: 2026-12-26a
---

Opening a `Store` on the graph index also loads the set engine from every stored tuple. On the full-size sites that is
4.49 GB (Jira) and 4.08 GB (Confluence 5%) of memory, although the graph index itself answers from the database
(measured, `docs/evidence/m2-graph-trials-2026-12-29/`).

Find out what still needs the set engine on a graph-index store (write admission, the fallback of `check` while the
index is stalled, `catch_up_evaluator`), and whether it can be loaded only when one of those is first used.
The fallback must stay correct: a store that has not loaded it may refuse or load, never answer from an empty engine.

Related, for the final run (TK-334): repeat the graph-index cells once with a larger SQLite page cache. The runs so far
used the 2 MB default.
