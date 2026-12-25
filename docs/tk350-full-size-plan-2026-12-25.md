# The graph index at full size: what to store, in what form, and in what order to build it (TK-350, 2026-12-25)

**Correction 2026-12-25:** the prototype files this plan calls `benchmarks/closure_*.py` are kept in `docs/evidence/tk350-full-size-prototype-2026-12-25/code/` (their README says how to run them).

> **ACTIVE-PLAN**, session 2026-12-23a. Rows: `TK-350` (form), `TK-28` (builder), `TK-351`, `TK-266`, `TK-349` (the write path, planned elsewhere).
> Corrections are appended dated at the top. Nothing in `src/`, `tests/`, `tasks/` or `formal/` changed.
> Labels: **RUN** (executed for this note, literal numbers), **READ** (first-hand, in the code or in the named report), **REASONED** (argued, not run).
> Scripts and raw output: `docs/evidence/tk350-full-size-plan-2026-12-25/`. Base `b15243b`, SQLite 3.55, PostgreSQL 16, Python 3.13, pyroaring 1.2.0.
> Worlds: `benchmarks/atlassian_scale_gen.py`, 1,000 people, f=1.0 unless said. CPU seconds are from a shared machine (load 5 to 8): read them as sizes, not as timings.
> Inputs read: the two measurements of this session (counts; streaming builder), `docs/tk350-smaller-closure-2026-12-24.md` (branch `wt/col`),
> `docs/graph-index-redesign-2026-12-24.md` with its corrections, `docs/graph-columnar-2026-12-24.md`, the `TK-349` plan section 11 (branch `wt/glue3`) and three
> reports on the fastest write path (algorithm, compiled schema, profile; scratch notes of this session). **The plan `docs/tk349-fastest-glue-plan-2026-12-25.md` did not exist
> when this was written**, so section 4's seam is stated here for it to take or correct.

> **Scope 2026-12-25 (e), owner's decision: no migration of an existing index; rebuild it from the tuples.** Owner, verbatim: "Hmm if by upgrade you mean migration, we can ignore that for now and
> require a rebuild from tuples, since that's probably the more efficient way to do it anyway". Section 7 opens with the procedure that follows; its older steps are kept as a record and are not to be built.

> **Correction 2026-12-25 (d), after a second independent check (section 15):** (1) **The upgrade steps were wrong.** The form needs an index on `zanzibar_residue`, a table every published database already has,
> and `create_all` never adds an index to such a table. A store moved by the old steps gave right answers, but its lookups of boolean relations cost with the site. Section 7 now gives the statement for each
> database, and building or opening the new form is refused without the index. (2) **Kill rule 2 is red for SIX writes of ten with full page writes on, PostgreSQL's default** (worst 24 times), and for two with them
> off. Only the second figure was given. Section 13 has both. (3) The group lookup's raw log is now in the evidence folder.

> **Correction 2026-12-25 (c), after an independent check of the prototype (section 14):** two parts of the design were wrong and are changed in place below.
> (1) **Node ids.** The builder numbered nodes from 1 on every build: a second store in the database failed, and a rebuilt store gave old ids to new names, which could show a caller a wrong
> name. It now takes ids from the database's own sequence, never twice (section 6). Without that, step 1 and the upgrade by `rebuild_index` were not safe to build. (2) **A lookup of one relation
> cost in proportion to the site.** A fifth table, `zanzibar_reach_where`, now names the chunks that hold an answer (sections 3 and 4). (3) One lookup is still not answer-sized, and never was:
> what the members of a group can see AS A GROUP (section 14, build list row 7). (4) Kill rule 4 stays red on PostgreSQL and is the owner's call. Section 13 holds the figures of the changed code.

> **Correction 2026-12-25 (b), after building the prototype (section 13):** the form works at full size on both databases. Four things in the text below changed.
> (1) Counts are stored once, in `zanzibar_reach_in`; `zanzibar_reach_out` is a plain set (section 3 had them in both). (2) A fourth table, `zanzibar_reach_family`, is needed, or "what can X see"
> reads everything X reaches (section 4). (3) Nodes and residues are now measured, not estimated: open Jira is 9.74 GB on PostgreSQL, not about 8 (sections 2 and 11).
> (4) The remedy in kill rule 2 is on the wrong side: the dear write is the per-object table's.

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

Five tables (the plan first had three; the prototype added `family` and `where`) and one index on the existing `zanzibar_residue` (section 7, step 2), no foreign keys (two foreign key checks and three indexes cost today's rows 16.6 microseconds per pair on PostgreSQL, READ), wide integer keys:

- `zanzibar_reach_out(subject_id, chunk, body)`, key (subject_id, chunk): everything the subject reaches among object ids `chunk * 4096` to `chunk * 4096 + 4095`.
- `zanzibar_reach_in(object_id, chunk, body)`, key (object_id, chunk): every subject that reaches the object, in pieces of 65,536 subject ids.
- `zanzibar_reach_family(store_id, chunk, type, predicate, body)`: which ids of a chunk of 4,096 are nodes of one relation.
- `zanzibar_reach_where(subject_id, type, predicate, block, chunks)`: in which of 60 neighbouring chunks the subject reaches a node of that relation, one bit each in a plain integer, so that
  the one statement of a lookup can pick its rows. Kept for every relation a lookup can ask for, not for the leaf relations of boolean rules.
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
| what can X see, one relation | 1, which reads the chunks named by `zanzibar_reach_where` and, by full key, the two rows of each: every chunk read holds an answer. Then names by id in pieces of 900, or a range of `zanzibar_node` when the answer is dense | the second statement sees a later moment on PostgreSQL. Safe only because a node id is never given to a second name (READ, `models.py::Node`, `sqlite_autoincrement`, TK154), and the builder must keep to that (section 6); a name that is gone drops out. A bit missing in `zanzibar_reach_where` hides an answer, a bit too many costs a read: neither can allow |
| who can see Y | 1 for Y's rows; past 900 subjects 1 more that keeps those of the relation asked for; then names as above | the same; and the two tables disagreeing, since a check reads the other one |
| write (user edge u to v) | under the store lock: `into(u)`, `out(v)`, the rows of the rectangle; counts added in memory as today (paths to u times paths from v); 1 multi-row upsert per table and 1,000 rows; outbox rows, node counts and residues as today | a lost update when two writers change one row; `ParanoiaGuard` not told the pairs, since it watches ORM rows (READ, `TK-349` plan) |
| write (boolean relation) | the processor's reads become `into(object)`: one row gives everybody on the object, where today it is one probe per person | none new: the answers are re-evaluated, not counted |
| removal | the same with negative changes; a member leaves a set when its path count reaches 0 | a count lost when a row is packed again leaves the member in for good |
| merge | none | none |
| build, rebuild | section 6, one transaction | a reader of an older library version (section 7) |

**Invariant checks.** (1) The existing I1 to I12 read pairs through the seam. (2) New: the two tables say the same pairs with the same counts; every id in a body is a live node
of the store; no empty row; counts only on members; `zanzibar_reach_where` is exactly what pairs and families say; no row of a node that is gone. (3) The delta-scoped verifier re-reads each changed pair from BOTH tables after a write: 2 statements.
(4) Whole store: run the builder into a comparing sink and compare row by row with what is stored, about 380 CPU seconds for open Jira (REASONED from the build).
Today's whole-store audit cannot run at that size at all.

## 5. Locks, rollback, snapshots

- **Everything commits in the consumer's transaction:** ordinary tables, ordinary statements. A rollback restores both tables together.
- **PostgreSQL:** writers already queue on `src/zanzibar/graphindex/core.py::ReachabilityIndex._lock_store`. Every read-change-write of a row must come after it, never before.
  A check is one statement, so `READ COMMITTED` gives it one moment. No statement may hand set contents to a later statement for a decision, except names (section 4).
- **SQLite:** a writer that read before another writer committed fails with a busy error instead of overwriting (as today); a reader's transaction sees one moment.
- **Bloat:** a row rewritten on PostgreSQL leaves a dead version until autovacuum; not measured here (kill rule 3).
- **Full page writes:** the first change to a page after a checkpoint logs the whole page. That is the 9 to 110 MB above, and it is why rows per write is the number to keep down.
  They are ON by default, so a log figure with them off leaves out what a default server logs, and one taken with them on right after a checkpoint is the worst case. Every comparison of writes gives both.

## 6. The builder

The streaming builder (READ, its report; prototype `sb.py` in the evidence folder, unchanged): integers for names; objects in dependency order; one roaring set of
subjects per node; `and` / `but not` as set operations per object; counts in binary across sets; a fixpoint only inside a real cycle; the per-subject direction
built in pieces of 65,536 ids without a sort. It hands over one object at a time, so the per-object row is its natural output and the per-subject rows one more sink (RUN here).

- First it writes **today's tables** and replaces `bulk_build.py` and `bulk_backfill.py` (1,174 lines): same rows, a few hundred MB instead of 432 bytes per pair, and Confluence no longer falls back to one tuple at a time.
- Then the same builder gets the new form as a second sink. Node ids: one object's nodes together.
- **Node ids come from the sequence behind `zanzibar_node.id`, in runs of up to 65,536 drawn while the build goes on** (`nextval` over a series on PostgreSQL, `sqlite_sequence` on SQLite),
  so no id is given twice, by a second store, a rebuild or a build rolled back. No lock: a writer of another store that draws in between only splits a run, and the builder goes on after the gap.
  The sequence is never set back. A build leaves at most 65,535 ids unused, and for a large store up to 131,072 more so that its users share one row (RUN and tested, section 14).
- **Open:** node ids are 32-bit on PostgreSQL and never reused, so about 100 full rebuilds of open Jira in one database use them up (REASONED). The new tables take wide
  keys from the start; widening `zanzibar_node.id` is a written upgrade step for the release that needs it.
- Not done by anybody yet: a full-size build into PostgreSQL in ONE transaction (here: built into SQLite, then copied, 25 million rows); two shapes that fall back on purpose.

## 7. Published 0.1.x stores

**Decided 2026-12-25 (e), replaces steps 1 to 4 below (REASONED; the whole procedure is still to be run, as a test of build row 3).** The tuples are the source of truth and the index is computed from them, so nothing in the index is moved:

1. Stop every process that uses the database. No old version runs beside the new one, so the last 0.1.x release of step 4 is not needed.
2. Drop the graph index's tables, and only those (`src/zanzibar/graphindex/models.py`). **Never drop** `zanzibar_relation_tuple`, `zanzibar_tuple_log` or `zanzibar_schema_record`: they are the source.
3. `create_all`: the tables are new, so they come with every index and key, the residue index and the composite foreign keys included.
4. Build each store from its tuples in the wanted form. Dropped tables start their ids again, so no node id or outbox position kept from before may be used; build row 3 must say what happens to `zanzibar_index_cursor`.

**Limit:** an index written directly, without a `Store`, has no stored tuples to rebuild from; its owner must load it again.
The refusal to open the new form without its residue index stays: it is cheap and guards against a missed step.

**Corrected 2026-12-25 (d):** step 1 said that `create_all` adds "five new tables, one new index". It adds the tables only.

1. Upgrade the library and run `SQLModel.metadata.create_all(engine)` once, after `import zanzibar.store`. It creates the missing tables: the five of the new form, and for a database from 0.1.3 or older those that 0.1.4 added (`CHANGELOG.md`, "Upgrading", 4).
   It changes no table that is there. An existing store has no form row, so it stays in today's rows, needs no index, and nothing else changes.
2. **Only if a store in this database will use the new form: add the index by hand, once per database.** (A database whose tables were all made by the new library has it: there `create_all` makes the table and the index together.)

   SQLite:

   ```sql
   create index if not exists ix_zanzibar_residue_star on zanzibar_residue (store_id, relation, object_node_id) where stars <> '[]';
   ```

   PostgreSQL, as a statement by itself, NOT inside a transaction:

   ```sql
   create index concurrently if not exists ix_zanzibar_residue_star on zanzibar_residue (store_id, relation, object_node_id) where stars <> '[]';
   ```

   - On PostgreSQL this does not block writers, but it waits for transactions that are already open. **If it is broken off, an index of that name stays behind that no query uses, and running the statement again skips it.**
     Run `drop index concurrently ix_zanzibar_residue_star;` first, then the statement again.
   - On SQLite other writers wait while it runs. 3,000,000 made-up residues (open Jira has 2,581,154), one in 50 with a star, with nobody else in the database: 0.15 s on SQLite, 0.42 s on PostgreSQL, under 2 MB of index (RUN, `third/cost.log`).
   - The library older than the index goes on working beside it: 0.1.3 wrote to a store in the upgraded database and its answers were right (RUN, section 15).
   - **The library refuses to build or open a store in the new form when the index is missing, unfinished, or has another definition**, and the message holds the statement to run. A refused build changes nothing.
     A store in today's rows never asks. The build does not create the index itself: inside its long transaction that would stop the writers of every store in the database.
3. To move a store: `rebuild_index` with the new form, from the tuples, in one transaction, node ids from the sequence (section 6), so that an answer a caller still holds finds no name instead of a
   wrong one; replicas see the `SNAPSHOT` row the outbox already writes.
4. **The trap:** a process still on 0.1.x that opens a store in the new form finds no edge rows. Its reads deny everything, which is safe; its WRITES would add rows nobody reads.
   So a last 0.1.x release must learn to refuse a store that has a form row, and the steps must say: every process on that release first, then build (before step 3).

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
| 1 | Streaming builder into today's tables, replacing both bulk modules, **with node ids from the sequence** | M | nothing | a second store in one database; a rebuild from other facts gives no old id to a new name; two builders and a writer of a third store at once (PostgreSQL leg); row identity with the shipped builders on the corpora of `tests/test_bulk_build.py` and random stores; the page graphs that need 6 or 7 rounds (the ordinary generator misses a fixpoint cut short, READ); its seven breaks |
| 2 | The seam: every statement on pairs behind one interface, rows only, no change in behaviour or in statement counts | M to L | `TK-349` steps 3a, 4 and 3b merged (same files) | the statement pins stay equal; no new test |
| 3 | The five tables, the form row, **the residue index declared on the model, and the refusal to build or open the new form without it**, reads on the new form (check, both lookups, the processor's reads), the builder's second sink, the invariant checks of section 4 | L | 1, 2 | the validation matrix and the lookup oracle on both forms; the index missing, unfinished and wrongly defined, on both databases; breaks of row 0 again inside the package |
| 4 | Writes and removals on the new form through `apply`; `ParanoiaGuard` told the pairs | L | 2, 3 | the stateful hypothesis machine on both forms; the PostgreSQL leg; fuzz workflow dispatched on the branch |
| 5 | Full-size runs of all three engines on both sites and the team tenant, recorded; the refusal in a last 0.1.x release; the written upgrade steps, with the index statement | M | 4 | **the steps of section 7 run on databases made by the published wheels, and the result compared with a fresh database, table by table** (`closure_sets_check upgrade` does it now); oracle samples at full size with enough ALLOW answers (11 of 1,290 Confluence samples were, READ) |
| 6 | Set engine lookups from the roaring evaluator over memory | M | nothing | lookup oracle; sampled against the set engine's check |
| 7 | Lookups for a userset as the subject ("what can `group:x#member` see") by set operations over the stored rows, on both forms | M | 3 | the lookup oracle; today one check per object and boolean relation (section 14) |
| later | nodes numbered by (relation, object number); widening node ids; each distinct audience stored once (`TK-352`) | L each | a measured need | |

## 11. Expected at full size, and what kills the plan

Expected on PostgreSQL after row 5: open and scoped Jira about 8 GB each, team tenant about 1.6 GB, Confluence about 3 GB; a build of 5 to 10 CPU minutes plus the
load; a check of 2 statements and well under 1 ms; a new issue about 1,000 changed rows on top of what the write path costs by itself.

1. **Row 0 finds a wrong pair or count that follows from the form** (not from a slip in the prototype): stop, and fall back to sorted blocks with changes (`wt/col`), which has a passing history test.
2. **A real write costs more than 3 times today's rows in log bytes or CPU** (log bytes with full page writes on AND off; the first wording did not say which) with one object's nodes together: use a table of changes for the per-subject side only.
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

## 13. Results of the prototype (row 0), 2026-12-25

**RUN** unless labelled. **All figures of this section except the team tenant's are of the code after section 14's fixes** (the first version's are in this file's history at `62dec85`). Code: `benchmarks/closure_stream.py` (builder), `closure_sets.py` (tables, reads, `apply`), `closure_sets_check.py`, `closure_sets_scale.py`, `closure_sets_writes.py`.
Raw output: `docs/evidence/tk350-full-size-prototype-2026-12-25/`, the second version's in its folder `second/`, the corrections of section 15 in `third/`. Nothing in `src/` or `tests/` changed. The reads run the shipped code of `wildcard.py` and `processor.py` with only the statements on pairs replaced.

**Answer: go.** All of Jira (4,527,357,990 pairs) and all of Confluence (87,406,978) were built, asked and written to on SQLite and on PostgreSQL, and no answer differed.
Two kill rules went red as worded (2 and 4). This plan goes on in spite of both, for the reasons given below, which is PROVISIONAL: the owner has not ruled on either. **The store is ready before the write path is:**
the shipped Store needed 202 CPU seconds to add one person to a group in a Jira of 4,354 facts, so row 4 is worth nothing without `TK-349`.

### Is it right?

| compared | SQLite | PostgreSQL |
|---|---|---|
| small stores, read: every pair and count, checks and lookups against the shipped index, in both forms | 189 stores equal; 132,618 checks, 36,709 lookups | 38 equal; 32,350 checks, 7,964 lookups |
| the same stores against the oracle | 11,334 questions, 1,271 of them yes, 0 different | 2,280, 249 yes, 0 different |
| histories: the shipped index's net change applied to the sets, everything compared after every write, some writes rolled back | 156 equal; 8,940 writes, 1,042 rolled back, 36,679 changed pairs | 52 equal; 3,071 writes, 336 rolled back, 11,600 changed pairs |
| two connections writing the same rows, 80 transactions | not applicable | 0 wrong pairs with the store lock, 50, 56, 69 and 89 without it |
| a second store, a rebuild from other facts, a build rolled back | right, no id given twice | right; also two builders and a writer at once, 582 rows written by the writer meanwhile, up to 1,244 ids skipped inside a build |
| two builds one fact apart, the difference applied to the first (up to 45 million pairs, 13,537 changed) | 5 of 5 equal | not run |

Three small stores of four had rows cut to 8 to 64 ids, so 123 of the 189 crossed a row (before, almost none did); ids began at a random place, and a third had their runs of ids split.
Schemas the compiler refuses are left out of the counts. The oracle was asked at f=0.1 only 60 times on Jira (45 yes, all equal) and not at full size, where the roaring engine is the reference:

| full size | checks (allowed), different | random relations, different | lookups, different |
|---|---|---|---|
| Jira open, SQLite | 2,500 (1,731), 0 | 1,250 (280), 0 | 20, 0 |
| Jira open, PostgreSQL | 2,000 (1,382), 0 | 1,000 (194), 0 | 20, 0 |
| Confluence, SQLite | 2,500 (477), 0 | 1,250 (156), 0 | 20, 0 (6 of them empty) |
| Confluence, PostgreSQL | 200 (37), 0 | 100 (7), 0 | 20, 0 (6 of them empty) |
| each relation of an issue or page asked alone, both sites, both databases | | | 248, 0 (64 of them empty) |
| Jira team tenant, SQLite (first version) | 2,500 (1,443), 0 | 1,250 (59), 0 | 20, 0 |

**Deliberate breaks: 15 of 15 went red**, and the unbroken code stayed green: a path count lost on repack; a direct count lost; a removal that reaches one table; a chunk off by one at a boundary; an empty row kept;
a removed node left in its family; a node numbered twice; **ids numbered from 1 (on both databases)**; **a new chunk not told to `zanzibar_reach_where`**; **an emptied chunk left in it**; **a relation left out of it by the builder**;
**the star forgotten in "who can see Y"**; small audience differences forgotten; a bridge count above 1 dropped; an excluded subject ignored in a lookup. The sixteenth is the lock, above.
The id break was green at first: the check put the unbroken function back before it ran. Repaired, then red (`second/sab-numbers.log`).

### What it costs

| full size | Jira, SQLite | Jira, PostgreSQL | Confluence, SQLite | Confluence, PostgreSQL | team, SQLite (first version) |
|---|---|---|---|---|---|
| build, CPU s (client + server) | 702 to 808 | 491 to 496 + 416 to 421 | 262 to 271 | 194 to 215 + 142 to 154 | 97 |
| predicted (sections 2 and 6, pairs only, SQLite) | 377 | none | 155 | none | 63 |
| peak memory of the builder | 854 MB | 605 MB | 663 MB | 417 MB | 457 MB |
| whole graph index on disk | 4.93 GB | **9.85 GB** | 1.58 GB | **3.39 GB** | 0.97 GB |
| predicted | none | about 8 GB | none | about 3 GB | none |
| of it the four reach tables | 1.86 GB | 4.01 GB | 0.36 GB | 1.18 GB | 0.25 GB |
| of these `zanzibar_reach_where` | 31 MB | 116 MB | 17 MB | 64 MB | none |
| check through the shipped code, CPU ms (client + server) | 0.60 to 0.97 | 0.98 to 1.06 + 0.53 to 0.56 | 0.83 | 1.69 + 0.65 | 0.76 |
| the roaring engine's check, client ms | 1.5 to 2.0 | 1.7 to 2.1 | 419 | 430 | 1.3 |
| the statement on one pair alone, microseconds | 12 | 16 + 30 | 10 | 19 + under 50 | 9 |
| what can X see: answers; CPU ms, median | 909,916; 1,590 to 1,987 | 900,934; 1,373 + 1,715 | 30,982; 68 | 30,982; 100 + 90 | 5,719; 22 |
| the same for a relation with no answer (parent of an issue or page) | 0; 0.02 | 0; 0.2 + 0.7 to 2.0 | 0; 0.02 | 0; 0.1 + 0.7 | not run |
| the same for one with few answers (reporter; restricted editor) | 1,002; 20 to 36 | 992; 11 + 23 | 104; 1.7 | 104; 1.3 + 2.7 | not run |
| who can see Y: CPU ms, median (largest) | 1.0 (54) | 1.7 (81) | 0.2 (1.3) | 0.5 (1.7) | 0.2 (0.8) |

- Each PostgreSQL build ran in ONE transaction, which section 6 listed as done by nobody. The facts, the log and the roaring sets are extra: 1.07 GB for Jira, 1.21 GB for Confluence on SQLite.
- The machine was busier than in the first runs (load 4 to 6 on 4 cores), and the same build varied by a third between runs: read CPU as a size.
- The build costs more than predicted because it now also writes nodes, residues, references, families and the numbering by object. The node table is the largest part (4.12 GB of Jira's 9.85).
- The per-subject table with one object's nodes together is 1.31 GB on PostgreSQL; section 3 expected about 1.3.
- A check takes 3.7 statements on Jira and 4.6 on Confluence (name lookups and residue reads included), the same at f=0.1 and at full size.

**Writes.** Real shipped writes on a small Jira with 1,000 people, PostgreSQL, their net change put on today's rows and on the sets. Log bytes, today and sets; **bold: over 3 times**:

| write | pairs | full page writes OFF: done | OFF: undone | ON, right after a checkpoint: done | ON: undone |
|---|---|---|---|---|---|
| new issue: its project (it also opens a chunk: the dear case) | 4,980 | 1,682,496 and 1,143,032 | 287,944 and 800,048 | 6,902,856 and 3,514,440 | 587,800 and **2,868,216** (4.9) |
| new issue: its reporter | 7 | 2,528 and 3,880 | 7,744 and 1,872 | 20,040 and **79,120** (3.9) | 4,480 and **43,208** (9.6) |
| new issue: its assignee | 6 | 2,192 and 3,120 | 6,912 and 1,568 | 51,192 and 59,656 | 4,424 and **32,928** (7.4) |
| a person joins a group | 310 | 105,000 and 135,264 | 25,640 and **139,192** (5.4) | 855,064 and 288,744 | 39,936 and **307,552** (7.7) |
| a group loses its role | 54 | 3,064 and **11,944** (3.9) | 18,032 and 10,656 | 6,360 and **153,272** (24.1) | 196,720 and 252,112 |
| **all ten together** | | 2,141,552 and 2,250,576: 1.05 times | | 8,668,872 and 7,599,248: 0.88 times | |
| **writes over 3 times** | | **2 of 10** | | **6 of 10** | |

ON is PostgreSQL's default. Each of its figures was taken right after a checkpoint, which is the worst case: every page touched is then logged whole once. A server under steady load lies between the two (REASONED).
Why the sets lose there: taking pairs away marks a few pages in today's rows, while the sets change a few rows in each of several tables, and each page touched is 8 KB of log.

All ten writes together cost 196 and 220 ms of CPU (client and server) with full page writes off, 157 and 210 with them on; the issue's project 24 to 47 ms of client CPU on either side (off). The first version logged (off) 0.26 times today's bytes on
the same ten: its new issue did not open a chunk (217,864 bytes) and it had no `zanzibar_reach_where`. One issue in about 195 opens a chunk; the average is in the next line.

- **A new issue at full size** (4,911 to 6,127 pairs, 21 or 22 nodes): 1,016 subject rows, 8 statements, 24 ms of client CPU and 18 on the server, 474 KB of log on average over 200 of them (full page writes ON, no checkpoint forced)
  (first version: 27, 17 and 430 KB in the same test). It also writes 44 rows of `zanzibar_reach_where` on average: 2,600 to 4,000 for the one issue in about 195 that opens a chunk, 3 to 5 for the others.
  Every relation of it was then checked against the roaring engine for the people concerned, before and after taking it away: 0 of 5,580 different, nothing left behind.
- **A person who joins a group costs one row per object the group opens**, as today. On full Jira the median group reaches 19,117 nodes (0.6 CPU s, 29 MB of log, full page writes ON) and the largest 253,512 (5.6 CPU s, 339 MB, ON).
  That is a lower bound: it counts what the group's userset reaches, and on the small store the person's real change was 2.7 times that (1,462 against 542). No form with a row per object avoids this.
- **These two in both settings** were run at one tenth of Jira, a checkpoint first (RUN, `third/fpw.log`; not at full size): 200 new issues 483 KB each ON and 350 KB OFF; the median group (1,427 nodes) 2.0 and 0.29 MB, the largest (32,295) 40.6 and 6.4 MB.

### The kill rules

| rule | result |
|---|---|
| 1. a wrong pair or count | **not triggered** |
| 2. a real write over 3 times today's log or CPU | **Red in log bytes, in both settings. Full page writes ON (PostgreSQL's default), right after a checkpoint: 6 writes of 10 over 3 times**, the worst 24 times (a group losing its role, 153 KB against 6), then 9.6, 7.7, 7.4, 4.9 and 3.9; all ten together **0.88 times**. **OFF: 2 of 10**, a person leaving a group (5.4 times) and a group losing its role (3.9 times, 12 KB against 3 KB; new with `zanzibar_reach_where`, 1.8 times before); all ten together **1.05 times**. There and back, ON and OFF: the reporter 5.0 and 0.6 times, the role 2.0 and 1.1, the assignee 1.7 and 0.5, the issue's project 0.85 and 0.99, the group's member 0.67 and 2.1. CPU, all ten: 1.34 times ON and 1.12 OFF. **Going on is a PROVISIONAL call; the owner decides.** The case for it: the writes far over are small ones (at most 0.31 MB of log, except the undoing of an issue that opened a chunk, 2.9 MB), and the ten together cost about what they cost today. In CPU one write is over 3 times by itself, a person joining a group: 1 to 2 ms today and 5 to 8 on the sets, too small to weigh. Today's deletes also leave index work to vacuum that this does not count. The remedy named in the rule would not help: the bytes of the first are in the per-object table |
| 3. 200 writes without a vacuum double the tables | **Not at full size:** 200 new issues grew the two large tables by 0.02 MB of 1,309 and 0.13 MB of 2,558, the two small ones by nothing. On the smallest store the subject table went from 0.27 to 1.41 MB (twice, both versions), and in the first version with an unrelated transaction held open from 0.9 to 16.2 MB: the usual PostgreSQL warning about long transactions, for the upgrade notes |
| 4. a check over 1 ms of CPU | **Red as worded on PostgreSQL, and it stays red** (1.5 to 1.6 ms Jira, 1.4 to 2.3 Confluence, client and server), green on SQLite. **Going on is a PROVISIONAL call; the owner decides.** The case for it: the owner wrote "about 1 ms is fine" and that it may be slower than today, and this is not slower than today: the same shipped code on one PostgreSQL store takes 0.77 + 0.25 ms on today's rows and 0.61 + 0.20 on the sets (Jira at f=0.003), 2.02 + 0.68 and 1.50 + 0.55 (Confluence at f=0.05); before, only stores of f=0.00005 and 0.001 had been compared. At full size today's rows cannot be built, so there the comparison is REASONED. The count of statements is the same at every size (3.7 and 4.6), and the one on pairs is 0.03 to 0.05 ms of the total. The rest is the shipped read path: names to ids, residues, one round trip each. Getting it under 1 ms means fewer statements there, a separate job on either form |
| 5. the seam needs the processor rewritten | **not tested:** row 2 does |
| 6. size with many more people | **not tested:** only 1,000 people |

### What the prototype changed in the design

1. **Counts live only in the per-object rows.** A change of count that adds or removes no pair touches one table, and two copies cannot disagree.
2. **`zanzibar_reach_family`** and **`zanzibar_reach_where`**: which ids of a chunk are nodes of one relation, and which chunks hold any for a person. Without the first, a lookup of one relation names everything the person reaches;
   without the second it still reads and decodes all of it. 128,944 and 806,179 rows, 29 and 116 MB for Jira on PostgreSQL.
3. **A partial index on residues that hold a star**, `(store_id, relation, object_node_id) where stars <> '[]'`, which a published database gets only by its own statement (section 7). Without it the cost of a lookup grows with the store: every issue and page has a residue.
4. **Probes are single-key selects joined by `union all`.** The form `(subject_id, chunk) in (values ...)` changed its plan on SQLite once statistics existed and read all of the subject's rows.
5. **The builder numbers nodes when it writes them**, one object's nodes together. Dense: 21,055,304 nodes, highest id 21,055,338 in an empty database. The ids come from the database's sequence.
6. **A dense answer (over 5,000 names and a third of the relation) is named by one scan of the relation.** The relation's size is counted no further than three times the answers, so this stays bounded by them.
   Smaller ones are named 900 at a time, which is why Confluence's lookups take 25 to 53 statements.

### Go or no-go, by row of section 10

| row | verdict | why |
|---|---|---|
| 0 prototype | **done** | above |
| 1 streaming builder into today's tables | **go now, with node ids from the sequence** (the first version said go without it: wrong) | pairs, counts, the derived mark, nodes, residues and residue references equal to the shipped index on every store compared, entity numbers too where the shipped builder was the bulk one (otherwise it numbers names as they arrive); a second store and a rebuild in one database; under 900 MB. On PostgreSQL, rows that point at nodes must wait until the nodes are written (foreign keys) |
| 2 the seam | **go**, after the `TK-349` steps it names | the statements on pairs were the only thing replaced in the read path; the write side of the seam was exercised only from outside |
| 3 the new form: tables, reads, builder, audits | **go**, after 1 and 2 | full-size reads on both databases. Five tables with the form row, and one index on an existing table, refused when missing (section 7). A person's lookup follows its answers; a userset's does not (row 7) |
| 4 writes on the new form | **go, but only on top of `TK-349`** | `apply` is right, and cheap for an issue in CPU; in log bytes single small writes cost up to 24 times today's right after a checkpoint (rule 2). Decide there whether a big group's change is applied at once (seconds, hundreds of MB of log) or refused by the existing fan-out limit |
| 5 full-size runs, refusal, upgrade steps | **go**, after 4 | budget 10 GB of disk for Jira on PostgreSQL and 15 CPU minutes |
| 6 set engine lookups over memory | **no evidence here** | not touched |
| 7 lookups for a userset | **go, needed before the claim "every lookup is answer-sized"** | section 14 |
| later: nodes numbered by (relation, object) | **worth more than before** | nodes are 42% of Jira on PostgreSQL |

### Limits

- Jira scoped was not built in the new form. The team tenant was not built on PostgreSQL.
- Writes at full size were new issues, plus the size of a group join. Removing a wide role, moving a project or a page subtree were not written at full size.
- The net changes came from the shipped index on small stores, through triggers. No write path produces them for a large store yet.
- Atlassian stores answer yes rarely in the small comparisons (2 of 180 oracle questions); the yes answers there come from the other families and from full size.
- Locks were tried with two writers and one store. Readers during a write, replicas and the last 0.1.x refusal were not tried.
- CPU seconds are from a shared machine and server CPU has a 10 ms tick.

## 14. The independent check of 2026-12-25, and what it changed

An agent that did not write the prototype checked it (its notes are scratch; its scripts are described here). Its findings, and what was done:

| finding | verdict | what changed |
|---|---|---|
| Every build numbered nodes from 1: a second store in one database failed with a unique-key error on both databases, and a store rebuilt from other facts gave 20 of 20 ids to other names | **right, and the worst of the five**: lookups name ids in a later statement, and callers hold ids, so a rebuild could have shown a name the person may not see | ids come from the database's sequence (section 6). `closure_sets_check numbers` holds a second store, a rebuild, a result held over the rebuild, a build rolled back and, on PostgreSQL, two builders beside a writer. With the old numbering it is red on both databases: "UNIQUE constraint failed", and on PostgreSQL also 195 of 199 ids given to a second name |
| "What can X see" for one relation cost in proportion to the site: `ticket#parent`, 0 answers, 7.2 ms at f=0.1 and 34 ms at f=0.3 (SQLite) | **right** | `zanzibar_reach_where`. The same question now costs 0.02 ms at f=0.1 and at full size; a relation with about 100 answers at f=0.1 costs 1.4 ms (was 8 to 9). Price: 1.2% of the disk on PostgreSQL for Jira, 1.9% for Confluence, 44 more rows per new issue |
| Kill rule 4 went red and the plan still said go, on evidence from tiny stores | **right** | compared on larger stores (the kill rule table). The rule stays red; the decision is marked as the owner's |
| Small stores almost never crossed a row boundary | **right** | the author's campaigns now cut rows to 8 to 64 ids; nothing was found, as in the checker's own 568 stores and 13,476 writes |
| The full-size figures look genuine, no hub is cut out | agreed | none |

**Found while fixing:**

- **The rule for naming a dense answer broke when lookups began to read fewer chunks.** It compared the answers with the relation's size inside the chunks read, so 27,659 answers on Confluence led to a scan of all 600,800
  pages: 408 ms on SQLite and 299 + 850 on PostgreSQL, against 119 and 87 + 70 before. The full-size run showed it; no small test did. Now the size is counted up to three times the answers: 68 ms and 100 + 90.
- **Clearing bits of `zanzibar_reach_where` one row at a time** made taking away the only issue of a chunk 5,000 statements. Batched.

**What is still not answer-sized, measured and not hidden:**

1. **A userset as the subject** ("what can `group:g0#member` see", as opposed to a person). The shipped code asks one check per object and boolean relation, whatever the storage: 8,026 checks for 1,000 issues,
   16,026 for 2,000 (RUN, SQLite, 15 and 38 CPU s, 0 answers; run again with the same counts, 17 and 36 CPU s, raw log `third/group.log`). At full size that is about 8 million checks, hours (REASONED). It is so on today's rows too. Build list row 7. A person's lookup does not go this way.
2. **A relation granted to a star with exceptions** reads every residue with that star, also those that exclude the person (`level_blocked`: 26,940 answers of 30,036 such issues, 0.33 s at full size). With most people excluded, the cost would follow the residues, not the answers.
3. "Who can see Y" reads Y's whole row, 15 to 340 bytes here, and at worst one bit per subject of the store.

**Order of magnitude at full size, Jira:** a person's lookup costs 0.02 ms for nothing, 7 to 36 ms for 400 to 1,000 answers spread over as many chunks, and 1.3 to 2.9 s for 900,000 answers (SQLite, client CPU).

### Limits of this second round

- The team tenant was not built again; writes that remove a wide role or move a project were again not run at full size.
- Two builds of one store at the same time were not tried: the store lock is the shipped builder's and stays.
- Ids on PostgreSQL are 32-bit: about 100 full rebuilds of open Jira in one database, as section 6 says. The new numbering does not change that, except by the ids each build leaves unused.
- CPU per check on Confluence through PostgreSQL varied from 1.06 to 1.69 ms client between runs, on a machine shared with other agents.

## 15. The second independent check of 2026-12-25, and what it changed

Another agent, on the code of `3e0d478`. It confirmed both fixes of section 14, found no wrong pair, count or answer in its own campaign (312 stores on SQLite and 11 on PostgreSQL, READ in its report), and found this:

| finding | verdict | what changed |
|---|---|---|
| **The upgrade steps left out the index.** `create_all` adds no index to a table that exists, and nothing failed to show it: every run here used a fresh database, where the prototype made the index itself | **right** | the statement for each database in section 7; `closure_sets.py::require_star_index`, asked by `build` and `open_sets`; the check `closure_sets_check upgrade` |
| Kill rule 2 was given with full page writes off only | **right** | both settings in the write table, the rule and its wording |
| The 8,026 checks of a group's lookup had no raw log | **right**, it had not been kept | run again: 8,026 and 16,026, `third/group.log` |
| Kill rule 4 stays red on PostgreSQL | agreed, it was disclosed | none; the owner's call |

**What the missing index costs** (the checker's runs at f=0.1, READ in `third/recheck-star-*.log`): Confluence on SQLite, a relation nobody has: 0.06 ms with it and 10.9 without; `can_edit`, 633 answers: 2.7 and 11.9.
It grows with the residues of the relation. On Jira at that size the difference is within the noise of the runs. Only cost was ever at stake: the condition is the same with and without it.

**The upgrade, RUN on both databases from tables, stores and facts made by the published wheels 0.1.3, 0.1.0 and 0.1.2** (`third/upgrade.log`), two stores in one database:

- After `create_all` the index is absent, and both build and open are refused, with the statement in the message and no row changed. The same with an index of that name but no condition, with its columns in another order,
  on PostgreSQL after a statement that timed out behind an open write, and again after running it a second time, which skips the broken index.
- After the statement (run twice, no harm) all 20 tables have the columns, indexes, unique constraints and foreign keys of a database made fresh. So no other index is missing.
- `rebuild_index` then moves one store. Its pairs equal those of a build alone, 533 checks (180 yes) and both lookups equal the oracle, no old edge row is left, and the lookup's condition can use the index.
- The other store stays in today's rows: the old library wrote two more facts to it, and this one answers 533 questions about it like the oracle. It still opens when the index is dropped; the moved one is then refused.

**Four new breaks, all red:** build and open do not ask; only the name is looked at (each database); an unfinished index is accepted. The 15 older ones are red still and the unbroken code green (`third/sab.log`, `regress.log`).

**Limits.** The refusal exists in the prototype; the library gets it with row 3. The tables of 0.0.x were not tried: they need a new database anyway (`CHANGELOG.md`). A very old open transaction, which makes the PostgreSQL statement wait, was tried only as far as the timeout above.
The index is asked for when a store is opened, not at every read: dropping it under a running process costs time, never an answer.
