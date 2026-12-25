---
type: Task
id: TK-356
title: RecursionError in check() of a userset subject on deep parent chains (graph index)
brief: A check whose subject is a group fails about 100 page levels down; a person is fine
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-25
moved: 2026-12-23a
updated: 2026-12-23a
---

## What
- `check()` with a userset as the subject (`group:x#member`) raises `RecursionError` when the answer goes through about 100 levels of parent pages. A person's check at that depth is answered. An error, never a wrong answer. The read path does it, with both builders, so it is older than the streaming builder whose check found it. RUN by the builder's agent; not reproduced by a second one.
- To do: a directed test at 100 and 1,000 levels for check and lookups of a userset on both backends, then a loop in place of the recursion.
