# Independent check of the claim of TK-356, section 1

> **FROZEN**, 2026-12-27. By an agent that did not write the design. Verdict: FAILS as written; a small repair holds.

Everything MEASURED unless marked. `vlib.py::Mine` is the repaired analysis; `cx.py` holds the counterexamples.

## The fault
`shapes.py::Analysis.changed` skips every reader of the subject's own shape. That is right when a grant or a parent names the subject
itself, and wrong when it names ANOTHER object of the same shape whose answer the rule already moved:
`o#p` to `(o, r)` by a computed reference, to `(o2, p)` through `[T#r]` or `r from parent`, to any reader of `o2#p`.

- A, wrong ALLOW: `group.member: [user, group#any]`, `group.any: member`, `doc.blocked: [group#member]`,
  `doc.viewer: [group#member] but not blocked`; `group:1#any member group:2`, `group:2#member blocked doc:1`,
  `group:1#member viewer doc:1`. `group:1#member viewer doc:1`: oracle False, prototype True, product today False.
- B, wrong DENY: `g.m: a`, `g.a: [g#m]`, `d.b: [g#a]`, `d.v: b but not [g#a]`; `g:1#m a g:2`, `g:2#a b d:1`.
  `g:1#a v d:1`: oracle True, stored False.
- C, wrong DENY through `from`: `folder.viewer: [user] or can_view from parent`, `folder.can_view: viewer`,
  `doc.viewer: viewer from parent but not blocked`; `folder:1 parent folder:2 parent doc:1`. `folder:1#viewer viewer doc:1`.
- Second fault, `proto.py::ProtoWildcard.configure`: `moved = changed - {k}` drops the shape's own relation on OTHER objects.
  `member: [user, group#any] but not banned`, `any: member`, `group:1#any member group:2`: `group:1#member member group:2` is True.

Repair: keep the exemption only until the shape has moved on another object; then its Direct and `from` readers move too. In reads the
shape itself is a moved key when the object is not the subject's own.

No shipped schema has the shape. Jira still has no cross shape, Confluence only `organization#member`: the figures of the design stand.

## Runs (author's analysis, then repaired)
| run | size | author's | repaired |
|---|---|---|---|
| exhaustive, one type, tuple sets to 4 | 1,991 schemas, 12.6 M queries | 0 | 0 |
| exhaustive, two types, tuple sets to 3 | 5,616 schemas, 28.6 M queries | 1,740 wrong DENY, 162 wrong ALLOW | 0 |
| random, 2 to 5 names, to 60 tuples | 1,335 schemas, 13.4 M queries | 102 wrong DENY, 22 wrong ALLOW | 0 |
| 55 shipped schemas, aimed worlds | 478,568 worlds | the same 30 (shape, key) pairs | the same 30 |

The stored residue equals the no-rule answer: 1,172,976 userset answers over 221 random histories (sync, async, bulk, replay, rebuild),
0 wrong; 77,472 more for star usersets with exclusions, 0 wrong. Repaired reads: 286,799 checks, 16,583 lookups each way, 0 wrong.

## Limits
- The repaired reads evaluate moved keys live, and recurse through data on a recursive cross shape: 40 groups deep answered, 120 raised
  RecursionError. Not on Jira or Confluence. TK-384 or a guard.
- Not covered: PostgreSQL, concurrency, stored cross answers (TK-384) with the repair, seeds of plain relations.

## Proof of the repaired claim (REASONED)
1. The rule adds one fact, `(o, p)`. 2. A key can differ only if it reads a differing key: computed, granted userset, star grant, parent.
3. A grant or parent that names the subject itself, or a star of its shape, is True in both versions before that read. 4. Induct over
strata and fixpoint steps: the differing keys are the closure of `(o, p)` under 2, minus the exemption of 3. 5. Forget names, keep "own"
and "other object": the repaired analysis. 6. `and` with an impossible side and `but not` with an impossible base are False in both.
Least trusted: 4 assumes that the oracle's recursion with its guard computes the stratified least fixpoint.

## Tests the build must include
A, B, C and the second fault, for check and both lookups, and such a schema in the corpus; the exhaustive two-type family, with the
old exemption as the planted fault; random schemas that allow `[T#r]` and `r from parent` on the relation `r` rewrites to; stored residue
against the no-rule oracle over histories, star usersets with exclusions included; a pin of the 30 pairs; a depth test of 120.
