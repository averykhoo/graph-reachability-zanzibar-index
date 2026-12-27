# TK-356: stored final answers for group subjects

FROZEN 2026-12-27 (session 2026-12-26a): TK-356 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, row TK-356, owner principle DEC-45. Freeze when the row closes.

> **CORRECTION, 2026-12-27: section 1 is wrong as written.** The analysis misses cross shapes and would serve wrong ALLOWs; so would step 1
> built on it. An independent check found it, with a repair that holds. Build from
> `docs/evidence/tk356-stored-group-answers-2026-12-27/check/README.md`, not from `shapes.py` or `proto.py`. Jira, Confluence and the
> figures below are not affected.

Labels: **MEASURED** (run, numbers literal), **READ** (first-hand in code), **REASONED** (argued, not run).
Base commit `bb10407`. Prototype and scripts: `docs/evidence/tk356-stored-group-answers-2026-12-27/`.
Product code, goldens and `tests/oracle.py` are unchanged.

## Recommendation

The stored answer is already right for a group, almost everywhere. Use it.

1. **Step 1 (reads only, no stored data change).** A userset subject reads the stored residue, as a person does.
   Only a few keys that the schema names are still evaluated. On Jira there are none besides the group's own object.
   This removes the loop, the RecursionError and the exponential fault on Jira and Confluence.
2. **Step 2 (after TK-382).** "What can X see" for a userset takes the same set and bitmap reads as a person.
3. **Step 3 (inside TK-372).** For the few userset shapes where the rule changes answers on other objects
   (Jira: none. Confluence: `organization#member` only), the processor stores the final answers by subject,
   in a new set table. The residue table keeps its form and content.
4. Do not store an answer for every group and relation. Do not give groups edges.

Constant time: a check is a fixed number of statements. A list costs its own length. A count without listing is
**not** constant with today's layout; see section 4.

## 1. When does the answer with self-membership differ from the stored one?

The rule (READ, `tests/oracle.py`, `Oracle.check.sat`): a userset `T:o#p` is a member of the node `(T, o, p)`,
outside the rewrite. It acts only when `sat` is entered for that node.

**Argument (REASONED from the oracle's code).** For a userset subject `s = T:o#p`, `sat(o, p)` has four callers:
- the query itself;
- a computed reference on the same object;
- a granted userset: reached only after the exact-grant match failed, so the granted userset is not `s`;
- a `from` parent: reached only after the identity test `s == (parent, target)` failed.

So the rule acts only for the query on `(o, p)` and through computed references on `o`. Call the relations of `T`
that rewrite to `p` through computed references `UP(T, p)`.

- `UP` empty (`group#member` on Jira and Confluence): **only `(o, p)` itself differs, and it is True.**
- `UP` not empty, nothing outside `o` reads those relations: only `(o, p)` and `(o, r)`, `r` in `UP`. A fixed,
  small set, found from the schema.
- Another object reads them (`from`, or a `[T#r]` grant): the change can travel. For a relation without `and` /
  `but not` on the path the answer is the union of what is stored for `o#p` and `o#r`, `r` in `UP`
  (the graph already probes those seed nodes). For a derived relation it can differ arbitrarily.
- A change passes `and` only if every side can hold for the shape, and `but not` only if the base can
  (`shapes.py::Analysis.changed`). Shapes for which a derived relation on **another** object can move are
  called **cross shapes** below.

**MEASURED** (`theorem.py`, the oracle with and without the rule): 6,713 random worlds, 2.9 million queries,
177,441 differences, 0 outside the predicted places.

**MEASURED** (`shapes.py` on `tests/fga_schemas/`):

| schema | shapes | cross shapes |
|---|---|---|
| jira | 51 | none |
| confluence | 54 | `organization#member` |
| gdrive, github, custom_roles, master_store, five more | | none |
| userset_over_derived, wildcard_userset_cross, the two demorgans, star_admitting, boolean_wildcards | | one or two each |

6 of the 55 conformance schemas (`formal/conformance/corpus.py`) have a cross shape (MEASURED).

Confluence detail: `organization#member` is a member of `can_use`, so `space#granted_view` and others can flip.
`page#can_view` cannot flip, because `view_ok` never holds for that userset.

## 2. Groups with an answer but no node

READ and MEASURED (the random worlds hold such subjects; all pass).

- **No seed nodes, no nodes on demand for reads.** A subject with no node has the stored answer "the stars of its
  shape": a residue read, and the `[T:*#p]` probe as today.
- On its own object the rule is applied at read time: `(o, p)` is True; `(o, r)`, `r` in `UP`, is the plan evaluated
  with stored operands. The number of such keys is fixed by the schema.
- `group:3#admin` where `admin` rewrites to `member`: it is only where it is granted by name (then it has a node)
  and on its own object. `group:3#member` is also wherever `group:3#admin` is granted: the graph already probes the
  seed node `(3, admin)` for plain relations, and step 3 stores it for derived ones (the processor makes the node).
- A subject nobody ever wrote: True on itself and on the own-object keys the rule gives; else the stars.

## 3. Designs

| | A: reconcile every userset with the rule and store it | B: store differences from the residue | C (recommended): read stored; store final answers only for cross shapes |
|---|---|---|---|
| check | as a person | stored plus difference, 2 reads | as a person, plus a fixed number of own-object probes |
| what can X see | as a person | two reads merged | as a person |
| who can see Y | as a person | stored plus differences | stored plus own-object subjects, plus the cross subjects |
| extra rows, Jira full | about 1 M objects x about 20 relations of subjects, each with a node: tens of millions (REASONED) | none | none |
| extra rows, Confluence full | the same order | a few hundred | a few hundred (REASONED from MEASURED, section 5) |
| writes | every new object must seed subjects; every reconcile larger | same triggers as C, and its own change detection | one extra subject on the keys a cross shape can move |
| a missed update | stale ALLOW | stale ALLOW | stale ALLOW, only for cross shapes; none for the rest, which stores nothing new |

Why not B: a difference is meaningless without the canonical value, so two tables must change together.

**C in detail.**

*Stored form (REASONED, not prototyped).* A new table, by subject, like TK-382's:
`(subject_id, type, predicate, chunk, holds BLOB)`, only for subjects of cross shapes, only for keys the rule can
move. A bit means True. The residue table stays as it is, so the Lean reconcile model and
`test_conformance_state` keep describing it. The prototype stored these answers in `Residue.upos` instead; that
tests the same evaluation and the same triggers, not the new table.

*Never stored:* `(o, r)` of the subject's own object with `r` in `UP` or `r == p`. A read evaluates it. Storing it
leaves a row behind after all data is removed (MEASURED, `directed.py store-own`: 1 row left). A key of the own
object that does **not** rewrite to `p` is stored like any other: an object that is its own parent reads it through
`from` (found by the random worlds: wrong DENY).

*Which writes reconcile more.* Candidates of a key gain the cross subjects of its operands (a group nested into
another, a parent change, a grant: all arrive through the existing delta and bump paths). A change naming the userset
`o#r` is widened to `o#p` (the rename of rights inside one object).

*The missed update to fear (MEASURED, a stale ALLOW).* An own-object key is never stored, so a change there leaves
no residue difference and no bump. `directed.py no-bump`: oracle False, prototype True. The fix: working such a key
always tells its readers on other objects. The random worlds did **not** find this; only the directed case does.

*Deep parent chains, dense cycles.* Every read of another object is a stored read, so there is no recursion over
data. MEASURED: section 5.

*Wildcards and stars.* Star coverage and `neg` are read as today. `[T:*#p]` shapes are in the random schemas
rarely and only through the fixtures. Object wildcards were not in the worlds (**UNVERIFIED**; derived relations
refuse them at compile).

*Undo, async catch-up, rebuild.* Remove is a write through the same cascade: MEASURED in the random worlds, and the
stored state equals a fresh replay (every passing world of the last runs). Async and crash safety: the rows are in
the same transaction (REASONED). Bulk build (`graphindex/bulk_build.py`) and the block evaluator
(`graphindex/blocks.py`) each need the extra subject; the prototype replaced blocks with one key at a time
(**NOT prototyped**).

*Lean and `formal/CORRESPONDENCE.md`.* Step 1 changes a modelled read:
`GraphIndex/SelfRead.lean::GraphModel.checkRAux` defines the derived userset read as evaluation; the code would read
stored state. The answers are equal by section 1, which is **not proven in Lean**. Proposed: log it in
`CORRESPONDENCE.md` section 7 now, prove later (L). PROVISIONAL, for the coordinator to record. Step 3 adds a table
that the model does not have (one more section 7 entry).

## 4. Counts without listing

REASONED; nothing prototyped. It is the same for a person and a group once step 1 is in.

- **What can X see, set form.** Read the subject's rows for the type (closure sets, TK-382's `upos` / `neg` sets,
  the star sets), intersect with the family masks, count bits. No names. Cost: the number of chunks, about
  entities / 4096, not the answer's length. MEASURED at full-size Jira: the ticket families span 5,078 chunks; the
  largest subject has 5,062 `reach_out` rows, 530 KB.
- **Who can see Y.** Count bits of `reach_in`; a star answer is "number of subjects of the shape, minus `neg`, plus
  `upos`". `neg` and `upos` are lists in one row, so their length is linear in the exceptions.
- **A constant-time count needs stored counters:** one per (subject, family), one per (shape, family) for stars,
  one per shape for its population, plus per-object counters for the reverse side. A write already rewrites the
  rows whose bits change, so the counter is one more field there; star coverage moves a shared counter, not one per
  person. Exclusions (`neg`) are per-subject subtractions on that same row. This is a layout decision for TK-382;
  without it, say "count is linear in index size / 4096".

## 5. Measurements

MEASURED 2026-12-27, SQLite, 4 shared cores, load 5 to 8, so times are rough (one run each). Statement counts are
exact. Sites from `benchmarks/atlassian_scale_gen.py` (`measure.py`). "deep" is a chain of pages with a group
restriction on each; "dense" is 6 pages that are all parents of each other.

### Reads: today's code against the prototype of C (ms / statements)

| read | site | today | prototype |
|---|---|---|---|
| group: what can see | Jira f=0.001 (1k tickets) | 5,768 / 12,608 | 53 / 6 |
| organization: what can see | Jira f=0.001 | 4,622 / 12,059 | 217 / 8 |
| group: what can see | Confluence f=0.001 | 4,528 / 5,727 | 23 / 6 |
| organization: what can see (cross) | Confluence f=0.001 | 5,553 / 5,752 | 58 / 21 |
| group: what can see (1,399 answers) | Confluence f=0.01 | not run | 257 / 7 |
| person: what can see (20,497 answers) | Confluence f=0.01 | 1,139 / 41 | 1,071 / 41 (same code) |
| group: check, page 1 / 10 / 100 levels down | Confluence | 3 to 9 / 10 to 14; 32 to 47 / 55 to 68; RecursionError | 1 to 5 / 3 at every depth |
| group: check, page 1,000 levels down | Confluence, deep=1000 | RecursionError | 1.2 / 3 |
| group: check, dense cycle of 6 | Confluence | 1,468 / 1,966 | 1.2 / 3 |
| who can see a page (1,004 answers) | 1 level down | 34 / 26 | 29 / 52 |
| who can see a page | **100 and 1,000 levels down** | **RecursionError** | 26 to 64 / 52 |

Where both ran, the answers, markers and exclusions were equal.

**A fault found on the way.** "Who can see Y" raises RecursionError today on a page 100 levels down, whoever asks
(MEASURED with product code only, `reverse_today.py`; READ: `wildcard.py::_derived_reverse_candidates` recurses
once per parent). TK-356 names only the group check. Step 1 removes the walk.

### Step 1 alone (reads only; stored data and processor as today)

Checked: 144 random worlds, 764,680 checks and 10,294 lookups of each direction, 0 failures. Jira: equal to C.
Confluence: equal to C except `organization#member` "what can see", which still loops over the keys that can move:
15 s / 36,225 statements at f=0.001, 50 s / 146,516 at f=0.01. REASONED at full size: about an hour. Step 3 fixes it.

### Extra build, bytes and writes (C against today)

| | Jira | Confluence f=0.001 | Confluence f=0.01 |
|---|---|---|---|
| extra bytes | 0 (no cross shape) | 8 reference rows | 22 reference rows, 88 bytes of `upos` text |
| extra build | 0 | 9 to 16 s (1,451 to 3,460 keys) | 61 s (13,059 keys, 4.7 ms each) |
| small write | 0 | | a page gets a viewer: 0 extra of 703 ms |
| wide writes | 0 (a role grant: 1,354 keys, 4.3 s today) | | a group gets a space: 2 extra evaluations, 14 ms of 2,137; everyone gets a space: 2, 5 ms of 9,331 |

The extra build is a statement-per-key second pass in the prototype. A builder that evaluates the subject in memory
beside the others (`bulk_build.py` already evaluates each of those keys) costs microseconds a key (REASONED,
**not measured**). The pass as prototyped would not do at full size.

### Full size

- Jira (`fullsize.py`, read only): 61 group and organization subjects. Their answers are **already stored**:
  2,363,834 references; median group 581; `organization:J#member` 2,328,727. So: extra bytes 0, extra build 0,
  extra write 0 (from "no cross shape", exact). Reading the big one is linear: today's one-row-per-object form took
  2.7 s to join by family; TK-382's sets are the fast form (docs/tk379-see-all-2026-12-27.md: 930 k answers,
  ids 0.6 to 1.0 s).
- Confluence (REASONED): cross subjects = 1. Entries about proportional to the spaces open to everyone, a few
  hundred of them, under 50 KB. Keys to evaluate at build: about 9 per space and 2 per page, about 1.2 million.

Today's residue lookups also read **every** residue row (`::_collect_residue_memberships`), for persons as for
groups, so "what can X see" is linear in the index until TK-382 is in.

## 6. Build order

Each step: built by one agent, checked by another. Step 1 edits the lookup code TK-381 edits: after it.

**1. Stored reads for usersets (M). No stored data change; can ship before TK-372.**
- `schema/`: the analysis (`UP`, moved keys, cross shapes), computed at compile and kept on `SchemaInfo`.
- `graphindex/wildcard.py`: `::_check_derived` (stored, except own object and moved keys of cross shapes),
  `::_self_lookup`, `::_self_reverse_derived`; delete `::_derived_reverse_candidates` and
  `::_untainted_reverse_userset_keys`.
- Records: `formal/CORRESPONDENCE.md` sections 3 and 7; `formal/probes/tk144_sabotage_plugin_2026_10_17.py` and
  `tests/test_tk312_scc_cascade.py` patch the deleted walk and must be re-pointed, not dropped;
  `tests/test_tk349_lookup_once.py` has a sabotage note that names it.
- Tests, new `tests/test_tk356_group_reads.py`: check, both lookups at depth 100 and 1,000 (userset and person);
  dense cycle of 8; statement count does not grow with the number of objects; userset lookups equal to the oracle
  over random schemas; the section 1 claim against the oracle (port of `theorem.py`).
- Planted faults, each seen red in the prototype unless marked: own-object keys read stored (`no-local`: wrong DENY,
  8 of 15 worlds); every shape treated as not cross (`no-cross`: red); the old walk restored (RecursionError test,
  not yet written).

**2. Userset lookups through the person's set reads (S). After TK-382.**
`wildcard.py::_lookup`, `::_forward_sets`, `::lookup_bitmap`; `store/_store.py`. Test: userset bitmap equals names,
statement bound. Fault: seed nodes left out of the union.

**3. Stored answers for cross shapes (two M). Table in TK-372.**
- 3a, writes: the table (`graphindex/models.py`, `pairsets.py`), `processor.py` (`_SetContext`,
  `_map_deltas_to_keys`, `_record_answers`, `_bump`, garbage collection, `remove_node`), `blocks.py`,
  `bulk_build.py`, `invariants.py` (both ways; re-evaluate these subjects **with** the rule).
- 3b, reads: `wildcard.py` reads the table for cross subjects.
- Tests: the random worlds, plus the directed cases of `directed.py`; incremental equals bulk; add all, remove all,
  nothing left; the async path on both databases.
- Planted faults: no stored answers (red in the prototype); no bump from an own-object key (stale ALLOW, red only in
  the directed case); own-object keys stored (1 row left); the self-parent key skipped (wrong DENY); bulk omits the
  subject (not yet run).

**4. Counts (M, optional).** Only if the owner wants them constant; the counters must be decided with TK-382's tables.

### What must land inside the cut-over TK-372

The new table of step 3 (name and layout), and the builder writing it, so that nobody rebuilds twice. Steps 1 and 2
change no stored data. If step 3 slips past the cut-over, a later index needs a backfill pass for schemas with a
cross shape, and until then those shapes keep step 1's live path (slow, not wrong).

### The RecursionError and exponential faults of TK-356

Step 1 removes them for every read on Jira and Confluence (MEASURED to 1,000 levels and a dense cycle of 6): a read
of another object is stored. They can remain only in a schema where a cross shape's **moved** keys recurse through
data; step 3 removes that too (REASONED: no such schema was measured). No separate fix is needed. A directed test
belongs in step 1.

## 7. Open risks, stale ALLOW first

1. **Section 1 is not proven in Lean.** If it is wrong, step 1 serves a stored answer that lacks the rule. The rule
   can turn ALLOW into DENY (`but not`), so this is a stale ALLOW risk. It rests on the argument and random worlds
   with 2 names a type, at most 16 tuples, no object wildcards.
2. **The static analysis says "not cross" wrongly:** the same effect, permanent. Keep `theorem.py` as a test.
3. **Step 3 bumps:** one stale ALLOW path was found by hand and not by random worlds. Expect others in the parts not
   prototyped: blocks, bulk, recursive components (`processor.py::_solve_scc`), `remove_node`, `backfill`.
4. Concurrency: lookups keep `::_read_once` in the product (the prototype dropped it).
5. PostgreSQL: not measured. The paranoia checks were off in the prototype (they re-evaluate without the rule).

## Reproduce

`PYTHONPATH=<worktree>:<worktree>/src:<this evidence directory>`, run from the evidence directory:
`python shapes.py <schema files>`, `python theorem.py 90`, `python correct.py 300 ["" | step1 | no-local |
no-cross | store-own] [first seed]`, `python directed.py [no-bump | store-own]`, `python measure.py build | fill |
reads | writes` (see its header; `STEP1=1` for step 1), `python fullsize.py`, `python reverse_today.py DB`.
