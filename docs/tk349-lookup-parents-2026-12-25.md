# One lookup reads each row once (TK-349, 2026-12-25)

FROZEN 2026-12-26 (session 2026-12-26a): TK-349 closed; below, the plan as it stood

> **ACTIVE-PLAN.** Row: `TK-349`. Built on branch `wt/lookup`, from `80021ac`. Origin: section 11, item 3 of
> `docs/tk349-fastest-glue-plan-2026-12-25.md` (branch `wt/fastglue`), which measured the first half as a private prototype.
> Labels: **RUN** (executed), **READ** (in the code), **REASONED** (argued, not executed).

> **Corrected 2026-12-25, after an independent check and the merge with `706bcea`** (section 3 is rewritten to match):
>
> 1. **An answer can still mix moments, a stale ALLOW included.** Section 3 was headed "Why no answer can be stale". It is wrong for the third
>    attempt, which is returned unverified. RUN by the check: with commits forced into all three attempts the lookup listed a group that
>    never had access, on SQLite and on PostgreSQL. With at least one attempt left alone: none in 2,400 lookups.
> 2. **`80021ac` was not safe either.** Section 3 argued that reading the parents again for each candidate kept it from a stale ALLOW. Disproved,
>    RUN by the check: with other pairs of commits than the two of section 5, 11 of 619 lookups interrupted once gave a stale ALLOW. So the fault is older than
>    this change and is now rarer: commits have to land during three attempts, not one.
> 3. **Every rebuild now writes an outbox row** (`src/zanzibar/graphindex/outbox.py::write_snapshot_marker`, merged). The generation is a second sign of a rebuild, no longer the only one.
> 4. Two weakenings that no test noticed have one each now (end of section 5), so the module has 15 tests, not 13.
>
> What to do about the third attempt is open: `TK-355`.

## 1. Answer

"Who has this permission on this object" (`src/zanzibar/graphindex/wildcard.py::WildcardIndex.lookup_reverse`) now takes
**38 to 49 statements** on the Confluence test site where it took 747 to 2,253, and 6 to 29 on the Jira one where it took 19 to
903. RUN. All answers are equal by name. The number no longer grows with the number of groups that have to be decided.
"Everything this group can see" (`::WildcardIndex.lookup` of a userset) had the same fault and got the same repair: 7,072 to 354
and 23,936 to 3,667. A lookup for a person never had it: 8 and 10 statements, as before.

| sum over all questions | statements before | prototype | now | CPU ms before | now |
|---|---|---|---|---|---|
| Confluence, 40 pages, 300 people: 5 permissions of a page, 2 people; SQLite | 6,072 | 1,539 | **236** | 1,525 | **97** |
| the same on PostgreSQL (CPU of the client only) | 6,072 | not run | **236** | 2,079 | **119** |
| Jira, 300 issues, 1,000 people: 8 permissions of an issue, 2 people; SQLite | 2,502 | 1,285 | **140** | 944 | **134** |
| "everything of a group", two groups, Confluence; SQLite | 14,141 | not run | **704** | 3,293 | **180** |
| the same, Jira; SQLite | 47,873 | not run | **7,335** | 12,797 | **1,891** |

RUN. Medians, both versions in alternating order on a shared machine, CPU scaled by a fixed loop timed before and after each question; the group rows are one timed
run each. Every single number: `docs/evidence/tk349-lookup-parents-2026-12-25.jsonl`. The prototype column is copied from the plan, not run again.

## 2. What was repeated

READ and RUN (statements counted by shape). A userset that might be a member (`group:eng#member`) is decided by a `check` of its own, which
evaluates the permission's rule from the top. Each of those checks read again: the nodes of the page and of every page above it, the stored
parents of each, and one closure question for each operand.

Three things are kept now, for one lookup:

1. **Nodes, and stored parents and grants.** This is the prototype: 6,072 to about 1,500.
2. **Who reaches an operand.** To find the candidates, the lookup already read everybody who reaches each operand. The checks then asked the database
   the same thing pair by pair. They are now answered from those rows. For "everything of a group" it is what the group itself reaches.
3. **One read for the operands of one object**, `src/zanzibar/graphindex/core.py::ReachabilityIndex._usersets_reaching`, which brings the usersets only. Before, three
   to four statements an operand loaded every person as well, and threw them away.

Items 2 and 3 are the "one more batching" the task asked to look for. They remove most of what the prototype left, and were small, so they are built.

**`expand` does not have the fault.** READ: `Store.expand` is served by the set engine from memory; its only statement is the catch-up of the log.
`lookup_bitmap` and `lookup_reverse_bitmap` read in one statement for a person; for a userset they call the two functions above and gain the same (REASONED).

## 3. When an answer can be stale

`src/zanzibar/graphindex/wildcard.py::WildcardIndex._read_once` differs from the prototype in two ways.

**The rows are kept on a private copy.** The prototype opened the caches of a write on the shared index object. Here the lookup makes a shallow copy of the three
objects it reads through, and only the copy keeps anything. So there is nothing to take down: an exception, an interrupt or an early stop leaves the index as it was. Another
thread, session or store cannot reach the rows, and a write that opens its own caches cannot pick these up. No function here is a generator, so none can be closed half way. The copies refer to each
other and may wait for the garbage collector, so they are emptied at the end.

**A commit in the middle is noticed.** At READ COMMITTED every statement sees its own moment. The parents of one moment with the grants of a later one can add up to an access that never existed.
RUN: with this test taken out, the lookup shows exactly that stale ALLOW (section 5, `no_position`). `80021ac` did not on the same two histories, though it returned mixtures that were true
at no single moment; on others it does show a stale ALLOW (correction 2 at the top). The prototype as measured mixes more, so it was **not safe to build**.
Now one statement before and one after ask for the newest outbox row and the generation of the index (`::WildcardIndex._position`). If either moved, the answer is thrown away and made again, and the third
time it is made as before this change, keeping nothing, and **returned unverified**. Every change of who reaches what writes an outbox row, and a rebuild writes one too and starts a new generation, also when it leaves the index empty (READ and RUN).
A write that changes only a count (the same access through a second path) writes no row. No rule reads such a count: the rows kept are direct edges on stored relations, and there the last
direct edge going away is always a change of reach, because object wildcards on such relations are refused with the schema (REASONED).

As a result a lookup of these two kinds that ends at the first or second attempt answers for one moment, which it did not before. One that ends at the third answers as `80021ac` did: it can mix the
moments of the commits that landed during it, so it can list someone who had access at none of them. The other lookups (of a person, and `lookup_reverse` of a plain relation) are not
verified at all, before and after this change (READ).

## 4. Limits

- **Busy sites.** If the index changes during both first attempts, the lookup costs those two (about 45 statements each on the Confluence site) plus the old cost. For the 1 second group lookup on Jira
  that is likely while people write, and it then takes about 1.3 times as long as before (REASONED from the table).
- **Memory.** At most 20,000 rows of a kind are kept (`src/zanzibar/graphindex/wildcard.py::ROWS_KEPT`); full, the store is emptied and rows are read again. One entry of "who reaches this" is a set of ids and is not cut:
  as long as the usersets on that operand, or as what the group reaches.
- **Two extra statements** for each lookup of these two kinds, also a tiny one.
- **What is left in "everything of a group"**: 2,750 of the 3,667 statements on Jira find nodes by name, one at a time, and 900 read the parents of one issue each, so it still grows with the
  site. Asking for the nodes of some hundred issues at once would remove most of the 2,750 (REASONED). Not built: it needs its own bound on memory and nobody has asked for this lookup to be fast.
- Not measured: more than 300 issues, 40 pages or 4 levels of pages; the Jira site on PostgreSQL.

## 5. Tests and sabotage

`tests/test_tk349_lookup_once.py`, 13 tests, green on SQLite and PostgreSQL (RUN). Counts are pinned at 24 and 24 statements for a chain of 4 pages with 2 and with 30 groups; `80021ac` needs 196 and 728 for the first
question and 48 for the second. Two commits are struck in before EVERY statement of a lookup, and a lookup is cut off at every statement.

Each rule was broken once on a copy of the tree, on SQLite and on PostgreSQL (RUN). Verdicts are equal on both; quoted is the literal red line. In "struck at", the first list is where a stale ALLOW came out, the second where an
answer true at no single moment did.

| broken | red |
|---|---|
| `no_position`: the answer is kept although the index moved | `test_a_write_in_the_middle_...[who]`: `assert ([15, 16, 17]...7, 8, 9, ...]) == ([], [])`; `[what]`: `assert ([4, 5, 6, 7,..., 6, 7, 8, 9]) == ([], [])` |
| `no_outbox`: only the generation is asked | the same two lines |
| `no_generation`: only the outbox is asked | `test_a_rebuild_to_an_empty_index_moves_the_position`: `assert (3,) != (3,)` (before the merge; see below) |
| `kept_on_index`: rows stay on the shared index after the lookup | 10 of 13 red; `test_a_write_between_two_lookups_is_seen[False]`: `Extra items in the left set`; the cut-off tests: `assert ({('view', 'p..., ())}, set()) == (None, None, ..., None, set())` |
| `scopes_on_index`: the prototype, caches opened on the shared index and closed at the end | `test_a_write_in_the_middle_...[who]`: `assert ([14, 15, 16]...6, 7, 8, ...]) == ([], [])`; `test_a_lookup_shares_nothing_while_it_runs`: `assert (46 > 30 and False)` |
| `not_emptied`: the copies are left to the garbage collector as they are | `test_a_lookup_that_is_cut_off_keeps_nothing`: `assert [{('view', 'p... ''): Node()}] == []` |
| `no_nodes` | counts: `assert (85, 36) == (24, 24)`, with 30 groups `(309, 36)` |
| `no_parents` | counts: `assert (84, 30) == (24, 24)`, with 30 groups `(252, 30)` |
| `no_reach` | counts: `assert (33, 29) == (24, 24)`, with 30 groups `(89, 29)` |
| `bare_from_usersets`: a person is looked for among the usersets | `test_a_bare_name_is_never_answered_from_the_usersets`: `assert [True, False] == [True, True]`. The first form of this test stayed GREEN: it asked about a relation whose rows were not kept. It now asks about one that is |
| `unbounded` | `test_what_is_kept_is_bounded`: `assert 29 == 2` |

Added after the check and the merge, RUN on SQLite and PostgreSQL the same way. The first two had been green in every test the check ran, the lookup oracle included:

| broken | red |
|---|---|
| `first_chunk_only`: `_usersets_reaching` reads its first 900 objects only | `test_every_chunk_of_the_operands_is_read`: `At index 0 diff: ({'first'}, {'middle', 'last', 'first'}) != ({'middle', 'last', 'first'}, {'middle', 'last', 'first'})` |
| `parents_plain_lost`: `_derived_reverse_candidates` drops a plain target beside a boolean one | `test_a_plain_target_beside_a_boolean_one_gives_its_candidates`: `Extra items in the right set: 'folder:f#late'`. The first form of this test stayed GREEN: it asked for a group with a grant, which the closure lists anyway |
| `no_generation` on the merged tree, a constant in its place | `test_a_rebuild_to_an_empty_index_moves_the_position`: `assert (3 > 0 and 0 != 0)` |
| `no_outbox` on the merged tree | `test_a_write_in_the_middle_...[who]`: `assert ([15, 16, 17]...7, 8, 9, ...]) == ([], [])`, `[what]`: `assert ([4, 5, 6, 7,..., 6, 7, 8, 9]) == ([], [])` |

The code of `80021ac` under the same two "in the middle" tests: `assert ([], [3, 4, 5, 6, 7, 8, ...]) == ([], [])` and `assert ([], [3, 4, 5, 6]) == ([], [])`, so mixed answers but no stale ALLOW on these histories.

## 6. What else was run

All RUN on 2026-12-25.

- **Every lookup equal to `80021ac`.** Random schemas from `tests/test_tk349_scope_fuzz.py`, 8 random batches each; after each batch every lookup of every person, userset and object in the
  schema's grid, on both trees, compared by name (ids, wildcards, exceptions, answers without a node). SQLite: 51,056 lookups over 290 schemas, 80 of them recursive. PostgreSQL: 8,048 over 53. No difference.
- SQLite, whole modules: lookup oracle 55 passed; self-relation, recursion, reads, exclusions, undeclared usersets, stored cache, filters, stale ids 106; matrix, parity engine, lookup bitmaps, expand, leaf names, interrupted write,
  autoflush 241 and 1 red (below); lookup hypothesis 18; hypothesis 42; graph index, connected store, stalls, rollback, public arguments and others 1,358; conformance leaf rules, graph, state and fragment 656, with the
  `zcli` built from identical Lean sources.
- The one red was `tests/test_tk342_autoflush_off.py::test_every_entry_point_is_decorated_or_listed_with_a_reason`: the new read in `core.py` had a public name. It is private now, and that module is green. The lookup hypothesis module and
  the groups before it ran before this rename, the rest after it; lookup oracle, reads and exclusions were run again at the end, 88 passed.
- PostgreSQL: the 30 modules `scripts/pg_leg.py` names, the new one among them, 1,046 tests, in two parts. The first run hit my time limit after test 864, with no failure and 4 skips shown; the modules from
  `tests/test_tk347_interrupted_write.py` on were then run again to the end, 185 passed. The oracle, matrix, parity and hypothesis modules do not use a server; the comparison above is what covers random lookups there.
- `ruff`, `mypy`, the anchor checks and `scripts/handoff_lint.py`: clean. Not run: the whole gate, and the Lean build (no Lean file changed).

`formal/CORRESPONDENCE.md`: the row of `_check_internal` and the entry on lookups in section 7.3 say what changed; the lookups have no Lean model, and nothing proved is about them. The anchor pin was regenerated after those rows were read again.
