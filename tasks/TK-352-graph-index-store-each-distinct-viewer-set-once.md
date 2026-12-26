---
type: Task
id: TK-352
title: 'Graph index: store each distinct viewer set once, with exceptions per object'
brief: The owner's partial wildcard; only if the roaring engine is too slow
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-24
moved: 2026-12-23a
updated: 2026-12-26a
---

Store each distinct set of viewers once and point the objects at it, with a few exceptions per object ("a wildcard, but partial", owner 2026-12-24). Jira open, 3,000 issues: 2,927,804 pairs are 78 sets, 11,238 memberships (RUN, checked).

Build it only if the roaring engine proves too slow: over about 10 ms per check on PostgreSQL, or a typical Confluence lookup over 0.5 s (TK-334).

## Read first
- docs/graph-index-redesign-2026-12-24.md, the correction at the top, then sections 3 and 4 (design B)

## Traps
- The gain rests on guessed parameters: 260x as generated, 27x with 30% of issues on 8 shared security levels, 1.0x if every issue has its own. Count it on real data first.
- A wrong pointer grants a whole set. Which sets a tuple touches is not designed yet, and that is where a stale ALLOW would hide.

## Log

- 2026-12-23a (claude-code/cloud): Decision (PROVISIONAL, agent, 2026-12-25): not built. Its trigger was a check over 10 ms on PostgreSQL or a typical Confluence lookup over 0.5 s; the medians are now 2.1 to 7.8 ms with the store kept open (TK-334), and the typical lookup was 0.40 s, the heaviest people 0.67 s. Reopen if the final benchmark puts the typical lookup over 0.5 s, and count real data first.
- 2026-12-26a (claude-code/cloud): e6b180f: TK-351, TK-352: leaf rows and shared viewer sets, filed from the checked review
