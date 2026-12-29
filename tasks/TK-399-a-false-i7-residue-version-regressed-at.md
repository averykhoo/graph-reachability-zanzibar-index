---
type: Task
id: TK-399
title: A false I7 (residue version regressed) at fixpoint paranoia when catch_up applies several writes
brief: SQLite, also on 3ed2e96; a refusal, not a wrong answer; likely a reused residue row id
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
---

A false I7 (residue version regressed) at fixpoint paranoia when catch_up applies several writes.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-26a (claude-code/cloud): Seen again by a fuzz on base and on f34fdba alike: four seeds stop with I7 residue version regressed, likely a residue row id used again by SQLite in one transaction (READ, not proven). It refuses a valid commit at paranoia full or fixpoint only.
