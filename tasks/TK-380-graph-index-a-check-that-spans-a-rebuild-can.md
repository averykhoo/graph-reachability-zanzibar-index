---
type: Task
id: TK-380
title: 'Graph index: a check that spans a rebuild can wrongly allow'
brief: Older than the compressed tables; needs a rebuild running at the same moment
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Graph index: a check that spans a rebuild can wrongly allow.

`src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_derived` reads the id of the subject, then the residue, in separate statements. If a rebuild of the index commits in between, the old id is not in the new exclusions, so a banned user passes a `user:*` grant. Wrong DENYs happen the same way.

RUN by the TK-369 verifier on PostgreSQL, 4 readers against continuous rebuilds: on 411f686 (before TK-369) 3, 3 and 0 wrong ALLOWs in about 3,000 checks each; the same rate with TK-369. Script: docs/evidence/rebuild-race-2026-12-26/race.py. It is transient: the next check is right.

## Acceptance
- the race script finds no wrong answer on either form; a test pins it by committing a rebuild between two statements, for check and every lookup
- the number of statements of an ordinary check does not grow

## Traps
- READ COMMITTED: each statement has its own snapshot.
- Lookups read ids and names in several statements too.

## Read first
- docs/tk369-pair-reads-2026-12-26.md (arrives with TK-369): the guard on the store row, which a build number could join

## Log

- 2026-12-26a (claude-code/cloud): Being built with TK-387 on wt/rebuildspan, stacked on wt/refsets (TK-382). Plan doc: docs/tk380-rebuild-span-2026-12-27.md.
- 2026-12-26a (claude-code/cloud): Also covers, from the check of TK-382: a type-only lookup by a group can mix two moments while ordinary writes commit (about 1 in 2,000 reads on PostgreSQL).
- 2026-12-26a (claude-code/cloud): Second check of TK-382, 2026-12-28 (RUN, PostgreSQL, 40 s per form): on the tree before TK-380, a check beside a writer that removes and re-adds a ban while catch_up runs allowed the banned user in 20 of 935 checks on sets and 26 of 654 on rows; cause READ: _check_derived reads the subject id and the residue in two statements. Check of TK-391, same day: Store.lookup_reverse raised StaleLookupIds through _filter_shapes when a node went between two statements; at 4ca7514 the same runs answer. When this merges after TK-391, two tests of test_tk391_held_rows_read_current.py lose their guard (check reads through checkreads.py): re-aim them.
- 2026-12-26a (claude-code/cloud): closed: Built and checked by a second agent: check and a person's lookup are one statement; other reads are repeated when the index moved, then made once with writers held off
  residual risk: RISK-45
