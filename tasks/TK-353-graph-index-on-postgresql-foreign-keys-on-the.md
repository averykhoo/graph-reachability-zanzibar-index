---
type: Task
id: TK-353
title: 'Graph index on PostgreSQL: foreign keys on the edge table have no index that serves them'
brief: 'PostgreSQL: each node deletion scans the edge table, 45 ms at 1.1 million edges'
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-25
moved: 2026-12-23a
updated: 2026-12-23a
---

On PostgreSQL, deleting one graph-index node makes the foreign keys from the edge table look up `subject_id` and `object_id`. Every edge index starts with the store id, so each lookup scans the edge table: 45 ms per deleted node at 1.1 million edges (RUN, 2026-12-25), and it grows with the table. After TK-349 step 3a it is 0.39 of the 0.55 s of undoing a security level change at 300 issues.

## Options
- An index that starts with each id: costs storage on every pair, both directions.
- A foreign key that includes the store id, so today's indexes serve it.
- Drop the foreign keys and let the invariant checker hold the rule.

## Traps
- An existing database keeps its old constraint: `create_all` does not change it. The upgrade needs written steps.
- SQLite does not enforce these keys unless asked, so only the PostgreSQL leg shows the effect.

## Read first
- `docs/tk349-changed-subjects-plan-2026-12-24.md` section 11 on branch `wt/glue3` (merged with TK-349); `src/zanzibar/graphindex/models.py::Edge`

## Log

- 2026-12-23a (claude-code/cloud): Study fast-profile, RUN: composite foreign keys (store_id, subject_id) and (store_id, object_id) to node (store_id, id) remove the scan with no index growth (230.3 to 230.9 MB, against 282.8 MB with two plain indexes); removing a new issue 4,481 to 1,252 ms at 1,000 issues on PostgreSQL. Needs one written upgrade step for 0.1.x stores (1.8 s for 3.6 million edges, tables locked).
- 2026-12-23a (claude-code/cloud): Built on wt/glue4 (80021ac), independent check PASS with 3 minor findings: no test pins the LOCK TABLE line of the upgrade SQL; the user page gives the wrong cause for a failed upgrade; ON DELETE CASCADE is caught on PostgreSQL only. Fix the first two before merge. Not run by the checker: all of tests/ on SQLite, conformance, Lean.
