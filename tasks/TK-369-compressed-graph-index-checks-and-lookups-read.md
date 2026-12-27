---
type: Task
id: TK-369
title: 'Compressed graph index: checks and lookups read the new tables'
brief: Row G5 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-366, TK-367]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Checks and lookups read the new tables.

Row G5 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`graphindex/core.py::reached_names`, `::ReachabilityIndex.check_reachable_by_id`, `::ReachabilityIndex.direct_edge_exists_by_id`, `::ReachabilityIndex.lookup_reachable`, `::ReachabilityIndex.lookup_reverse`, `::ReachabilityIndex._usersets_reaching`; `graphindex/wildcard.py::WildcardIndex._check_internal`, `::WildcardIndex._forward_names`, `::WildcardIndex._reverse_names`; `graphindex/processor.py::DeltaProcessor._direct_incoming`

## Acceptance
built stores: every question equal to oracle and set engine, both databases; one statement on pairs per check. Break: wrong piece tested; stars with exceptions left out; excluded people ignored. Stale ALLOW: exclusions dropped in "who can see Y"

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Started on wt/pairreads. The full-size Jira database for it is /var/tmp/tk367full/jira.sets (copy before writing).
- 2026-12-26a (claude-code/cloud): closed: checks and lookups answer from the compressed pair tables in a store built that way; the same answers as rows
  residual risk: RISK-32
