---
type: Task
id: TK-365
title: 'Graph index: one function that reads all stored pairs'
brief: Row G2 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

One function that reads all stored pairs; checkers, conformance and tests use it.

Row G2 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files

NEW `graphindex/pairstore.py`; `graphindex/invariants.py::_load`, `::verify_outbox_deltas`, `::check_i14_delta`; `formal/conformance/extractor.py::extract_sql_state`; the test modules that read pairs directly

## Acceptance
nothing changes; same test counts. Break: it drops one pair; it returns none. Stale ALLOW: a checker blind to a pair that should be gone

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Being built (session 2026-12-26a), wt/pairstore.
- 2026-12-26a (claude-code/cloud): closed: One reader for the pairs in the audits, merged
  residual risk: RISK-23
