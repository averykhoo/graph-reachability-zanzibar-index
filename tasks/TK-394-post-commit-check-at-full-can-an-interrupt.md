---
type: Task
id: TK-394
title: 'Post-commit check at full: can an interrupt leave a pooled connection at REPEATABLE READ'
brief: _read_one_state sets the level in the way snapshot_read avoids on purpose
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

From the ruling of 2026-12-28 (REASONED, not run). graphindex/invariants.py::_read_one_state sets its level with execution_options(isolation_level=...). The comment in store/source.py::snapshot_read says that form can leave the pooled connection at REPEATABLE READ after an interrupt, so its next user reads an old state: a stale ALLOW. Only paranoia full and fixpoint on PostgreSQL. Plant an interrupt at that point and look at the next user of the connection; if it is so, send SET TRANSACTION as snapshot_read does.

## Log

- 2026-12-26a (claude-code/cloud): closed: An interrupted check after a commit no longer leaves the connection at a changed isolation level
  residual risk: RISK-47
