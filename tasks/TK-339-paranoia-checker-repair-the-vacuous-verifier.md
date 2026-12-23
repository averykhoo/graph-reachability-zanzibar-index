---
type: Task
id: TK-339
title: 'Paranoia checker: repair the vacuous verifier pin, pin the self-pair trap, verify flips that have no outbox row'
brief: 'Checker hardening only: emission stays on; TK-233/234/238 stay measure-first'
pri: LATER
state: closed
deps: []
source: session 2026-12-22a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
---

Paranoia checker: repair the vacuous verifier pin, pin the self-pair trap, and stop trusting the outbox as the only worklist.

Owner, 2026-12-23, verbatim (in chat): "Please help fix the things you said need fixing"

Reading (agent's): the checker weaknesses reported from docs/r6-triple-plan-2026-12-22.md, fixed now because none of them depends on the speed measurements that TK-233, TK-234 and TK-238 wait for. Scope is the plan's step 2 and step 4 plus its test T3:

1. `tests/test_outbox.py::test_paranoia_runs_delta_verifier_per_commit` fails on I10, never on the delta verifier. Repair it (T1, S1).
2. No test covers a closure row from a node to itself with no cycle. Pin it against today's verifier (T3, S2).
3. The full-tier verifier takes its worklist from the outbox alone, so a closure change with no outbox row is never checked. Record changed `Edge` rows from the flush hook, cover bulk writes, and fail a boolean-schema flip that has no outbox row (sections 3.2 and 3.3; T5-T9, T17).

Out of scope: gating emission (TK-238), I10 scoping (TK-233), one BFS per source (TK-234).

## Traps

- Emission stays always on here; tests that need it off stub `_flush_outbox`.
- A rolled-back flip must not fail the next commit, and a savepoint release must not empty the worklist.
- `verify_outbox_deltas` must return early only when both worklists are empty.

## Read first

- docs/r6-triple-plan-2026-12-22.md sections 1, 3.2, 3.3, 4.1, 4.2
- docs/sabotage-procedure.md

## Log

- 2026-12-22a (claude-code/claude-opus-5-6): Part A (tests only) built and independently verified: test_outbox.py::test_paranoia_runs_delta_verifier_per_commit now fails in the delta verifier (S1: the old form stayed green with the verifier call deleted), and ::test_self_pair_is_reachable_only_through_a_cycle pins the self-pair trap (S2: only it goes red). Part B (the checker worklist) is being built in a worktree. Full gate owed.
- 2026-12-22a (claude-code/claude-opus-5-6): Part B (the checker) built and verified in three rounds: ParanoiaGuard feeds the full-tier verifier from Edge flushes and Core Edge writes, not the outbox alone, and a boolean-schema flip with no outbox row fails the commit. Tests: tests/test_tk339_paranoia_worklist.py. Plan corrections are dated at the top of docs/r6-triple-plan-2026-12-22.md. Owed: full gate, fuzz sweep and PostgreSQL leg at integration; a separate task for the pre-existing false alarm when a residue guard is raised to full after rebuild_index (wm never advances at residue).
- 2026-12-22a (claude-code/claude-opus-5-6): Code done and fast-checked; owed: the full gate, the fuzz sweep and the PostgreSQL leg.
- 2026-12-23a (claude-code/cloud): closed: Landed b11c4e1 and ca6c8c5, pushed to master 2026-12-23. gate 51218709474, fuzz 51218709510, canary 51218709466, docs 51218709493 all success on master at 6f98ca9 (Linux CI; no local gate on that commit). PostgreSQL 16 leg on 6f98ca9: 7 server-backed modules, 73 passed, 3 skipped (budget 3), 0 failed. TK-340 holds the raised-guard false alarm.
