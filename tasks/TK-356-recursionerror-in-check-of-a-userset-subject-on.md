---
type: Task
id: TK-356
title: RecursionError in check() of a userset subject on deep parent chains (graph index)
brief: A check whose subject is a group fails about 100 page levels down; a person is fine
pri: LATER
state: open
deps: [TK-369]
source: session 2026-12-23a
created: 2026-12-25
moved: 2026-12-23a
updated: 2026-12-26a
---

## What
- `check()` with a userset as the subject (`group:x#member`) raises `RecursionError` when the answer goes through about 100 levels of parent pages. A person's check at that depth is answered. An error, never a wrong answer. The read path does it, with both builders, so it is older than the streaming builder whose check found it. RUN by the builder's agent; not reproduced by a second one.
- To do: a directed test at 100 and 1,000 levels for check and lookups of a userset on both backends, then a loop in place of the recursion.

## Log

- 2026-12-23a (claude-code/cloud): Second fault on the same read path (independent checker, RUN; also with the incremental builder): a check of a userset subject takes exponential time on dense data cycles. can_view: (owner or can_view from parent) but not banned, every page parent of every other: 0.05 s at 5 pages, 0.26 s at 6, 1.6 s at 7, 12.0 s at 8. A small store can hang a reader, so fix both together (visit each key once).
