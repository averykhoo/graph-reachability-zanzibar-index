---
type: Task
id: TK-383
title: 'Graph index: adding a person to a wide group is slow and takes much memory'
brief: 39 s for a group of 26 on full-size Jira; the cascade works object by object
pri: NEXT
state: open
deps: [TK-370]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
---

Adding one person to a group that sees much is the slowest action of the graph index. Full-size Jira, set form, SQLite, shared machine (the TK-370 builder, 2026-12-27): a group of 26: 39 s and 425 MB; the largest group (278 people, about 253,000 new pairs): not finished in 130 s.

## What
Where the time goes (profile by the TK-370 checker, Jira f=0.05, 49,918 pairs, 19.5 s; the savings are its ESTIMATES, not built):
- `graphindex/overlay.py::Overlay.find` and `::_select_nodes`, 34%: read nodes as plain tuples with cached SQL, not as ORM objects. 20 to 25%.
- Derived edges are written object by object, 13%: write them per block of objects. 8 to 10%.
- `graphindex/pairsets.py::PairSets.apply`, encoding and block reads: at most 10%.
- The bigger prize, REASONED only: the cascade recomputes each issue alone. When one person joins a group, evaluate the rule once for that person over the set of issues (as TK-356 plans for reads).
- `graphindex/core.py::ReachabilityIndex.remove_node`: +612 MB and 26 to 30 s for a node with 276,867 pairs, about 2.2 KB a pair, in both forms; the largest node of full-size Jira has 5.6 million pairs. Read the direct neighbours in bounded pieces.

## Traps
- A missed change is a stale ALLOW: the referee is a fresh build plus tests/oracle.py. A change to the cascade order or the candidates needs a note in formal/CORRESPONDENCE.md.

## Read first
- docs/tk370-pair-writes-2026-12-26.md

## Log

- 2026-12-26a (claude-code/cloud): RUN 2026-12-28, first full-size graph cell on Confluence (600,800 pages, set form, SQLite, 0d6e78d, machine shared): one person into g56 (16 members) 798 s, out again 910 s; one new page 0.2 s in, 0.18 s out (200 each). Ten times Jira. Being measured and designed now: docs/tk383-group-joins-2026-12-28.md.
- 2026-12-26a (claude-code/cloud): RUN 2026-12-28, same trial: a big group gets a space was killed for memory, the process at 11.7 GB. A write must be bounded in memory too. Evidence: docs/evidence/m2-confluence-graph-trial-2026-12-28/README.md
- 2026-12-26a (claude-code/cloud): Measured and designed: docs/tk383-group-joins-2026-12-28.md. Two faults: `processor.py::DeltaProcessor._solve_scc` declares every waiting key again (quadratic, only with a recursive relation), `overlay.py::Overlay.hear` reads all own outbox rows back as objects (about 2.2 KB a pair). Decided, PROVISIONAL: B1 (outbox in pieces) first, then B2 (depth levels, whole objects, never the changed names alone: that wrongly denied a userset), then B3, B4. The space write stays minutes long at full size because it writes about 5.3 million pairs: accepted, measured and said. It goes in after 0.1.4.
- 2026-12-26a (claude-code/cloud): BUILT 2026-12-28 on wt/joins (9ffe97b): B1 (outbox in chunks) and B2 (depth levels as blocks); B3 dropped, it would save 6 to 8%. At 0.1: space write 133 to 46 s CPU, peak above the open store 1,149 to 69 MB; join past the memory bound about 11 to 2 s. NEXT: the check by a non-author, the merge, then B4 at full size.
- 2026-12-26a (claude-code/cloud): CHECKED 2026-12-28 by a non-author: MERGE, 0 wrong in about 2.7 million answers (SQLite and PostgreSQL). To fix first: audit_fixpoint re-solves a recursive component with the block code that wrote it, so it passes over a stale ALLOW of that code; it must solve per key.
- 2026-12-26a (claude-code/cloud): MERGED 2026-12-28 at 8c0d97a. The audit judges a recursive component per key again (353f623); rechecked by a non-author: every planted block bug raised, no false alarm. A follow-up: tests/test_tk383_lookups.py needs a world where the blocks decide a key with a star and an exclusion. RUNNING: B4, the graph index through full Confluence and full Jira at 8c0d97a.
- 2026-12-26a (claude-code/cloud): B4 on the full Confluence: both kill rules hold (docs/evidence/m2-graph-trials-2026-12-28/README.md). Jira is still to come.
- 2026-12-26a (claude-code/cloud): B4 on full Jira: 12,488 answers right, 0 wrong, but `a big group gets a project` still passes 13 GB. A join writes 65,170 pairs in 28 s with 225 MB. Cause being measured; TK-383 stays open.
- 2026-12-26a (claude-code/cloud): B4 on full Confluence with 5% restricted: the big group space write passes 13 GB too, although the 50% version needs 77 MB. Same evidence folder.
- 2026-12-26a (claude-code/cloud): Correction: the wide write of Jira and Confluence 5% was cut by the 900 s cap, and the tool (TK-402), not the write, passed 13 GB. Measured extra memory of the write is linear and small, about 1 GB at full Jira by extrapolation. Its time is TK-403.
- 2026-12-26a (claude-code/cloud): B4 complete: full Jira and full Confluence 5% ran the wide write to the end, 677 and 77 MB extra (docs/evidence/m2-graph-trials-2026-12-29/). Join of one person: 33 s Jira, 26 s Confluence 5%, beside other work.
