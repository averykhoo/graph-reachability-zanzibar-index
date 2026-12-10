---
type: Task
id: TK-317
title: Randomized multi-replica revoke -> tokened-read test (SQLite + PG leg)
pri: NEXT
state: closed
deps: []
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-10a
updated: 2026-12-10a
status: deprecated
closed: 2026-12-10a
---

Randomized multi-replica revoke -> tokened-read test, SQLite + PG leg (size M).

## What
A randomized test: several replicas/readers over one store, random writes incl. revokes, each tokened read must reflect the revoke (never a stale ALLOW). SQLite leg always; PostgreSQL leg via scripts/pg_local.sh with ZANZIBAR_TEST_DSN and ZANZIBAR_PG_REQUIRED=1 so a missing DSN is a hard error. Nearest existing: tests/test_connectedstore_concurrency.py::test_reader_session_sees_consistent_snapshots.

## Why
Scalability/HA correctness with no randomized coverage today (triage item 20). Test-side answer to the TLA+ ask (TK-261 stays SOMEDAY; cross-link).

## Acceptance
- Passes on SQLite in the gate; PG leg run first-hand and the run recorded (the PG leg is easy to think you ran).
- Sabotage: remove the catch-up-under-lock, watch it red; literal output recorded.

## Deps
None.

## Read first
docs/atlassian-integration-plan-2026-12-03.md §3 row J; docs/atlassian-integration-triage-2026-12-03.md item 20; docs/gate-runbook.md (PG leg).

## Traps
- Use one Session per thread; never share.

## Log

- 2026-12-10a (claude-code/claude-opus-5-5): closed: New tests/test_tk317_multi_replica_revoke.py: randomized multi-replica revoke -> tokened read, SQLite + PG leg; doc docs/tk317-multi-replica-revoke-2026-12-10.md. Commit 43b3cff; gate green 29c9922.
  residual risk: none
