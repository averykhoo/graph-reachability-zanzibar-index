---
type: Task
id: TK-392
title: 'An untokened check can serve a stalled index from a held cursor row: a removed grant stays allowed'
brief: Store.cursor is only as fresh as the session's object; see whether TK-390 closes it
pri: LATER
state: closed
deps: [TK-390]
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Found by the independent check of TK-391, 2026-12-28 (RUN, both databases; older than that change).

Another instance removed a grant and its `catch_up` failed, so the index is stalled. A store whose session still holds
the old `IndexCursor` row answers `index_stalled` False and `check` True for the removed grant, until its next commit;
with `expire_on_commit=False` until `refresh()`. The docstring of `index_stalled` describes the window; the ALLOW is
still wrong. Reads with a token and the write path are fine: `advance_index` refreshes the cursor under the lock.

First step: see whether TK-390's question to the log before each index read already closes it for `sync=True`, then
decide for `sync=False`. Reproducer (scratch, not tracked): `i13/v/cursor.py`; port it into the test.

## Log

- 2026-12-26a (claude-code/cloud): closed: Built and checked: every freshness and stall decision reads the cursor as stored
  residual risk: none
