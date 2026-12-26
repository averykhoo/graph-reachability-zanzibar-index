---
type: Task
id: TK-359
title: 'Set engine: the first write stops building a graph of the whole store'
brief: Row S1 of docs/tk334-breakdown-2026-12-26.md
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

The set engine's first write stops building a graph of the whole store: keep only edges that can lie on a cycle, judged from the SCHEMA.

Row S1 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`setengine/engine.py::SetEngine._ensure_flow_graph`, `::SetEngine._derived_pairs`, `::SetEngine._apply_add`, `::SetEngine._apply_remove`

## Acceptance
cut graph against whole graph on random writes over every test schema, both kinds of wildcard bridge, remove then add. Break: leave out the `from` target shapes; leave out the bridges; cut on add but not on remove. No direct stale ALLOW: a missed cycle is accepted here and refused by the graph, and the engines part

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Built, 14605fd on wt/setwrite, not merged; independent check running. The cycle check keeps only edges the schema says can lie on a loop. First write on SQLite, busy machine: Jira at 0.1 19.0 s and +435 MB before, 0.9 ms after; Confluence at 0.1 13.1 s before, 5 ms after. Full size not run. One change of behaviour: a stored tuple the schema no longer admits does not raise at the first write (standalone SetEngine only).
- 2026-12-26a (claude-code/cloud): Independent check: PASS, no wrong accept or refusal against the old engine, the graph index and the bitmap admission. Three small notes are being closed on wt/setwrite before the merge.
- 2026-12-26a (claude-code/cloud): closed: TK-359: closed, merged as c40eb25
  residual risk: RISK-24
