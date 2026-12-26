---
type: Task
id: TK-359
title: 'Set engine: the first write stops building a graph of the whole store'
brief: Row S1 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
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
