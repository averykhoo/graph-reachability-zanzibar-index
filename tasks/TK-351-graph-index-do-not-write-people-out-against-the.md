---
type: Task
id: TK-351
title: 'Graph index: do not write people out against the internal leaf nodes of boolean rules'
brief: Same answers with 43% to 81% fewer rows; needs TK-349 and four more conditions
pri: NEXT
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-24
moved: 2026-12-23a
updated: 2026-12-26a
---

94% of a team-scoped Jira closure is one group written out against the internal leaf nodes of `and` / `but not` rules. Keep only the direct edge into a leaf, and read a leaf as "the person reaches a direct subject of it". Removes 81% of the rows in the team world, 43% in the open one (RUN, checked twice). The owner's hub cut, placed by the schema.

## Read first
- docs/graph-index-redesign-2026-12-24.md, the correction at the top, then section 5 item 3
- docs/evidence/graph-index-redesign-check-2026-12-24.md (`lost.py`, `lost2.py`: the counterexample)

## Traps
- TK-349 alone does NOT make it safe: removing a group's grant leaves a stale ALLOW unless a direct edge change into a leaf reconciles the whole object.
- Any change to a node with a direct edge into a leaf, `w_any` included, must reach that leaf's key; usersets in `_fan_out` follow the wildcard bridge.
- Public `check` for userset subjects and `lookup_reverse` on derived relations read leaves too.
- The modelled closure changes: Lean moves with it.

## Log

- 2026-12-23a (claude-code/cloud): Agent fast-schema proposes reading the real relation through the stored parent instead of keeping private operand copies: it removes the copy nodes rather than keeping them empty, with 57% to 87% fewer closure rows on Jira, none to speak of on Confluence. It would replace this row if the glue plan adopts it. docs/evidence/full-size-studies-2026-12-25/fast-schema/report.md. Not independently checked.
- 2026-12-23a (claude-code/cloud): PROVISIONAL: superseded by step 5 of docs/tk349-fastest-glue-plan-2026-12-25.md (operands by reference) if that step is accepted. Close then, not before.
- 2026-12-26a (claude-code/cloud): e6b180f: TK-351, TK-352: leaf rows and shared viewer sets, filed from the checked review
