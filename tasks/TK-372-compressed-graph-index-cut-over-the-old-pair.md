---
type: Task
id: TK-372
title: 'Compressed graph index: cut over, the old pair table goes'
brief: Row G9 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-369, TK-370, TK-371, TK-382, TK-356, TK-388, TK-390]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Cut over: the new form is the only one; the old pair table, its class and its row-only tests go.

Row G9 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`graphindex/models.py::Edge`, `graphindex/core.py::_ROW_CLASSES`, `graphindex/bulk_build.py::PairRows`; `tests/`; `formal/CORRESPONDENCE.md`; floors in `formal/verify.sh`

## Acceptance
whole gate with the PostgreSQL job, and `fuzz.yml` on the branch. The breaks of G5 and G7 once more, through the ordinary matrix. Stale ALLOW: a lost test; every deleted one is named with its reason

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26: new table names, the old tables stay untouched, so that one can roll back and compare old and new on the same tuples (full words on TK-334). For this row: every index table whose content is rebuilt gets a new name at the cut-over (node, edge, residue, residue_ref, index_entity, index_generation, delta_outbox, index_cursor: check each). Acceptance adds: a released 0.1.x and the new code open the SAME database, both follow the log, and answer the same grid before and after writes made through either; then the new tables are dropped and the old version still works.
- 2026-12-26a (claude-code/cloud): Plan: docs/tk372-cut-over-plan-2026-12-27.md (steps S1 to S11). Feasible. RUN with published 0.1.3: renaming every index table is not enough, since each version keeps its own cursor and a sync read assumes its index is at the log head: a revoke through one version is still allowed by the other. TK-390 (S2) closes the new side. Lead calls, PROVISIONAL: TK-384 is built after S10, against one form; the names take a _v2 suffix; node ids held by an application across versions are documented as changed; S2 is first a second statement, measured, then a branch of the check statement if that is worth it. For the owner: the procedure for going back to an old release, the guard in 0.1.4, and whether comparing old and new may stop the writers. S1 waits for TK-356 and TK-382 to merge.
- 2026-12-26a (claude-code/cloud): Step S5 done: docs/evidence/suite-on-sets-2026-12-27/census.md (frozen, tree 5bdc713, SQLite, no zcli). The set form must NOT become the default yet. (c) one defect, in TK-382 and unmerged: residuesets.py::_owned drops ids of nodes that are gone, so a subject whose last tuple is removed and added back in one transaction leaves a dead id in the residue; lookups raise and, under paranoia residue, catch_up stalls. No wrong answer seen. With the TK-382 builder. (b) only the missing guard of TK-388. (a) the other failures caused by the form are tests about edge rows; section 5 lists them per module, and they are ported in S10. Still open before S9: the Lean state gate over a set store (needs zcli, so CI), PostgreSQL, statement counts that rise on sets (50 against 29 for one write plus check).
- 2026-12-26a (claude-code/cloud): S4 (in-memory count referee) is merged: tests/count_referee.py, tests/test_tk372_count_referee.py, docs/tk372-count-referee-2026-12-27.md. No wrong stored count found in either form. The coordinator read the referee and the rewritten comparisons (none dropped) and ran the storage modules on the merged tree at 3b8a44c: all passed. FOR S10: once the row form is gone, test_tk367, test_tk369 and test_tk370 hold path counts and reference counts to the referee, but no longer check DIRECT counts against an independent source; only the histories of test_tk372 and test_tk368 do. Decide there whether a store-level referee of direct counts is needed. Also not modelled: WildcardIndex.remove_node with bridges, MAX_PATH_COUNT, the fan-out cap. UNVERIFIED: that the processor histories of test_tk370 reach _change_edges_from_unreached. Next: S1 after TK-382 merges.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-28, asked where the row form (zanzibar_edge) and v1 to v3 can be found once they are gone. Before S10 deletes the row form, write a short page under docs/architecture on the storage generations, each with how it stores and removes a pair and the commit to jump to. READ on GitHub 2026-12-28: v1, v2, v3 (legacy/) and v4 (index_v4/) side by side at 606a648a0c1d; legacy/ deleted by 86e329823c23; index_v4 renamed to src/zanzibar/graphindex by 2f12d4c5ba96; last commit before any pair-set code 0e1bd9e; newest release on rows v0.1.3 = 6560444. S10 adds the last commit that still has the row form.
- 2026-12-26a (claude-code/cloud): 2026-12-28, DEC-47: 0.1.4 is cut before S1. S11 gets two more cases: 0.1.3 without catch_up must differ, 0.1.4 without catch_up must answer right or refuse; and one whole check per built store. The new writer writes nothing into an old table. TK-384 may come after S10, but before TK-376 and before the breaking version.
- 2026-12-26a (claude-code/cloud): S3 built and merged: public reader zanzibar.graphindex.stored_pairs, seven test files moved off Edge. The verifier found no wrong, doubled, leaked or torn pair. Decision: the reader never ends a caller transaction (an automatic COMMIT gave two interleaved readers a mix of two states). Docs warn against reading on a Store session and carrying on. Next: S9.
- 2026-12-26a (claude-code/cloud): S9 merged (78da911): every new store keeps its pairs as compressed sets; a store holding rows stays rows until rebuild_index. An independent verifier found no wrong answer (random differential, racing first writers, savepoints, stores made by older versions). Accepted (PROVISIONAL): on sets check_invariants misses ONE stray direct edge onto an explicit derived node, written past the facade; audit_fixpoint finds it; pinned in tests/test_tk388_derived_edges_in_sets.py. Next: S10, delete the rows form.
- 2026-12-26a (claude-code/cloud): S10 LANDED on the work branch (merge of wt/rowsgone, 2026-12-29): the rows form is deleted; compressed sets are the only form. Rows left by an unreleased build are refused at open and by stored_pairs until rebuild_index (raw WildcardIndex is not guarded; PROVISIONAL, stated in the docstring). Independent check on SQLite and PostgreSQL 16: no wrong answer on a supported path; real 0.1.4 databases upgrade with tuples intact. Its findings fixed: the documented SQL for deleting a 0.1.x store, the r6 profiler, dead code, stale names. Filed: TK-405, TK-406. CI must still judge the Lean state gate. NEXT: S11, after TK-403 and TK-404.
- 2026-12-26a (claude-code/cloud): S11 LANDED: the current graph index answers like the published 0.1.3 and 0.1.4 on SQLite and PostgreSQL, before and after writes through either; dropping the new tables leaves the old release working; no tuple or log row changed or lost; a rebuilt old database equals a fresh one in stored state. A second agent re-ran two of the four cases, planted its own faults, and added background-update stores. One doc gap fixed (an index under its own id needs its own rebuild). Evidence: docs/evidence/s11-released-versions-2026-12-31/README.md. Not covered: the bitmap engine, large stores, both versions running at once.
- 2026-12-26a (claude-code/cloud): closed: Compressed sets are the only form; answers equal to the published 0.1.3 and 0.1.4 on both databases (docs/evidence/s11-released-versions-2026-12-31/README.md); gate and fuzz green on 80e5114. TK-384 is judged on its own, before the final run.
  residual risk: RISK-53
