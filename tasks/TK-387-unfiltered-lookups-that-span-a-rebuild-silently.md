---
type: Task
id: TK-387
title: Unfiltered lookups that span a rebuild silently miss grants
brief: Reread when the index moved, as lookup_bitmap does; fails closed today
pri: LATER
state: closed
deps: [TK-381, TK-380]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

MEASURED 2026-12-27 on PostgreSQL by the check of TK-381, before and after TK-381: when `rebuild_index` commits between the statements of an unfiltered `Store.lookup`, the answer silently lacks standing grants (2 to 5 reads a run of 60 to 80 rebuilds). It fails closed. `lookup_bitmap` rereads when the cursor or the generation moved (`Store._at_one_moment`); give `lookup` and `lookup_reverse` the same. Sibling of TK-380 (a check spanning a rebuild); build together.

## Read first
- docs/evidence/tk381-check-2026-12-27.md, finding 4; docs/tk369-pair-reads-2026-12-26.md

## Log

- 2026-12-26a (claude-code/cloud): From the check of TK-386 (docs/evidence/tk386-check-2026-12-27.md): a group's lookup during back-to-back index rebuilds missed a standing grant in 3 of 719 reads (fails closed). Its third attempt in `WildcardIndex._read_once` is returned unverified. Cover it here.
- 2026-12-26a (claude-code/cloud): closed: Built with TK-380 and checked: a reader that writers keep outrunning holds them off and answers
  residual risk: none
