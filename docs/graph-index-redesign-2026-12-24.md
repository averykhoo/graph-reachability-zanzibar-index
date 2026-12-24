# The graph index: where its size and time come from, and what to build instead (2026-12-24)

> **ACTIVE-PLAN**, opened 2026-12-24 (session 2026-12-23a), a second opinion asked for by the owner. No row yet: the coordinator files it.
> Corrections are appended dated at the top. Nothing in `src/`, `tests/`, `tasks/` or `formal/` was changed.
> Labels: **RUN** (executed here, literal counts), **READ** (first-hand in the tree), **REASONED** (not run). No time was measured: the
> machine was shared (load 10 to 20). Scripts and raw output: `docs/evidence/graph-index-redesign-*-2026-12-24.{py,json}`; below
> `audiences.py`, `signatures.py` and `hubcut.py` are those files without the prefix and the date.
> Related: `docs/graph-columnar-2026-12-24.md`, `docs/tk345-closure-blobs-2026-12-23.md`, `docs/roaring-build-plan-2026-12-23.md`.
>
> **Corrected 2026-12-24 after an independent check** (another agent, own evaluator; notes and scripts: `docs/evidence/graph-index-redesign-check-2026-12-24.md`).
> The text below stands as first written; where it differs, this wins.
>
> - **Leaf sinks (section 5, item 3) are sound only with conditions, and `TK-349` alone does not make them safe.** Counterexample (RUN, mapping
>   simulation): `viewer: [user, group#member] but not banned`, then remove the group's grant. The only row left is `group:g#member -> viewer.0`,
>   nothing names the member, and the member keeps a stale ALLOW. Conditions: any direct edge change into a leaf reconciles the whole object; any
>   change to a node with a direct edge into a leaf, `w_any` included, maps to that leaf's key; `_fan_out` for usersets follows the wildcard
>   bridge; the invariant checker, delta verifier, bulk build and backfill get the exemption.
> - No closure row starts at a leaf: 0 of 574,055 and 0 of 1,222,223 (RUN). But "only the processor reads them" is wrong: public `check` for userset
>   subjects and public `lookup_reverse` on derived relations read leaves too (READ). A leaf check becomes 1 + k probes, k = 1 to 6 on Jira,
>   unbounded with many direct grants. Rows fall, re-checks do not: a new team issue still re-checks about 1,000 people (REASONED).
> - Team tenant after leaf sinks: about 108 rows per issue and 28 million rows, not 91 and 22 million (REASONED; the four answer relations alone are 24,343,712).
> - The team world's fall at full size is 67x (7,144 sets, RUN), not "about 100 times larger". Other full-size falls (RUN): Jira open 481x by key; Confluence
>   47x by key, 87x by content.
> - **The fall depends on guessed parameters.** Jira open: 260x as generated, 27x with 30% of issues on 8 shared levels, 1.0x if every issue has its own
>   level. Confluence: 240x, 65x, 51x, 3.9x at 5, 20, 50, 80% restricted pages (RUN). Only the team profile is backed by the distributions document.
> - **The Confluence world hides pages from everybody:** 3,617 of 6,080 (59%), at full size 420,534 of 600,800 (70%) (RUN), because the restriction lists along
>   a path do not intersect. That explains the write that changed 0 answers, and it makes Confluence lookups look smaller than a real site's may be.
> - The roaring figures are predictions on SQLite. "55 MB" is one side of the open 1M-issue Jira, payload only, not the team tenant.
> - Outbox rows of the bulk build: no consumer in the tree needs them (12 of 76 targeted tests pin the rows themselves), but an external `drain_deltas`
>   replica that starts at 0, or lives through `rebuild_index`, would silently see nothing. It needs a snapshot rule.

## 1. Answer

**The closure is large because it stores the same audience once per issue, not because of how the rows are stored.** 3,000 issues of the
open Jira world have 78 different viewer sets; stored once they hold 11,238 memberships where the closure holds 2,927,804 (RUN).
No storage engine removes that: the best columnar figure is 14 to 35 times smaller (READ, `graph-columnar` section 3); sharing is 260 times before any compression.

And in the team-scoped Jira world, the tenant the owner described, **94% of the closure is one group**: `organization#member`, 1,000
people, written out against two internal nodes of every issue for the `licensed` half of an `and`. The answers are 23 rows per issue (RUN).

1. **Do next:** finish the roaring engine's full-size run (`TK-334`), and add one number to it: statements and time per `check`.
   It already stores the tenant in 55 MB with lookups of 0.02 to 0.5 s (READ, `docs/tk333-probe-2026-12-23.md`).
2. **Graph index, three changes, in this order:** land `TK-349`; stop writing the outbox in the bulk build (it is 1.3 times the closure on
   disk, RUN); then **stop closing people onto the internal leaf nodes** (section 5, item 3: the owner's hub cut, placed by the schema).
   Team world: 5 times fewer rows, about 91 per issue instead of 2,126. It needs `TK-349`'s passing of changed people first.
3. **Stop:** DuckDB / ClickHouse, our own compressed blocks, a swappable storage engine, and hub cuts chosen by counting on live data.
4. **If `TK-334` shows the roaring engine's `check` or Confluence lookup is too slow,** build section 4's design B: one shared
   audience per derivation key, pointed at by every object that has that key, with small per-object exceptions. It is the owner's
   "partial wildcard", and it is today's `Residue` (stars, neg) with the star made a named set.
5. **Should the graph index exist beside the roaring engine?** Yes, with a limit. With item 2 it holds a team-scoped tenant (240,397
   issues, about 22 million rows, REASONED). It cannot hold a tenant where most people see most issues (1 billion answer pairs)
   without design B. It also stays the third independent answer in every test.

**The experiment that could prove this wrong:** `TK-334` on PostgreSQL at f=1.0. If a roaring `check` costs more than about 10 ms, or a
typical Confluence lookup more than 0.5 s, reading at query time is not enough and design B becomes the next build, not a reserve.

## 2. Where the size and the time come from (question 1)

**Rows of one closure, by what they point at** (RUN, 1,000 people, bulk build; `hubcut.py` and its two `.json` files; open: 100 issues in
5 projects; team: 300 issues in 181 projects, so its per-project rows weigh far more than at full size):

| rows point at | open: rows | per issue | team: rows | per issue | needed for an answer? |
|---|---|---|---|---|---|
| ticket: leaf nodes of boolean rules | 223,974 | 2,240 | 610,608 | 2,035 | no: only the processor reads them |
| `ticket#browse`, `ticket#edit_grantee` | 128,748 | 1,287 | 13,696 | 46 | only if somebody asks for them |
| `ticket#can_view`, `ticket#can_edit` | 126,553 | 1,265 | 13,696 | 46 | **yes** |
| project: leaf nodes and `licensed` | 27,213 | per project | 557,076 | per project | no (leaves) / yes |
| everything else on projects, schemes, groups, levels | 67,567 | fixed | 27,147 | fixed | yes |
| **all** | **574,055** | **about 4,790** | **1,222,223** | **about 2,126** | |

- **Essential: 1,265 of 4,790 rows per issue in the open world (26%), 46 of 2,126 in the team world (2%)** (RUN).
- **And the essential quarter repeats.** Every issue of a project with the same security level has the same viewers bar the people named
  on it. One row per (person, issue) writes that set out again for each issue (section 3 has the counts).
- **Rows written by the boolean processor** as direct person-to-object edges: 47.8% in the open world, 3.6% in the team world (RUN).
  Nothing done to the closure algorithm, a cut included, reaches them: each is its own fact, not derived by reachability.
- **The outbox is bigger than the closure.** The bulk build writes one outbox row per pair (READ, `bulk_build.py` phase W step 3).
  After the build: closure 35.8 MB, outbox 46.7 MB, 81 against 62 bytes per row (RUN, `dbstat`, open; team 76.5 and 100.7 MB). So a built store is about 143 bytes per
  pair, not 63, until `outbox.py::prune_outbox` is called by hand. At 4.5 billion pairs that is about 365 GB more (REASONED).

**Time.** One issue is 53,855 to 85,014 statements for 4,128 to 6,380 changed pairs (READ, `graph-columnar` section 3): 13 statements a pair.

| cause | evidence | essential? |
|---|---|---|
| every intermediate and leaf row is written per person | table above | no |
| a full reconcile checks every person on the object, one at a time | `processor.py::DeltaProcessor._reconcile` step 4 loops `_reconcile_subject`; 185,117 calls for 187 changed answers (READ) | no (`TK-349`) |
| each leaf of each check is one point read | `processor.py::_EvalContext.leaf_check` calls `WildcardIndex._check_internal` (READ); 606,853 single reads name 1,047 objects | no: one range read per object and leaf |
| the closure is updated one tuple at a time | `store/apply.py::advance_index` loops `_apply_row`; only the cascade runs once per batch (READ) | no, but a batch merge is `TK-266`, size L |
| one ORM object per changed pair, one outbox row per flip | `core.py::_add_indirect_edges_batch_unsafe`, `core.py::_emit` (READ) | no (`TK-159`, `TK-238`) |
| a wide audience really changes on many issues | a team add changes 3 to 3,137 pairs | **yes** for pairs; no for shared audiences (section 3) |

**Is batch build implemented?** Only the first build (`bulk_build.py`, `bulk_backfill.py`, refuses a non-empty store). Every later write,
`Store.catch_up` included, goes one tuple at a time through `advance_index` (READ). The builder holds the closure as a dict of dicts keyed
by string tuples (`bulk_build.py`, `pvec`), about 480 bytes per pair at its peak (READ, `graph-columnar` section 4).

## 3. Shared audiences, measured (question 2, and the owner's "partial wildcard")

An **audience** here is the set of people in `can_view` (or `can_edit`) of one object, as the set engine computes it (RUN, `audiences.py`).

| world (1,000 people) | objects | different sets, `can_view` | pairs today | memberships if each set is stored once | fall |
|---|---|---|---|---|---|
| Jira open, f=0.003 | 3,000 issues, 5 projects | 78 | 2,927,804 | 11,238 | 260x |
| Jira scoped, f=0.003 | 3,000 issues, 5 projects | **1,620** | 586,668 | 315,717 | 1.9x |
| Jira team, issues x0.01 | 2,408 issues, 181 projects | 269 | 61,945 | 4,484 | 14x |
| Confluence, f=0.01 | 6,080 pages, 2,941 restricted | 418 | 421,940 | 8,347 | 51x |

- The team world was shrunk to 7 issues per project (median) to fit; at its real 717 the fall is about 100 times larger (REASONED).
- **Compared raw, sets are nearly unique wherever the reporter or assignee gains access by being named:** scoped `can_view` 1,620 sets
  for 3,000 issues, open `can_edit` 2,241. **With a base per (project, level) and exceptions per issue:** scoped `can_view` 39 bases,
  2,572 memberships and 2,297 exception entries against 586,668 pairs (120 times); open `can_edit` 38 bases, 5,347 and 4,195 against
  767,183 (80 times). The median issue needs 1 or 2 exceptions, none more than 4 (RUN). So exceptions are required, not optional.
- **How to choose the base cheaply: by derivation, not by comparing sets.** The base of an object is the rule evaluated without the
  people named on the object itself. Its key is what the rule reads from elsewhere: for an issue (project, level), for a page its
  nearest restricted ancestor or its space. The compiler already knows these inputs (`from` operands). Nothing is clustered or searched.
- **Keys at full size** (RUN, generator only, `signatures.py`): Jira open 14,279 for 1,000,000 issues (9,752 of them one leveled issue);
  Jira team 181 for 240,397; **Confluence 284,365 for 600,800 pages**, one per restricted page, with 130,759 different viewer lists.
  Confluence shares less by key; equal sets under different keys are 7 times fewer at f=0.01 (418 sets for 2,981 keys, RUN).

**What a routine write changes** (RUN; "sets" are distinct audiences whose content changes):

| write | world | issues or pages whose answer changes | sets that change | pointers that move |
|---|---|---|---|---|
| add a person to the smallest / median / largest group | Jira open | 9 / 0 / 29 | 8 / 0 / 22 | 0 |
| the same | Jira team | 9 / 3 / 10 | 2 / 1 / 2 | 0 |
| the same | Jira scoped | 2 / 326 / 0 | by content 2 / 240 / 0; by key at most 39 bases exist | 0 |
| the same | Confluence | 49 / 41 / 12 | 5 / 4 / 4 | 0 |
| add an issue | Jira open | 1 | 0: the set existed for 50 of 50 new issues | 1 per answer relation |
| add an issue | Jira team | 1 | 0, plus 1 or 2 exceptions (the raw set existed for 10 of 50) | 1 per answer relation |

- **Splits and merges.** Keyed by derivation, two objects share an audience exactly when their keys are equal, so nothing is merged or
  split by content. Setting a level on one issue moves one pointer and, if the key is new, evaluates one audience of at most 1,000 people.
  An audience nobody points at is deleted by a pointer count; a wrong count leaks a row and never grants (REASONED).
- **The costly case is a subtree.** Restricting a page with 13,324 unrestricted pages under it (the largest key at f=1.0, RUN) moves
  13,324 pointers. Today it rewrites those pages times their viewers times four. With pages numbered in tree order it is one range.

## 4. The designs (question 2)

| | A. answers only | **B. shared audiences** | C. groups closed, rest at read time | D. hub cuts | E. labels |
|---|---|---|---|---|---|
| what is stored | pairs for `can_view`, `can_edit`; no leaves | person-to-group closure; per object and answer a pointer to one audience, plus exceptions | direct tuples as bitmaps | closure without paths through chosen hubs | 2-hop or interval labels |
| size at 1M issues | 1.27 billion pairs, 37 to 80 GB (REASONED from 1,265 per issue) | under 0.1 GB: 14,279 sets of at most 1,000, 2M pointers, about 1.5M exceptions (REASONED from RUN counts) | 55 MB (READ, measured) | about half of today (RUN) | unknown |
| check | 1 probe | 2 or 3 probes, fixed: the object's row, then "is the person in that audience", then the exception row | up to about 20 statements per object (READ, E-plan P1) | 1 statement; cost follows the cuts on the object | 1 intersection |
| what can X see | index range | objects of each audience X is in, plus X's exceptions | bitmap algebra, 0.02 to 0.5 s predicted | direct rows plus objects of each cut X reaches | no |
| who can see O | index range | the audience plus or minus O's exceptions | one evaluation | direct rows plus members of each cut | no |
| new issue | about 1,265 rows | 2 pointers, 0 to 2 exceptions | the tuple's own rows | about half of today | - |
| team change | rows for every issue reached | one bit in each affected audience: 1 to 22 measured | one bitmap | one row | - |
| scheme change of a project | every issue times every person | the project's audiences, each evaluated once | one row | as today | - |
| `and` / `but not` | as today | evaluated once per audience, in set form, and per named person | at read time | **does not pass a joint** | **cannot express** |
| safe removal | path counts, as today | audiences are recomputed from their inputs, never decremented; path counts only in the small group closure | nothing derived is stored | two path counts per row | rebuild |
| Lean | unchanged algorithm, fewer families | new: "an audience equals its rule" and a locality lemma (below) | none exists for it | a new closure theorem | none |
| what kills it | still billions of rows | many keys with large, different sets (Confluence lists); the invalidation map | a slow check, or lookups that walk deep trees | the joint: 47.8% of rows are untouched | removals and booleans |

**B in terms of today's code (the owner's question (f)).** `Residue` already says "everybody of this shape, except `neg`", and
`wildcard.py::WildcardIndex._check_derived` already answers "edge, or covered by a star and not in `neg`". B adds a third column beside
`stars`: `covers`, a list of audience ids, with the same reading rule. `processor.py::DeltaProcessor._reconcile` already computes `neg`
as "covered and rule false" over a candidate list; that step carries over with "covered" meaning "in the audience". New code: the
audience table and its two indexes, the key function per relation (compiler), evaluation of a rule over a set of people (which `TK-349`
builds), and the pointer count. **Lean:** the read rule generalises by replacing `shape in stars` with a membership predicate. The new
obligation is locality: a person named in no tuple of the object gets the base's answer. The Jira fixture is outside the proved
fragment already (RUN: `UnprovenExtensionWarning` when it is opened; Confluence not checked), so B would rest on the differential nets first.

**(c) Probes.** A check is fixed at 2 or 3 point reads only if each (object, answer relation) points at ONE audience whose bits are
the final result. If an object may point at several (the plain Leopard form, or hub cuts), the cost follows that number.
"What can X see" reads one object list per audience X is in: at most as many lists as the answer has objects, in practice far fewer.

**(d) The object side** is the same structure read the other way: an audience's pointer list IS a set of issues treated as one.
Together they cover the answer with (people) x (objects) blocks, 14,279 of them for Jira open, plus exceptions.

**(e) Blast radius.** A wrong pointer grants a whole audience, a wrong audience bit grants every object pointing at it. In exchange
the whole store becomes auditable: a pointer is a function of the object's own few tuples (one cheap recomputation per object, also
runnable inside each write, as the delta-scoped verifier is today), and there are 14,279 audiences to recompute from the set engine,
not 4.5 billion pairs. Today's full audit cannot run at that size at all (REASONED).

**D, hub cuts** (RUN, `hubcut.py`; a cut keeps rows that start or end at it and drops pairs whose every path passes through a cut):

| world | rows | 1 cut | 2 | 4 | 8 | 16 | 32 | cuts per object: median / p99 / max at 32 | rows written by the processor |
|---|---|---|---|---|---|---|---|---|---|
| Jira open, 100 issues | 574,055 | 53.6% kept | 50.6% | 49.8% | 49.3% | 49.2% | 49.0% | 0 / 4 / 4 | 47.8% |
| Jira team, 300 issues | 1,222,223 | **6.0% kept** | 6.0% | 5.9% | 5.8% | 5.7% | 5.5% | 0 / 1 / 2 | 3.6% |
| Confluence, 608 pages | not built: the bulk build did not finish in 600 s on the shared machine (RUN) | | | | | | | | |

- **The first cut is `organization#member` in both worlds and does nearly all of it; then the curve is flat at the processor's share.**
  The coordinator's reading is right: a cut does not pass an `and` / `but not` joint. Past it the processor writes an edge per person.
- **Where the audience is small the cut alone is enough:** 17 times in the team world, where the hub only ever reached leaf nodes.
- **So a cut is the same idea as B, stopped at the first joint.** To pass the joint the processor must write "covered by hub H, except
  these" instead of 1,000 edges, which is B's `covers` column.
- **Place the cut by the schema, not by counting:** leaf nodes of boolean rules never need people closed onto them (section 5, item 3).
  That removes 81% of the team world's rows and 43% of the open world's, and choosing or un-choosing a hub on a live store never arises.
- Nested cut groups work if rows that end at a cut keep ALL paths (then one join answers). Removals need two path counts per row
  (all paths, and paths avoiding cuts): a new closure theorem. Lookups read one list per cut and repeat an object once per cut
  that reaches it: at most 4 times here.
- **The owner's worry is right:** each cut adds to the check. B avoids it by pointing each object at one audience, not at several.

**E, labels.** Interval labels answer "is page P under Q" in one comparison, but a page's viewers are an intersection along the
chain, which a label cannot hold. The useful part is already planned: number pages in tree order (roaring stage E8).

## 5. Refinements of today's design, by gain per risk (question 3)

| # | change | where | evidence | expected | risk |
|---|---|---|---|---|---|
| 1 | no outbox rows from the bulk build (or prune at its end) | `bulk_build.py` phase W step 3; `outbox.py::prune_outbox` | 46.7 MB outbox beside 35.8 MB closure (RUN) | built store 2.3x smaller, build writes half the rows | low: the cascade already ran in phase D; a replica reading `drain_deltas` must be told |
| 2 | re-check only the people a change touched | `processor.py::DeltaProcessor._fan_out`, `_map_deltas_to_keys` | 185,117 calls for 187 answers (READ) | widest team add 100x fewer statements | a missed person is a stale ALLOW; Lean moves. In progress, `TK-349` |
| 3 | **do not close people onto leaf nodes:** keep only the direct edge into a leaf, read a leaf as "person reaches a direct subject of it" | `schema/boolean.py` (`LeafFamily` kind `closure`), `core.py::_add_direct_edge_unsafe_impl`, `processor.py::_EvalContext.leaf_check` | leaf rows are 81% (team) and 43% (open) of all rows (RUN) | 5x and 1.75x fewer rows; a team-world issue writes about 91 rows, not 2,126 | medium to high: leaf deltas drive the cascade today, so it needs item 2 first; the modelled closure changes (Lean); UNVERIFIED that no leaf node has outgoing edges |
| 4 | read each leaf of an object once, evaluate in memory | `processor.py::_EvalContext.leaf_check`, `_reconcile` step 4 | 606,853 single reads on 1,047 objects (READ) | 10 to 100x fewer statements in full reconciles and issue adds | medium: reads must see the cascade's own earlier writes |
| 5 | rows without surrogate key and store id | `models.py::Edge`, `TK-240` | 53% smaller (READ) | 2x on disk | low; in progress on `wt/col` |
| 6 | bulk builder on integers and arrays | `bulk_build.py` (`pvec`, `m`), `TK-28` | 480 bytes per pair at peak (READ) | 5 to 10x less memory | low: same output, identity gate exists |
| 7 | materialise only relations named as answers | compiler option; `wildcard.py::_derived_read_eval` exists | `browse`, `edit_grantee`: 22% of rows (RUN) | 1.3x | medium: a check of an unmaterialised relation is computed at read time |
| 8 | Core insert for the closure batch, outbox only where a consumer exists | `core.py::_add_indirect_edges_batch_unsafe`, `_emit`; `TK-159`, `TK-238` | 1 ORM row and 1 outbox row per pair (READ) | 1.5 to 2x on writes | medium (`TK-238` is a three-part change) |
| 9 | batched incremental closure update | `store/apply.py::advance_index`; `TK-266` | one tuple at a time (READ) | unknown: not measured apart from the cascade | high: size L, removes, Lean |

All nine leave the open world at about 1,265 rows per issue, 30 to 40 GB at 1M issues, and the team world at about 91 per issue,
about 22 million rows and 1 to 1.4 GB at 240,397 issues (REASONED). The open world still needs design B; the team world does not.

## 6. A swappable storage engine: no (question 4)

- **Touch points** (READ, grep 2026-12-24): 25 statement sites on `Edge` in 5 modules (`core.py` 15, `wildcard.py` 4, `invariants.py` 3,
  `processor.py` 2, `bulk_build.py` 1) and a table wipe in `store/build.py`, in about ten shapes: point read, rows from a subject, rows into an object, two
  counts, a batch of pairs, rows touching a node, two joins with `Node` for lookups, bulk insert, and ORM rows changed or deleted in place.
- **The narrowest interface** would be: `get(s, o)`, `out(s)`, `into(o)`, `count_out`, `count_in`, `apply(deltas) -> flips`,
  `drop_node(n)`, `bulk_load(rows)`, `names_from(...)` / `names_into(...)`. About 400 lines to move behind it (REASONED).
- **Why not:** (1) the closure commits in ONE transaction with the nodes, residues, outbox, cursor and tuple log, and the lock order and
  `READ COMMITTED` rule assume it; DuckDB and ClickHouse cannot join that transaction (RUN, `graph-columnar` section 4), so every read
  would need a freshness gate, a new place for a stale ALLOW. (2) The processor relies on ORM rows being visible to its own later reads
  in the same flush. (3) The gain is bytes only, 14 to 30 times, while the structure wastes 260 times and the writes stay as slow.
- **Each candidate would need:** DuckDB or ClickHouse a second store with its own cursor and a read gate; Timescale a required
  extension and no SQLite; our own blocks a merger and set-based closure code, in the same transaction (the only one that fits).
- **Condition for yes:** only if a pairs closure is still wanted at tenant size after `TK-334`, and then only for our own blocks,
  as a seam inside `core.py`, not as a pluggable engine.

## 7. Limits of this note

- **Small worlds.** Audience counts are from 2,408 to 6,080 objects, closures from 100 and 300 issues; the full-size key counts come
  from the generator alone, and every full-size row count is REASONED. No Confluence closure was built, so its cuts are not known.
- **One write did nothing:** restricting a Confluence page changed 0 answers (RUN). Probably the chosen page sat under a restricted
  ancestor already; not checked, so no number is taken from it.
- **B is a sketch.** Not designed: recursion through a page tree with the `TK-312` solver, an object whose rule reads two parents of
  different kinds through an `and` (the key is then a pair and the audience an intersection, which is what (project, level) is),
  userset subjects, object wildcards. The invalidation map (which audiences a tuple touches) is where a stale ALLOW would hide.
- **The roaring engine's check cost is not measured anywhere.** The recommendation rests on it; that is why it is the next experiment.
- **No time was measured.** Every factor above is a count of rows, statements or bytes.
