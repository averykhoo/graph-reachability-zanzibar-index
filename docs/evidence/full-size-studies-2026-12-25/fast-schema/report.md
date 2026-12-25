# A smaller compiled graph, with no hub cut (2026-12-25)

> **FROZEN** 2026-12-25: a study report filed as its author left it, not yet independently checked. Raw logs were not kept; quoted output is in the text. Rows: `TK-349`, `TK-350`, `TK-351`, `TK-28`.

Zero special nodes in every proposal. Labels: RUN (measured here), READ (from code), REASONED.
Code: `c1128f0` (Confluence and Jira tables) with the committed step3 prototype on top; the build tables are the
shipped builder. `3ab` = steps 3a+3b, `all` = 3a+3b + batched clear + step 4 (codes `RpMAG`, `RpMAGZN`).
CPU seconds are noisy (other agents on the machine, load 7 to 12): counts are the evidence.

## Answer

1. **Do not copy operands at all.** An `and` / `but not` relation reads the real relation it names, through the
   stored parent, instead of a private copy (`can_view.3`). TK-351 keeps a copy node and stops closing people over it;
   this drops the node. Jira 37 copy families -> 0, Confluence 25 -> 0.
2. **Evaluate the chained relations of one object in one step.** Jira 5 strata -> 2 levels, Confluence 6 -> 3.
3. **Find dependents in two statements a round**, not two per changed object. Needed with 1.
4. **One compiled SELECT per group of relations** replaces the 7 to 10 reads of a level.
5. **Folding helper relations away** is the largest further cut of rows, but it changes what can be listed cheaply,
   so the schema must say so. An option, not a default.

## Rows, nodes, bytes (RUN, SQLite, bulk build, 1,000 people; same answers by name in each pair)

| site | form | closure rows | of them copies | nodes | index MB | build CPU s | build RSS MB |
|---|---|---|---|---|---|---|---|
| Jira, big projects (4,664 tuples) | now | 1,146,632 | 649,083 | 7,763 | 66.5 | 45.2 | 571 |
| | by reference | 497,549 | 0 | 3,864 | 29.0 | 25.1 | 446 |
| | + folded | 160,613 | 0 | 2,953 | 9.6 | 10.7 | 230 |
| Jira, team projects | now | 2,162,262 | 1,878,172 | 21,922 | 126.6 | 73.4 | 608 |
| | by reference | 284,090 | 0 | 9,710 | 17.6 | 21.4 | 253 |
| | + folded | 239,918 | 0 | 7,219 | 14.7 | 18.9 | 217 |
| Confluence, 1,000 people, 100 pages | now | 220,856 | 9,723 | 2,369 | | | |
| | by reference | 211,133 | 0 | 2,054 | | | |
| | + folded | 210,133 | 0 | 1,953 | | | |

PostgreSQL, big projects, edge+node+residue tables with indexes: 145.1 MB -> 64.1 MB -> 21.5 MB (RUN).
"+ folded" stores fewer relations, so compare it only for the 10 or 7 declared relations it keeps
(checked: 160,516 and 238,767 public facts equal in all three forms).

What TK-351 would save of the same rows (RUN count of direct edges into copies): it keeps 3,992 / 12,613 edges and
3,893 / 12,130 copy nodes, so nearly the same rows go, but every raw write still maintains the copies.

## Writes (RUN, SQLite, big projects; statements / closure rows changed; do + undo)

| write | all, now | + reference | + reference, batched dependents, fused | + folded |
|---|---|---|---|---|
| new issue | 458 / 3,999 | 186 / 1,859 | 122 / 1,859 | 96 / 573 |
| ... undone | 1,409 | 1,193 | 1,131 | 266 |
| widest join (org-sized group) | 136 / 905 | 136 / 756 | 92 / 756 | 96 / 492 |
| team member | 107 / 123 | 110 / 122 | 65 / 122 | 64 / 81 |
| set level | 256 / 505 | 141 / 495 | 109 / 495 | 85 / 491 |
| new person joins the site | 108 / 931 | 134 / 315 | 96 / 315 | 77 / 40 |
| ... undone | 683 | 709 | 369 | 376 |

CPU s, same order of columns (columns 1, 3, 4; `all`): new issue 0.541 / 0.135 / 0.098, widest 0.225 / 0.235 / 0.231,
team member 0.110 / 0.046 / 0.039, level 0.133 / 0.097 / 0.066, site join 0.400 / 0.385 / 0.211.
PostgreSQL, client CPU: new issue 0.689 / 0.404 / 0.176, widest 0.711 / 0.737 / 0.493, team member 0.154 / 0.157 / 0.076,
level 0.170 / 0.237 / 0.122, site join 1.001 / 0.556 / 0.332; statements within 3 of SQLite, same digests.
So on big writes the fused form saves statements, not CPU: CPU follows the rows, and `level` on PostgreSQL got no cheaper.

Team projects, statements: new issue 446 (2,057 rows) -> 109 (28 rows); team member 113 -> 74; level 255 -> 103;
site join 187 (2,067 rows) -> 139 (226 rows). **Reference alone made the site join worse: 710 statements**, because the
cascade looks up dependents one changed object at a time; two batched statements a round bring it to 167, fused 139.

Confluence, 100 pages, `all` (statements): new page 392 -> 298 -> 280; page away 929 -> 855 -> 840; site join
2,146 -> 2,127 -> 2,110; restrict 10,095 -> 10,155 -> 9,912; team join 953 -> 1,059 -> 1,055 (columns: now, reference,
fused). **Almost nothing**: the page tree is a recursive group solved one page at a time, 101 pages x about 20
statements (RUN trace). The compiled graph is not its cost; solving the tree level by level is.

HEAD (3a only) with reference: new issue 466 -> 195 statements, but widest join 11,409 -> 11,567 and narrow 1,791 -> 1,794:
the gain comes with 3b, not before it.

## Ordinary boolean schemas (RUN, `tests/fga_schemas`; copy families now -> reference; strata -> levels)

boolean_wildcards 5 -> 0 (2 -> 2); demorgans_law_1 2 -> 0 (1 -> 1); demorgans_law_2 4 -> 0 (6 -> 4);
demorgans_reverse 3 -> 0 (5 -> 4); owc_star_ttu 4 -> 0 (1 -> 1); star_admitting_intersection 4 -> 0 (6 -> 4);
heterogeneous_tupleset 4 -> 3 (3 -> 3); userset_over_derived 6 -> 4 (3 -> 3); wildcard_userset_cross 5 -> 3 (4 -> 3).
What stays is a grant written ON the boolean relation (`viewer: [user] but not banned`): its stored tuples need a home.
Schemas without `and` / `but not` do not change.

## 1. Operands by reference

- Pure references `x` and `x from p` in an `and` / `but not` compile to the reference forms that boolean operands use today.
  A change of `x` reaches its readers by the existing dependency tables, plus one new entry, "same object".
- Kept as today: a direct grant on the boolean relation; `x from p` where `p` admits `T:*`; schemas with object wildcards.
- No closure rule changes: every node in the graph is still closed, none is special. So none of TK-351's four conditions
  arises (whole-object work on a direct edge into a copy; a change of any node, `*` included, with an edge into a copy;
  the walk through `*` for usersets; exemptions in the checker, verifier and bulk builder).
- Check cost: unchanged (READ: a stored boolean relation is still one edge probe plus its residue).
- Patch: 45 lines in, 7 out, four files (`patch1.py`).

What it breaks:
- **Public checks on copy families**: already answered False; with none they have nothing to hide. `lookup_reverse` drops
  a filter. Tests that name `viewer.0` and 11 compiled snapshots change (goldens: a deliberate regeneration); 36 test and
  conformance files mention copies (READ, grep), not all depend on them.
- **Invariants checker / bulk build**: unchanged code; `_live_keys_of` and its bulk twin had to learn that an operand may
  be an ordinary relation (done in the patch).
- **Existing 0.1.x stores**: must not be opened with the new compile, the copies would be orphans. Upgrade in place is
  7 plain SQL statements, no re-evaluation: delete edges into copies, delete the copies, lower the reference counts, drop
  nodes nobody uses. RUN on both Jira sites: edges, residues and nodes (with counts) equal to a fresh build; 1.81 and
  6.69 CPU s. Needs a stamp of the compile form in the index store; without it, `rebuild_index`. NOT tried on PostgreSQL.
- **Lean model**: `LeafRules` (rules that write copies) has no job for these operands. The per-person evaluation already
  reads an operand through the ordinary check when it names a relation on the same object (`graphRecR`, computed operands:
  READ), so that half moves closer to the model; `x from p` in a boolean relation has no proof today for a reference. The
  delta map changes (own key by copy -> reader by operand). Until done: a gap entry in CORRESPONDENCE section 7, and the
  conformance state comparison, which compares copy rows since 2026-09-05, goes red. This is the largest cost.

## 2. Evaluating a group of chained relations in one step

Relations of one object that read each other are evaluated together from one set of reads, in order, in memory; each is
still stored. Recursion stays a group of its own. A changed inner relation no longer sends its rows round the outbox to
the same object. Semantics and rows unchanged. Costs: a prototype of 150 lines; the model's "one stratum at a time" order
needs a lemma that the merged step equals the strata in order; every scheduled object evaluates its whole group, also when
an inner relation did not change (seen as `level` CPU not falling on PostgreSQL).

## 3. Fewer copies in other ways

- One copy per operand group: superseded, there are no copies left. REASONED.
- **Fold** (`fold.py`): Jira 8 helpers written out where used, 13 stored boolean relations -> 5. Confluence 5 helpers,
  16 -> 11, and 1,000 fewer rows of 211,133: not worth it there. A check of a folded name must evaluate the formula (a
  fixed number of probes, REASONED, not measured); listing it is no longer answer-sized. So only for a relation the
  schema marks internal. The compiler cannot know that nobody asks.

## 4. A compiled read plan

`compiled_read.py` builds one SELECT for the 8 `and` / `but not` relations of a ticket: the plan's (parent relation, parent type, target)
triples are constants, the objects and the person are parameters. RUN, against the cascade's own reads for the same
objects, same (person, operand) facts, 340 pairs over 60 runs per database:

| objects | cascade reads now (batched) | compiled | SQLite CPU ms | PostgreSQL client CPU ms |
|---|---|---|---|---|
| 1 | 7 statements | 1 | 0.81 | 0.24 |
| 8 | 7 | 1 | 1.32 | 0.35 |
| 40 | 10 | 1 | 3.69 | 0.79 |

PostgreSQL server for one object: planning 0.95 ms, execution 0.37 ms. Plain SQL, the same text on both.
Not joined to a write: the prototype proves the reads, not a full cascade on them. A whole-object evaluation (a new
parent, a level change) also needs the people of the smallest operand; that is a second fixed statement (REASONED).

Floor for "team member" on a big project (REASONED from the trace: 22 statements of the raw edge write, 43 of the
cascade over 2 levels): per level 1 mapping read, 1 compiled read, 1 insert of edges, 1 of outbox rows, 1 of counts, on
removal 1 node cleanup, so about 10 to 12 for the cascade, and about 6 for the raw write if its 22 are folded the same way.

## Correctness evidence (RUN, SQLite)

- Reference alone, on 3a+3b: named scopes 34 passed; scope fuzz, recursion cascade and solve 42 passed.
- Reference + batched dependents + fused + everything else (`RpMAGZN`): boolean matrix and lookup oracle 72 passed; hypothesis 40 passed, 2 failed;
  recursion and scope fuzz 39 passed, 3 failed. No failure is a wrong answer: two hypothesis tests count how often the
  generator draws a copy-name shape that no longer exists (4 of 180, floor 5); one test expects a named exception where my
  prototype raises a bare assertion; one sabotage no longer bites because of step 4 (it fails without my changes too);
  one is the count floor below.
- Fused with reference, random batches against the oracle, the rows of the whole-object cascade and a full audit after
  each batch: general seeds 0-89, 584 batches, and recursive 0-24, 200 batches: 0 failures. More seeds: general 100-219, 784 batches, 0 failures; recursive 30-59, 240 batches, 0
  failures.
- SABOTAGE: "same object" entry dropped: 5 of 40 fuzz seeds red (wrong denies) and a directed witness gives
  1 stale ALLOW. "through the parent" entry dropped: **the 40 fuzz seeds stay green**; the directed witness
  (`witness.py`) goes red with 2 stale ALLOWs (a person banned, a member who left) and 1 wrong deny. So 1 must ship
  with a directed test; the random one does not guard it.
- Found and fixed on the way: the first fused form split a recursive group (3 tests red).
- `test_tk349_named_scopes` with fused: 20 of 34 red, because it asserts which keys are scheduled (`alias` no longer is);
  its answers are covered by the fuzz. Those pins need rewriting if 2 ships.
  `test_several_writes_before_one_catch_up` fails its count floor only (13 named against 15).
- The three `test_matrix_4way_boolean` tests refuse to run without a copy family; a private copy without that line passes.

## Order

After 3b: 3 (batched dependents), then 1 with the upgrade stamp, then 2, then 4. 1 without 3b and 3 is a loss on wide
writes. The Confluence tree needs a level-by-level solve, a separate item.

## Not done

- No PostgreSQL test run (only the write benchmark, digests equal), no 1,000-issue world, no measurement of a folded check,
  no fused audit path (the audit is per relation), no fallback test with object wildcards beyond the fuzz's schemas.
