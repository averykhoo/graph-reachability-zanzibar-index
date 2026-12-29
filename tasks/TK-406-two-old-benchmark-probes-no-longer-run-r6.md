---
type: Task
id: TK-406
title: Two old benchmark probes no longer run (r6 instance-by-class, r6-write cascade)
brief: Repair or delete two probes broken before S10
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-29
moved: 2026-12-26a
updated: 2026-12-26a
---

Found by the independent check of cut-over step S10 (TK-372), 2026-12-29. Both fail the same way before S10.

- `benchmarks/probe_r6_instance_by_class.py`: ends in `ZeroDivisionError`.
- `benchmarks/profile_r6_write.py --target cascade`: `INSTRUMENT BROKEN: 0 cascade reconciles`.

Fix the probe or delete it if its question is settled.
