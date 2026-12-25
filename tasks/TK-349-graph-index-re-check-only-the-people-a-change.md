---
type: Task
id: TK-349
title: 'Graph index: re-check only the people a change touched, not everyone on each object'
brief: A missed subject is a stale ALLOW; the Lean model moves with it
pri: NEXT
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-24
moved: 2026-12-23a
updated: 2026-12-23a
---

A wide team change re-derives every person on every affected object, though only one person changed. Tell dependents WHO changed.

Reopens lead A10 (TK-26, closed only for lack of a measurement). The measurement, RUN 2026-12-24, docs/graph-columnar-2026-12-24.md sections 3 and 6: the widest team add (1,000 people, 200 issues) issued 616,081 statements; 606,853 are single closure reads, of which 882 concern the person who joined. 185,117 reconcile calls, about 187 answers really change. Such a change took 719 s on SQLite and 1,188 s on PostgreSQL at 1,000 issues (benchmarks/results/tk335-report.txt).

## Scope
- `src/zanzibar/graphindex/processor.py::DeltaProcessor._fan_out` and `_run_cascade`: carry `(key, changed subjects or None)`; None stays a whole-object reconcile.
- Dependents through a `from` count too: 92 of the 185 keys there. TK-26's sketch covered only the same object.
- Does NOT help a new issue (8 to 27 s), where about 1,000 people really change.

## Traps
- Changes the modelled algorithm: Lean and formal/CORRESPONDENCE.md move with it.
- Star, userset and wildcard changes must stay whole-object. A missed subject is a stale ALLOW: sabotage by dropping one dependent.

## Read first
- docs/graph-columnar-2026-12-24.md; TK-26; docs/perf-round6-audit-2026-08.md

## Log

- 2026-12-23a (claude-code/cloud): READ 2026-12-24 (src/zanzibar/graphindex/processor.py): the changed subject is already on the outbox row. `_map_deltas_to_keys` keeps it for a derived rule's own leaf (`subject(key, s)`) but runs `_fan_out`, `tupleset_feeders` and `target_feeders` once per object with `full`, dropping it. Only `_store_residue` bumps carry no subject; a neg/upos bump can be named by diffing old and new sets, a `stars` change cannot (stays full). Shape to design (REASONED, owner 2026-12-24: "Right so we need a smarter way to glue the sub graphs at the boolean edges?"): the boundary passes (object, SET of changed subjects, or everyone), and a rule re-evaluates only that set. Step 1 names subjects, reusing `reconcile_subject`. Step 2 evaluates the set at once with and / or / and-not, which is what could also help a new issue (about 1,000 real changes). Stars, userset grants and GC'd subjects stay full.
- 2026-12-23a (claude-code/cloud): OWNER 2026-12-24: "Do help implement the smarter glue between subgraphs in the graph index and also let us look into using a columnar store to make it smaller" (typed "let's"). So this starts now, on branch wt/glue: design and design check, step 1 (pass the set of changed subjects across every boolean joint), step 2 (evaluate that set at once), then Lean, each built and checked by different agents. It joins 0.1.4 only if all of that, the gate and a fuzz sweep are green.
- 2026-12-23a (claude-code/cloud): Steps 1 and 2 built on wt/glue; step 1 checked, step 2 in its second check; not merged. Step 3 measured before building (plan section 11, commit 229a5d9 on wt/glue3): CPU seconds, one 300-issue world, SQLite, before / steps 1+2 / with step 3 as a prototype: widest team join 255 / 3.9 / 0.23, new issue 12.3 / 6.0 / 0.34, level change 2.5 / 1.2 / 0.09; PostgreSQL 459 / 6.5 / 0.56, 16.5 / 10.7 / 1.0, 4.8 / 2.2 / 0.15. Order decided: 3a (batch per object), step 4 (recursive component), 3b (batch per round). Next: check of 3a.
- 2026-12-23a (claude-code/cloud): Owner, 2026-12-25, verbatim: "Okay seems like we should prioritize optimizing the glue between the subgraphs, you can work with fable subagents or use ultracode to explore how to get it as fast as possible with as little compute as possible, and if we can avoid the thing where we cut the busiest nodes out that leaves out graph in a more pure state which I prefer, or limit it to max a handful of such semi-wildcsrd nodes". So: the glue comes first; zero cut hub nodes is the default, at most a handful and only with numbers. Exploration started (profile, smaller compiled graph, algorithm design by one fable agent, one decided plan, prototype, independent check); its plan will be docs/tk349-fastest-glue-plan-2026-12-25.md on wt/fastglue. The build of step 3a goes on beside it.
- 2026-12-23a (claude-code/cloud): Agent fast-algorithm: solving the recursive page tree in dependency order takes a page move from 17,552 to 64 statements (40 pages, SQLite), no cut nodes. docs/evidence/full-size-studies-2026-12-25/fast-algorithm/report.md. Not independently checked. Next: the plan on wt/fastglue decides.
- 2026-12-23a (claude-code/cloud): Steps 1 and 2 with their Lean model: independent recheck PASS on wt/glue (0 holes, 787 audits, conf-tiles 1 to 5 green). PROVISIONAL, coordinator: the edge-copy ledger formal/conformance/derived_arm_multiplicity.json was regenerated on purpose, since the model now skips unchanged people and holds one copy as Python does; 21 values, Lean side only. LEFT before merge: FINAL_REVIEW counts and floors on the merged tree, one more witness for pooled exceptions. Next: step 3a on wt/glue3.
- 2026-12-23a (claude-code/cloud): Step 3a (one write batch per object) BUILT on wt/glue3 at 13ac403, independent check running. RUN by its builder: new issue 31,381 to 464 statements, level change 6,148 to 248, widest team join 16,062 to 11,409 (3b takes that one). Not merged. Next: that check, then step 4.
- 2026-12-23a (claude-code/cloud): Third glue study (fast-profile, RUN by it, not independently checked): after 3a+3b most cost is re-reading the same rows through the ORM. Holding one write in memory and sending it once is 3x to 13x less CPU on SQLite and 3x to 12x on PostgreSQL, same rows, no hub cut; it may replace 3b. docs/evidence/full-size-studies-2026-12-25/fast-profile/report.md. Next: the plan on wt/fastglue decides (fable, running), then prototype and check.
- 2026-12-23a (claude-code/cloud): PLAN DECIDED (fable, PROVISIONAL): docs/tk349-fastest-glue-plan-2026-12-25.md on wt/fastglue. Zero cut hubs. Order now: 1 composite foreign keys (TK-353); 2 recursive component in dependency order; 3 one write in memory behind the storage seam, REPLACES 3b; 4 the named step on 2; 5 operands by reference, replaces TK-351. 3a stays. Prototype of 3 and 4 running on wt/fastglue; 1 and 2 being built on wt/glue4 from wt/glue3. The old clear-and-rebuild step 4 on wt/glue3 is dropped before it is built.
- 2026-12-23a (claude-code/cloud): Owner, 2026-12-25, verbatim: "I thought each update was a process of pulling unknown info, updating state locally, then pushing the new state to the db? You can pass anything that helps down to subgraphs, see if you can push the optimizations further, iirc my original idea was solve each subgraph and pass all changes down then it can should be pretty optimal?" READ: one transaction yes, but processor.py::DeltaProcessor._run_cascade flushes after every round and learns what changed by reading the outbox back, and nodes are flushed one by one. Plan step 3 is his picture. A fable study of ONE visit per subgraph with the whole change set passed down is running (scratch notes/one-pass).
- 2026-12-23a (claude-code/cloud): One-pass study (fable) filed: docs/evidence/full-size-studies-2026-12-25/one-pass/report.md. PROVISIONAL: take A (the seam speaks people x objects blocks), B (one evaluation per relation and change, not per object; expected widest join 65 to 28 ms, 224 to 95 at 1,000 issues, arithmetic), C (refuse undeclared reads). Keep the rounds: under 5% CPU to gain once B exists, for about 10,000 lines of proof. Kill B on any difference from the oracle, or a widest join above 150 ms at 1,000 issues. Next: prototype B on the seam prototype once that is checked.
- 2026-12-23a (claude-code/cloud): Fastest-glue prototype of plan steps 1 to 5 (4a2e106 on wt/fastglue): independent check FAIL, 5 major, 0 wrong answers in over 837,000 oracle facts; speed and statement counts reproduced. Findings: ungrant of a group reads every object naming it; fan-out limit checked only after the whole rectangle is read; path-count limit not enforced across a batch; buffer bound is not a bound within one batch; step 5 (operands by reference) makes who-can-see lookups send 32 to 39 percent more statements. fast-fix is running. Step 5 is not decided until that lookup cost is removed. Step 3a (13ac403): check still running, but its notes already hold a confirmed defect: a savepoint rolled back after a batch, with Node objects still held, leaves stale counts, and a later write can delete a node under live edges. 3a must not merge before that is fixed.
