---
type: Task
id: TK-403
title: 'Graph index: a grant of a big project takes over an hour on full Jira (about 63 million pairs)'
brief: Write whole blocks as sets instead of pair by pair; large and risky, needs a design first
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Graph index: a grant of a big project takes over an hour on full Jira (about 63 million pairs).

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-26a (claude-code/cloud): Measured in docs/tk402-tk403-wide-write-memory-and-time-2026-12-28.md: 4.8 / 8.3 / 15.1 / 27.7 million pairs at 0.05 / 0.1 / 0.2 / 0.4, 212 to 1,769 s of CPU, linear in the pairs; about 63 million and 70 minutes at full size by extrapolation. For the final benchmark the cap of one call is raised for this write (made once).
- 2026-12-26a (claude-code/cloud): Measured on full Jira: insert of a big group grant (278 members, 85344 tickets) 4190 s, beside other work; the estimate was about 70 minutes.
- 2026-12-26a (claude-code/cloud): Full Jira, delete of the same grant: 6160 s, 917988 statements (insert 361671); cause of the difference not looked into. Owner asked on 2026-12-29 why it takes 1-2 hours and whether lookups could say what to change and the result be written in one shot. That is this task: evaluate each block with set operations, write each compressed row once, and one outbox entry per block instead of one per pair. Plan: a small measured design after S10 (one form left), before the final benchmark; then decide whether to build it first.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-29, on one outbox entry per block: "i'm not sure we can guarantee a single tuple change is always {set of entites} are now able to {relation} on {some other set of entities} since there are a lot of possible relations and this graph is more or less turing complete, so maybe we should shelve the outbox idea for now? opinion from fable?" Asked one fable subagent; nothing is built until its answer is back with the owner.
- 2026-12-26a (claude-code/cloud): The outbox format change is SHELVED (owner leaned to it; the fable opinion agrees; docs/tk403-outbox-format-opinion-2026-12-29.md). TK-403 keeps one outbox row per pair, written from the sets: about 3 us a row, 3 to 4 minutes and 6 GB at 63 million pairs. Those rows are also what the tests compare. If rows are the bound after it is built: a SNAPSHOT-style marker for a wide write first. Next: the small measured design after S10.
- 2026-12-26a (claude-code/cloud): Owner agreed on 2026-12-29: the outbox stays as it is while this is built and checked, and goes off by default after it (own task).
- 2026-12-26a (claude-code/cloud): Full size, both cells: Jira 4190 s in, 6160 s out; Confluence 5% 1157 s in, 1272 s out. The outbox is 11.0 of the 11.0 GB the Jira database grew by. Not explained: removal sends 2.5 times the statements on Jira.
- 2026-12-26a (claude-code/cloud): Small writes got slower with sets by default (verifier, first-hand, about 7,000 to 11,000 nodes, median of single Store calls, rows to sets): plain grant SQLite 7.5 to 9.5 ms, PostgreSQL 16.7 to 19.4; boolean, user leaves a group SQLite 34.0 to 57.2 ms, PostgreSQL 61.5 to 136.8 (46 to 80 statements). The design must bring the statement count of a SMALL write down too, not only the time of a wide one.
- 2026-12-26a (claude-code/cloud): Design and prototype are in: docs/tk403-bulk-write-design-2026-12-30.md, evidence in docs/evidence/tk403-bulk-write-2026-12-30/. RUN on reduced sites: the set write makes the wide Jira write 2.0 to 2.4 times faster and the Confluence space grant 1.7 times; state and outbox equal on every case compared. REASONED full size: Jira about 1,700 s in and 2,500 s out, Confluence space about 650 and 700 s. That misses the owner wish (20 minutes is still quite a lot, 2026-12-29) and the coordinator estimate of one to three minutes, which was wrong. DECIDED (coordinator, provisional): build steps 1 and 2 now (bound Overlay.alike per piece; create the derived nodes of a piece in one call). The set write (steps 3 and 4) is decided after TK-404, from a run of prototype plus outbox off together. Next action: a builder for steps 1 and 2, then an independent verifier.
- 2026-12-26a (claude-code/cloud): Steps 1 and 2 are merged (c8cd2d0, 1f40011). Independent verifier: merge, no difference against 7ca35e7 in state, outbox, oracle answers or invariants on SQLite and PostgreSQL, cuts and retries included. RUN at 0.2: restricting a page 33,519 to 6,407 statements and 62.9 to 54.4 CPU s; undoing it 82,150 to 14,215 and 81.2 to 66.6; Jira group removal 105,206 to 78,784 statements, CPU within noise; Jira grant unchanged. Evidence: docs/evidence/tk403-steps-1-2-2026-12-30/. The fall-off with many keys (square growth) is gone. Next action: TK-404 step 1 (being built), then measure with the log off and decide the set write.
- 2026-12-26a (claude-code/cloud): Steps 1 and 2: the gate run of 9df6d8a is green in every job (2026-12-30).
- 2026-12-26a (claude-code/cloud): The change log is gone (DEC-50), so void here: one log row per pair (3 to 4 minutes, 6 GB) and "checked against the log rows". The comparison is stored pairs, and the changes kept in memory (tests/changes.py). Being timed again without the log: TK-404 step 5.
- 2026-12-26a (claude-code/cloud): DECIDED (PROVISIONAL, agent call): the set write (step 4 of the design) is NOT built now. Measured without the log (docs/evidence/tk404-step-5-2026-12-31/README.md): on Confluence raising overlay.PAIRS_IN_MEMORY to 200,000 gives what the prototype gives; on Jira the prototype is about 2 times faster on the grant and 1.2 times on the removal, for about 2 GB extra memory (over the 1 GB bound) and a second write path of about 500 lines where a mistake is a stale ALLOW. The prototype is kept as prototype.patch beside the evidence. NEXT: (1) raise PAIRS_IN_MEMORY to 200,000 with its tests run on both databases; (2) measure two small steps: one node-count update per node (Overlay.set_node), operand nodes read as columns instead of ORM objects (blocks._read).
- 2026-12-26a (claude-code/cloud): Two small speedups measured (branch wt/tk403fast, evidence there under docs/evidence/tk403-small-speedups-2026-12-31/). Kept: set_node writes the counts straight into the node object, about 7% off a wide Confluence write, inside the noise on Jira. Left out (agent call, PROVISIONAL): reading operand nodes as columns, no time gain and about 3% less memory on an insert. An independent check of the kept one runs before the merge; it relies on SQLAlchemy internals.
- 2026-12-26a (claude-code/cloud): Correction to the last entry, after the independent check: the set_node change is NOT merged either (agent call, PROVISIONAL). Its saving is real (about 7%), but a later SQLAlchemy could make it store wrong counts with no error; the safe variant saves under the 5% bar. Patches of all three are beside the evidence: docs/evidence/tk403-small-speedups-2026-12-31/README.md.
- 2026-12-26a (claude-code/cloud): closed: Steps 1 and 2, the larger memory bound and the removed change log are in; the set write and two small speedups were measured and left out, their patches kept as evidence.
  residual risk: RISK-52
