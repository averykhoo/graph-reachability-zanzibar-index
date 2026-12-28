---
type: Task
id: TK-389
title: 'Graph index: the residue self-check reads the whole store at every commit'
brief: 170 s per write on full Jira; check only what the write touched
pri: LATER
state: closed
deps: [TK-382]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Graph index: the self-check recommended in production reads the whole store at every commit.

`ZANZIBAR_PARANOIA=residue` runs `check_residue_hygiene` over the whole store inside every commit. MEASURED 2026-12-27 on full Jira (1,000,000 issues, one run each, loaded machine) by the check of TK-382: 167 s and 3.8 GB before TK-382, 186 s and 2.1 GB after. CLAUDE.md and the docs recommend this tier in production, and at this size it cannot be used. Only its I14 part has been scoped to the write (TK-118).

A prototype by the same verifier checks only the residues, subjects and stars a write touched: 6 ms for a new issue, no false alarm in 8 histories, red wherever the whole check was over six kinds of lost write.

## Acceptance
- at this tier a commit costs in proportion to what the write touched
- the whole-store check stays, at `full` and `fixpoint` and by hand
- the docs say which damage the tier no longer sees (what was there before, in rows the write did not touch)

## Read first
- docs/tk382-ref-sets-2026-12-27.md (arrives with TK-382)

## Log

- 2026-12-26a (claude-code/cloud): closed: The residue tier checks what a write touched: 2 to 453 ms a commit on full Jira where it took about 170 s; builds are checked whole; two independent looks
  residual risk: RISK-44
