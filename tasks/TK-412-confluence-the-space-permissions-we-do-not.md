---
type: Task
id: TK-412
title: 'Confluence: the space permissions we do not model, and a benchmark grant of more than view'
brief: The fixture has 6 of the 15 space permissions of Data Center; the big-group grant of the benchmark is view only.
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2027-01-01
moved: 2026-12-26a
updated: 2026-12-26a
---

Confluence Data Center lists 15 space permissions (confluence.atlassian.com/doc/space-permissions-overview-139521.html, read 2027-01-01, labelled 11.1). `tests/fga_schemas/confluence.fga` has View, Add page, Add blog, Add restrictions, Delete restrictions and Admin. Missing: Delete own, Delete page, Delete blog, Add and Delete attachment, Add and Delete comments, Delete mail, Export space. Blog posts have no restriction permissions either. Page archiving was left out on purpose.

The benchmark data grants Add restrictions, Delete restrictions and Add blog to nobody, and the big group gets View only, so the full-size Confluence figure for a big grant is a low one: with edit and the two restriction permissions the reduced site writes 5.2 times the pairs in 4.6 times the time.

## Traps
- A permission of the form "can view the page and holds X in the space" is stored once for every person and page. An app can ask two constant-time checks (view the page, X in the space) instead; decide per permission which is worth storing.
- The Atlassian pages read do not say whether comments and attachments follow page restrictions.
- The fixture feeds goldens and the validation matrix: add, never edit a result to fit.

## Read first
- docs/evidence/wide-write-profile-2027-01-01/README.md, last section
- docs/tk323-dc-fixtures-build-2026-12-06.md, section 2

## Log

- 2026-12-26a (claude-code/cloud): Owner, 2027-01-01 (verbatim), DEC-51: "Make a task to make the permissions more complete but you can add a note that this is probably as far as the graph engine gets and for full scale the roaring engine is probably the way to go instead, no rush to get this done". So: model all nine missing permissions, and restrictions on blog posts. No rush, stays LATER. Measure it at full size on the set and roaring engines; the graph index is not expected to hold it there, but must still answer the same on small stores.
