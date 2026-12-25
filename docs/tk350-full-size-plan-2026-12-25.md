# The graph index at full size: what to store, in what form, and in what order to build it (TK-350, 2026-12-25)

> **ACTIVE-PLAN**, session 2026-12-23a. Rows: `TK-350` (form), `TK-28` (builder), `TK-351`, `TK-266`, `TK-349` (the write path, planned elsewhere).
> Corrections are appended dated at the top. Nothing in `src/`, `tests/`, `tasks/` or `formal/` changed.
> Labels: **RUN** (executed for this note, literal numbers), **READ** (first-hand, in the code or in the named report), **REASONED** (argued, not run).
> Scripts and raw output: `docs/evidence/tk350-full-size-plan-2026-12-25/`. Base `b15243b`, SQLite 3.55, PostgreSQL 16, Python 3.13, pyroaring 1.2.0.
> Worlds: `benchmarks/atlassian_scale_gen.py`, 1,000 people, f=1.0 unless said. CPU seconds are from a shared machine (load 5 to 8): read them as sizes, not as timings.
> Inputs read: the two measurements of this session (counts; streaming builder), `docs/tk350-smaller-closure-2026-12-24.md` (branch `wt/col`),
> `docs/graph-index-redesign-2026-12-24.md` with its corrections, `docs/graph-columnar-2026-12-24.md`, the `TK-349` plan section 11 (branch `wt/glue3`) and three
> reports on the fastest write path (algorithm, compiled schema, profile; scratch notes of this session). **The plan `docs/tk349-fastest-glue-plan-2026-12-25.md` did not exist
> when this was written**, so section 4's seam is stated here for it to take or correct.

## 1. Answer

**Store every pair of today's closure, in a new form: one row per (subject, 4,096 object ids) and one row per object, each holding a compressed set that is
updated in place. No table of recent changes and no merge.** Open Jira at full size, 4,527,357,990 pairs, is **2.97 GB on PostgreSQL and 1.95 GB on SQLite**
(RUN, built and loaded whole), against 548 to 610 GB as rows. A check is one statement that fetches one row of about 40 bytes: 7 to 9 microseconds of client
CPU and about 20 on the server (RUN), as fast as today's 35 and far under the 536 of sorted blocks.

1. **Nothing is cut out of the graph.** Every node stays closed, every declared relation stays stored, no node is special. Size no longer needs leaf sinks
   (`TK-351`) or unasked relations dropped, so their risks are not taken for it.
2. **Two forms, one per store, chosen when the store is built:** today's rows stay as they are, and stay the default; the new form is chosen for a large store.
   It is one form on both databases: plain tables, values packed and unpacked in Python, no extension.
3. **The builder is replaced by the streaming one** (another agent's prototype, checked against the shipped builders on 1,331 random stores, READ): one core,
   under 650 MB, 63 to 377 CPU seconds per world here (RUN, with this note's output). It also gives Confluence its first bulk build.
4. **What waits for the write path (`TK-349`):** only the writes of the new form. The builder, the tables, the reads and the checks of the form do not wait.
5. **No columnar database.** The best one measured (ClickHouse) would be 3.5 to 4 GB with a 9.5 ms check and no shared transaction (READ, `wt/duck`).
6. **The smallest prototype that can still kill this** is section 10: real shipped writes with their counts mirrored onto the new rows, on both databases,
   with two writers. What section 3 measured used made-up changes without path counts.

## 2. What is stored, and what it weighs

| | Jira open | Jira scoped | team tenant | Confluence |
|---|---|---|---|---|
| pairs (RUN; equal to the two other counts of this session) | 4,527,357,990 | 3,444,316,657 (READ) | 515,221,356 | 87,406,978 |
| rows per object / rows per (subject, 4,096 ids) (RUN) | 20,728,548 / 4,280,898 | not run | 4,860,936 / 219,549 | 7,605,422 / 1,235,333 |
| pairs on SQLite, whole file (RUN) | 1.95 GB | not run | 0.23 GB | 0.55 GB |
| pairs on PostgreSQL, tables and indexes | **2.97 GB (RUN)** | about 3 GB (REASONED) | about 0.6 GB (REASONED) | about 1.0 GB (REASONED) |
| nodes and residues in today's tables, PostgreSQL (REASONED from RUN bytes per row, counts report) | 5.0 GB | 4.7 GB | 1.0 GB | 2.1 GB |
| **graph index on PostgreSQL, all of it** | **about 8 GB** | about 8 GB | about 1.6 GB | about 3 GB |
| the same pairs as today's rows, PostgreSQL (READ, builder report, REASONED there; scoped REASONED here at its 135 bytes per pair) | 610 GB | about 465 GB | 70 GB | 12 GB |
| build: CPU seconds / peak memory (RUN, into SQLite) | 377 / 640 MB | not run | 63 / 308 MB | 155 / 500 MB |

- PostgreSQL, Jira open (RUN): the per-object table 2,209,775,616 bytes, the per-subject table 758,882,304. The other PostgreSQL cells take its 107 and 177 bytes per row.
- **Stored:** every pair with its direct count and path count; all nodes; all residues. **No longer stored:** nothing an answer or a removal needs. Not stored
  per pair any more: the surrogate key, the store id, and the `derived` flag, which is a property of the object's relation (READ, `src/zanzibar/graphindex/models.py::Edge`).
- **Leaf nodes of boolean rules stay** until the write path decides otherwise. If it compiles operands by reference (its own option, 37 and 25 copy relations to 0, READ),
  2.16 billion of open Jira's pairs and 12.7 of 21.1 million nodes go without any work here. This plan does not depend on it and must not block it.
- **Unasked relations stay.** Dropping them would save half again, and a check of a dropped relation would be worked out at read time: not a fixed cost. No.
- **After this the node table is the largest part** (3.3 GB of open Jira's 8). Shrinking it means numbering nodes by (relation, object number). That reaches into every
  write, so it is last on the list and built only on a measured need.
- The outbox row per pair is already gone at `b15243b` (READ, `src/zanzibar/graphindex/bulk_build.py`: one `SNAPSHOT` row).

## 3. The form, and why this one

Three tables, no foreign keys (two foreign key checks and three indexes cost today's rows 16.6 microseconds per pair on PostgreSQL, READ), wide integer keys:

- `zanzibar_reach_out(subject_id, chunk, body)`, key (subject_id, chunk): everything the subject reaches among object ids `chunk * 4096` to `chunk * 4096 + 4095`.
- `zanzibar_reach_in(object_id, chunk, body)`, key (object_id, chunk): every subject that reaches the object, in pieces of 65,536 subject ids.
- `zanzibar_index_form(store_id, pairs, compile)`: one row per store saying which form its pairs have (and which compile form, for the write path's use). No row means today's rows.
- **A body** holds the set of ids, then only where needed: the set with a direct edge (left out when it is none or all), and for members whose direct or path
  count is above 1, the counts in binary across further sets. Each set is written as the smaller of its roaring bytes and its deflated bit string. An empty row is deleted.
- **Path counts are exact and cost almost nothing:** 6,069,105 of 4.5 billion pairs are above 1, the largest is 4 (READ). The limit `src/zanzibar/graphindex/core.py::MAX_PATH_COUNT` stays.
- **Node ids stay those of `zanzibar_node`**, strings behind them, in any order. The builder numbers one object's nodes together, as single writes already do.

**Why rows updated in place, not sorted blocks with a table of changes** (`wt/col`, 0.29 bytes per pair but 536 microseconds per check):
a reader fetches whole rows in one statement, so there is no second source to miss, no merge to race a writer, and no lemma "a merge changes no answer".
The row is addressed by arithmetic, not by a search, and unpacking 40 bytes is cheap. Its price is that a write reads a row, changes it and writes it back.

**What that price is (RUN, PostgreSQL, the full-size open Jira store, changes of 10,962 pairs = 21 nodes with wide audiences; made-up changes, no counts):**

| write | rows written | statements | CPU s, client + server | log, right after a checkpoint | log, full page writes off |
|---|---|---|---|---|---|
| new issue, its nodes numbered together | 1,021 | 6 | 0.03 | 8.9 to 11.5 MB | 0.31 to 0.34 MB |
| the same pairs, nodes scattered by relation | 10,974 | 41 to 62 | 0.29 to 0.43 | 87 to 110 MB | 3.7 to 4.0 MB |
| one person gains 432 objects | 843 | 415 (not batched) | 0.03 | 9.0 MB | 0.23 MB |
| one person gains 3,000 objects | 5,178 | 2,188 (not batched) | 0.13 to 0.16 | 57 MB | 1.48 MB |

- Today's rows, other world (READ, `wt/col`): a new issue of 3,999 pairs logs 1.23 MB, 8.7 MB right after a checkpoint; a team member of 432 pairs 0.13 MB.
- **So one object's nodes must share a row on the subject side:** ten times fewer rows and pages. Numbered that way the sets no longer form runs, and roaring alone
  grows 16 times; with the deflated bit string it is 1.3 times the bytes and twice the rows (RUN, one tenth of open Jira, 40 people: 1,753,570 bytes by relation,
  27,812,003 by object, 2,275,951 by object deflated). Expect the per-subject table at about 1.3 GB, not 0.76 (REASONED). Section 2's sizes are with ids by relation.
- **Reads (RUN):** everything one person reaches, 4.2 to 5.6 million nodes: one statement, about 4,000 rows, 0.40 to 0.57 MB, 4 to 5 ms of client CPU. Who reaches an object: 1 row, 15 to 340 bytes.
- **A store of moderate size keeps today's rows.** Up to about 50 million pairs they cost at most 6 GB on PostgreSQL, every tool can read them, and nobody has to
  convert. Past that, build the store in the new form. Confluence as generated (87 million) is either; build it in the new form, since restricted pages of 5% make it 164 million (READ).

## 4. How each operation works

**The seam, shared with the write path.** One interface, two implementations (rows, sets), behind which every statement on pairs lives: `get(pairs)`, `out(subjects)`,
`into(objects)` (whole sides with counts), `apply(changes) -> flips` where a change is (subject, object, change of direct count, change of path count),
`drop_node`, `load(stream)`. The write path being built already reads sides first, works in memory and writes once (READ, `TK-349` plan section 11; a prototype
of the whole write in memory left identical rows on the writes it measured). `apply` is that last step. Today 67 lines in four modules mention `Edge.` (RUN, grep, comments included: `core.py` 35, `wildcard.py` 16, `invariants.py` 10, `processor.py` 6).

| operation | statements on the new form | where a stale ALLOW could hide |
|---|---|---|
| check | 1 to resolve node ids (as today), then 1 that fetches the rows of all probes: at most 4, plus up to 4 per declared seed relation, fixed by the schema (READ, `wildcard.py::WildcardIndex._check_internal`). A boolean relation adds its residue read, as today | a bit left set (below); a chunk worked out wrongly for an id at a boundary |
| what can X see | 1 for X's rows (all of X's reach, 0.4 to 0.6 MB at full size), then names by id in pieces of 900, or a range of `zanzibar_node` when the answer is dense | the second statement sees a later moment on PostgreSQL. Safe only because a node id is never given to a second name (READ, `models.py::Node`, `sqlite_autoincrement`, TK154); a name that is gone drops out |
| who can see Y | 1 for Y's rows, then names as above | the same; and the two tables disagreeing, since a check reads the other one |
| write (user edge u to v) | under the store lock: `into(u)`, `out(v)`, the rows of the rectangle; counts added in memory as today (paths to u times paths from v); 1 multi-row upsert per table and 1,000 rows; outbox rows, node counts and residues as today | a lost update when two writers change one row; `ParanoiaGuard` not told the pairs, since it watches ORM rows (READ, `TK-349` plan) |
| write (boolean relation) | the processor's reads become `into(object)`: one row gives everybody on the object, where today it is one probe per person | none new: the answers are re-evaluated, not counted |
| removal | the same with negative changes; a member leaves a set when its path count reaches 0 | a count lost when a row is packed again leaves the member in for good |
| merge | none | none |
| build, rebuild | section 6, one transaction | a reader of an older library version (section 7) |

**Invariant checks.** (1) The existing I1 to I12 read pairs through the seam. (2) New: the two tables say the same pairs with the same counts; every id in a body is a live node
of the store; no empty row; counts only on members. (3) The delta-scoped verifier re-reads each changed pair from BOTH tables after a write: 2 statements.
(4) Whole store: run the builder into a comparing sink and compare row by row with what is stored, about 380 CPU seconds for open Jira (REASONED from the build).
Today's whole-store audit cannot run at that size at all.

## 5. Locks, rollback, snapshots

- **Everything commits in the consumer's transaction:** ordinary tables, ordinary statements. A rollback restores both tables together.
- **PostgreSQL:** writers already queue on `src/zanzibar/graphindex/core.py::ReachabilityIndex._lock_store`. Every read-change-write of a row must come after it, never before.
  A check is one statement, so `READ COMMITTED` gives it one moment. No statement may hand set contents to a later statement for a decision, except names (section 4).
- **SQLite:** a writer that read before another writer committed fails with a busy error instead of overwriting (as today); a reader's transaction sees one moment.
- **Bloat:** a row rewritten on PostgreSQL leaves a dead version until autovacuum; not measured here (kill rule 3).
- **Full page writes:** the first change to a page after a checkpoint logs the whole page. That is the 9 to 110 MB above, and it is why rows per write is the number to keep down.

## 6. The builder

The streaming builder (READ, its report; prototype `sb.py` in the evidence folder, unchanged): integers for names; objects in dependency order; one roaring set of
subjects per node; `and` / `but not` as set operations per object; counts in binary across sets; a fixpoint only inside a real cycle; the per-subject direction
built in pieces of 65,536 ids without a sort. It hands over one object at a time, so the per-object row is its natural output and the per-subject rows one more sink (RUN here).

- First it writes **today's tables** and replaces `bulk_build.py` and `bulk_backfill.py` (1,174 lines): same rows, a few hundred MB instead of 432 bytes per pair, and Confluence no longer falls back to one tuple at a time.
- Then the same builder gets the new form as a second sink. Node ids: dense, one object's nodes together, the sequence moved on after the build.
- **Open:** node ids are 32-bit on PostgreSQL and never reused, so about 100 full rebuilds of open Jira in one database use them up (REASONED). The new tables take wide
  keys from the start; widening `zanzibar_node.id` is a written upgrade step for the release that needs it.
- Not done by anybody yet: a full-size build into PostgreSQL in ONE transaction (here: built into SQLite, then copied, 25 million rows); two shapes that fall back on purpose.

## 7. Published 0.1.x stores

1. Upgrade the library, run `SQLModel.metadata.create_all(engine)` once (three new tables). An existing store has no form row, so it stays in today's rows and nothing else changes.
2. To move a store: `rebuild_index` with the new form, from the tuples, in one transaction; replicas see the `SNAPSHOT` row the outbox already writes.
3. **The trap:** a process still on 0.1.x that opens a store in the new form finds no edge rows. Its reads deny everything, which is safe; its WRITES would add rows nobody reads.
   So a last 0.1.x release must learn to refuse a store that has a form row, and the steps must say: every process on that release first, then build.

## 8. Lean

The storage form is below the model: no modelled algorithm changes, and with no merge there is no new statement to prove. Owed: the state extractor
(`formal/conformance/extractor.py::extract_sql_state` reads `Edge` rows, READ) reads through the seam, so the conformance comparison runs on both forms; a paragraph in
`formal/CORRESPONDENCE.md` on the representation; its anchors follow any renamed function. The builders are pinned by tests, not by Lean (READ, builder report).
What does move the model is the write path (`TK-349`), on its own plan.

## 9. The other two engines at full size

- **Set engine.** Checks and memory hold (102 and 369 microseconds, 4.3 to 4.7 GB steady, about 10 GB at load; READ, `docs/tk314-scale-results-2026-12-06.md`). Lookups do
  not: 317 to 565 s per person, because `lookup` walks everything a subject reaches and filters afterwards. **Yes, the roaring evaluator's method over sets held in
  memory would fix it** (REASONED): it evaluates one relation by set operations over object numbers and takes 0.02 to 0.40 s at full size while reading from the database (READ,
  `docs/roaring-check-cost-2026-12-24.md`); the evaluator reaches its store through about a dozen read methods of `src/zanzibar/bitmapengine/storage.py::BitmapView`, so an
  in-memory object with those methods, filled from `RelationTuple`, is the whole job. The cost is independence: both engines would then share one lookup evaluator, so
  at full size a lookup's answers must be sampled against the set engine's own `check`, which shares nothing with it.
- **Roaring engine.** It loads both sites. A check is 14 ms (Jira) and 9 to 142 ms (Confluence, by page depth) with one statement per relation; fetching one object's
  rows in one statement gives 4 ms and 4 to 29 ms (READ). That change is on branch `wt/fast` (`c96abc5`). Still owed: one statement for the whole way up a deep page
  tree (a stored list of ancestors), and the heaviest Confluence lookups (0.67 s against a limit of 0.5).

## 10. Build list, in order

| # | what | size | waits for | tests and deliberate breaks |
|---|---|---|---|---|
| 0 | **Prototype, outside the package** (`benchmarks/`, one test file): random histories of 60 writes through the SHIPPED index, each write's net changes with counts mirrored by `apply` onto the two tables; all pairs and counts compared in both directions after every write; SQLite and PostgreSQL; two connections writing one store; log bytes and CPU of the four real writes of `wt/col` section 3 | S, 400 lines | nothing | breaks: count lost on repack, one table not written, chunk off by one at a boundary, row not deleted when empty, the store lock removed (the two-writer test must go red) |
| 1 | Streaming builder into today's tables, replacing both bulk modules | M | nothing | row identity with the shipped builders on the corpora of `tests/test_bulk_build.py` and random stores; the page graphs that need 6 or 7 rounds (the ordinary generator misses a fixpoint cut short, READ); its seven breaks |
| 2 | The seam: every statement on pairs behind one interface, rows only, no change in behaviour or in statement counts | M to L | `TK-349` steps 3a, 4 and 3b merged (same files) | the statement pins stay equal; no new test |
| 3 | The three tables, the form row, reads on the new form (check, both lookups, the processor's reads), the builder's second sink, the invariant checks of section 4 | L | 1, 2 | the validation matrix and the lookup oracle on both forms; breaks of row 0 again inside the package |
| 4 | Writes and removals on the new form through `apply`; `ParanoiaGuard` told the pairs | L | 2, 3 | the stateful hypothesis machine on both forms; the PostgreSQL leg; fuzz workflow dispatched on the branch |
| 5 | Full-size runs of all three engines on both sites and the team tenant, recorded; the refusal in a last 0.1.x release; the written upgrade steps | M | 4 | oracle samples at full size with enough ALLOW answers (11 of 1,290 Confluence samples were, READ) |
| 6 | Set engine lookups from the roaring evaluator over memory | M | nothing | lookup oracle; sampled against the set engine's check |
| later | nodes numbered by (relation, object number); widening node ids; each distinct audience stored once (`TK-352`) | L each | a measured need | |

## 11. Expected at full size, and what kills the plan

Expected on PostgreSQL after row 5: open and scoped Jira about 8 GB each, team tenant about 1.6 GB, Confluence about 3 GB; a build of 5 to 10 CPU minutes plus the
load; a check of 2 statements and well under 1 ms; a new issue about 1,000 changed rows on top of what the write path costs by itself.

1. **Row 0 finds a wrong pair or count that follows from the form** (not from a slip in the prototype): stop, and fall back to sorted blocks with changes (`wt/col`), which has a passing history test.
2. **A real write costs more than 3 times today's rows in log bytes or CPU** with one object's nodes together: use a table of changes for the per-subject side only.
3. **Dead row versions:** if 200 writes without a vacuum more than double the two tables on PostgreSQL, the same fallback.
4. **A check over 1 ms of CPU** on either database once seeds and stars are in: stop (it is 0.03 ms now for one probe).
5. **Row 2 changes statement counts or needs the processor rewritten:** the seam is in the wrong place; settle it with the write path's plan before row 3.
6. **Size:** the per-subject table needs at worst one bit per (subject, node): 2.6 GB here, but 260 GB with 100,000 people who see most of 1,000,000 issues. That tenant
   needs each audience stored once (`TK-352`), not this. Only 1,000 people were ever measured.

## 12. Limits of this note

- The write table is made-up changes on a real full-size store: no path counts, no residues, no node rows, no outbox. Row 0 exists to replace it.
- Jira scoped was not built here. PostgreSQL sizes other than open Jira are REASONED. Sizes are freshly built; nothing was measured after many writes.
- The bodies measured hold the set, the direct set and the count sets as plain roaring bytes; the deflated form was measured on 40 people at one tenth size only.
- Object-by-object numbering was sized on the per-subject side only. Seeds, stars, usersets and wildcard nodes were built but not read back through a check.
- The server's share of a check is read from a clock that ticks every 10 ms, over 2,000 checks: about 20 microseconds, not better known.
- Synthetic worlds, flat groups, one seed, 1,000 people. No test suite was run: this note adds documents and evidence only.
