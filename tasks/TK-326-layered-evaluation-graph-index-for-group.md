---
type: Task
id: TK-326
title: 'Layered evaluation: graph index for group membership under the set engine, stacking lemma + stacked-oracle test'
brief: Oracle-only stacked test first; a red result is a finding, never relaxed; engine stack only if TK-325 says so
pri: LATER
state: open
deps: []
source: session 2026-12-08b
created: 2026-12-08
moved: 2026-12-12a
updated: 2026-12-12a
---

Layered (stratified) evaluation: the graph index for the group-membership layer under the set engine, equivalence by a stacking lemma (size L; the oracle step alone is S-M).

## What
Split a schema at a dependency cut: a LOWER layer (group/team membership incl. nested groups) that references nothing in the UPPER layer (projects, issues, pages, folders). Claim: evaluating the full schema = evaluating the upper layer with the lower layer's answers fed in as stored tuples (stratified evaluation). If that holds on the semantics, an engine stack (graph index with its path counting for the small users x groups closure; set engine on top) is equivalent to the oracle given each engine's existing per-layer equivalence.

Steps, in order:
1. Stacked-oracle differential test (independent oracle only, tests/oracle.py): oracle(full schema) vs oracle(upper) over oracle(lower)'s materialised answers; hypothesis-fuzzed over random schemas that satisfy the cut condition, plus the Jira and Confluence fixtures. Boundary cases on purpose: userset subjects (`group:g#member`), `user:*` wildcards, `but not` on each side of the cut.
2. A cut-condition check (which relations may be the lower layer; refuse a cut crossed by recursion or by negation across strata), with the REFUSED SHAPE comment block convention.
3. The engine stack (graph index under set engine) in the validation matrix against the full oracle.
4. Cross-layer consistency: both layers read at one snapshot; the store's freshness tokens span both. Acceptance item, not an afterthought.
5. Optional: the stacking lemma in Lean, over the semantics (not the engines). Record the decision either way.

Owner's words, 2026-12-08 (verbatim): "Well ... If the graph engine and set engine are equivalent (current goal of lean proof) and they stack nicely then we just need to show that sets on top of sets is still sets, and we're good to go more or less for free (or we could use the oracle stacked on top of itself since we have all 3 in there iirc)" and, on filing this: "Yup make that a task too, seems interesting even if we never use it, since if the proof fails I would be quite suspicious"

## Why
Two reasons. (a) A possible route past the graph index's users x issues closure wall (docs/tk314-scale-results-2026-12-06.md section 3.4) that reuses both engines unchanged (Leopard-style: index only group membership). (b) Worth doing even if never shipped: a failing stacking test or lemma would point at a semantic or engine bug (owner, above). Whether (a) is needed is TK-325's question.

## Acceptance
- Step 1 lands green, with a sabotage seen red (e.g. drop the lower layer's nested-group answers, or flip one boundary wildcard) and its literal output in the docstring.
- A red stacked-oracle result is treated as a finding to explain (oracle bug, wrong cut condition, or a real non-compositional semantic), never relaxed away.
- Steps 2-4 only if TK-325 or the owner says the stack is wanted; record that call on this row.

## Traps
- The stacked test must use the independent oracle on both levels; do not import the package (oracle independence contract).
- Do not widen the cut condition to make a fuzz case pass.

## Read first
tests/oracle.py; docs/tk314-scale-results-2026-12-06.md section 3.4; TK-325; this session's chat summary is in the 2026-12-08b ledger entry.

## Log

- 2026-12-12a (claude-code/claude-opus-5-5): rerank 2026-12-12a: NEXT for STEP 1 ONLY (oracle-only stacked test), G-1/G-2. Steps 2-4 stay fenced on TK-325 or the owner, per the row Acceptance.
- 2026-12-12a (claude-code/claude-opus-5-5): rerank 2026-12-12a (after DEC-41): back to LATER, PROVISIONAL. The owner set the milestone to scale + iteration speed and promoted the R6 triple; NEXT holds at most five, so this row (not in that milestone) yields its slot.
