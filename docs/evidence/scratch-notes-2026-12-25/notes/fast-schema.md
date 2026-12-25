fast-schema running note 2026-12-25: read plan+redesign docs. Idea A: "operands by reference": compile pure Computed/TTU operands to references (existing PDerivedTTU/PDerivedComputed + target_feeders), so no leaf node at all; core untouched. Idea B fold; C fused chain; D compiled reads.

- 2026-12-25, done. Report: fast-schema/report.md. RUN: ref (no copies) rows 1,146,632 -> 497,549 and 2,162,262 -> 284,090; fused + batched dependents; fold as an option; one compiled SELECT; in-place upgrade equal to a fresh build on both Jira sites; PostgreSQL write benchmark, digests equal, server stopped and deleted.
- Prototypes: patch1.py, fuse.py, mapbatch.py, compiled_read.py, upgrade.py, fold.py; witness.py is the directed test the fuzz lacks. No commit; worktree wtfs removed.
