---
type: Task
id: TK-393
title: 'A lookup that keeps losing to writers: read it on a pinned snapshot instead of holding the writers off'
brief: After TK-380 such a lookup takes a share lock on the store row; snapshot_read would hold nobody off
pri: LATER
state: open
deps: [TK-380]
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
---

From DEC-47 point 8. After three discarded tries a lookup on PostgreSQL holds index writers off for one read, seconds for the largest groups on full Jira. Try the same read through store/source.py::snapshot_read (a second connection, REPEATABLE READ, read only), and run the starvation case: many slow lookups against a steady writer. Keep the lock where no second connection exists.
