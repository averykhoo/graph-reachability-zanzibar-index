# TK-384: what `organization#member` sees, worked out as sets at read time

ACTIVE-PLAN (NOT merged). **Correction, 2027-01-01**, after `verifier/report.md`; `unmerged.patch` is superseded by
the branch `wt/tk384`. Runs on SQLite only.

* **Wrong ALLOW, fixed** (finding 1): a stored `T:*` parent counted the subject's own name although no tuple mentions
  it. `selfsets.py::SelfSets._star_holds` applies the rule of `processor.py::_EvalContext.ttu_check` and of
  `tests/oracle.py`. `verifier/ghost.py`: `lookup`, `check`, oracle and set engine now agree. Pinned by
  `test_a_star_parent_counts_only_instances_and_the_own_shape` and `test_random_worlds_with_star_parents`.
* **Test gap, closed** (finding 3 of the report): `test_an_answer_with_no_node_is_listed` goes red when the names
  without a node are not added to `implicit_keys`.
* **Statements** (finding 2 of the report): the closures of the parents held are read together
  (`pairreads.py::objects_of_each`). 1,000 spaces: 34 statements (the report had 1,032 before; **measured**).
  A recursive relation still takes statements for every level, since each round needs the one before it
  (**reasoned**; the report's chain of 200 levels was not re-measured).
* **Benchmark referee** (finding 4): the row's answers are now sampled for `oracle_referee.py`. A planted wrong
  ALLOW (`page#can_view`, and another relation) and a planted wrong DENY (another relation) each made it exit 1.
  Only `page#can_view` has unlisted names sampled, so a missing answer of another relation is not seen. In the small
  sites tried the organization sees no page, so a wrong DENY on `page#can_view` could not be planted.
* **Campaigns again** (`verifier/camp.py`, `camp2.py`, by the fixing agent, not an independent verifier): 130 and 40
  worlds, 0 differences. `camp.py --ops` stops on a transaction error of its own harness; `camp2.py` covers writes.
* **Independent verification** at `bb80377`, `verifier2/report.md` (`camp3.py`, `hand.py` beside it): no wrong answer
  found; GO AFTER FIXES, tests only. The shapes it named are pinned by `test_one_line_of_the_sets_decides` and
  `test_parents_past_one_batch_are_all_read`, and the benchmark row by
  `tests/test_tk362_oracle_referee.py::test_the_organization_row_is_refereed_by_sampled_organization`.
* The times under **After** were measured before these changes and were not measured again.

Below: the measurement and the decision as made on 2026-12-31, corrected only by the note above.

Labels: **measured** (run, numbers literal), **reasoned** (argued, not run), **not verified**.
Base `80e5114`. Confluence world of `benchmarks/atlassian_scale_gen.py`, `restricted_share=0.05`, 1,000 users,
600,000 pages at f=1. SQLite, a shared 4-core, 16 GB machine; one run each, times are rough.

## Result

The stored table of TK-384 is **not needed** for the forward lookup. No stored data changes: the moved relations are
worked out as sets at read time (`src/zanzibar/graphindex/selfsets.py`). PROVISIONAL, an agent's call.

## Before (measured, `80e5114`), "what can organization:org1#member see", all types and relations

| f (pages) | time | statements | answers |
|---|---|---|---|
| 0.01 (6,000) | 14.5 s | 45,998 | 34 |
| 0.05 (30,000) | 116 s | 339,274 | 67 |
| 1.0 (600,000) | about an hour (**reasoned**, never run) | about 1.2 M checks | |

Same stores, same day: a person 23 ms and 88 ms (26 k and 131 k answers), a team group 5 ms and 9 ms;
`check` of the organization 8 ms (a space) and 0.2 ms (a page); "who can see Y" (lists usersets) 2 to 13 ms on
spaces and pages; filtered to `space#granted_view` 26 and 69 ms; filtered to `page#can_view` 3 to 4 ms.

Why: the self-relation moves nine space and page relations for `organization#member`; the lookup ran one `check`
per object of those types, so 2 per page. `page#can_manage_restrictions` and `can_remove_restrictions` answer
nothing in this world.

**The benchmark did not ask this question**: `benchmarks/full_scale.py` (what `--mode full` of
`atlassian_scale_bench.py` runs) asks people, and for Jira groups; nothing as an organization.

## After (measured)

| f | organization lookup | statements | answers | filtered `space#granted_view` | `lookup_bitmap` of it |
|---|---|---|---|---|---|
| 0.01 | 56 ms | 37 | 34 | 9 ms | 9 ms |
| 0.05 | 106 ms | 37 | 67 | 15 ms | 15 ms |
| 0.2 | 156 ms | 37 | 106 | 23 ms | 24 ms |
| 1.0 | 237 ms | 38 | 226 | 36 ms | 36 ms |

Worst case for the answer size: `organization:org1#member perm_admin space:SP0` added (the biggest space), so that
page relations answer too: 183,604 answers at f=1 in **1.25 s**, 360 statements, Python peak 42 MB
(12 s with `tracemalloc` on), process peak 119 to 155 MB. At f=0.05: 11,973 answers in 0.25 s under a profiler.

Person, team group, `check` and "who can see Y" at f=1 (measured after): 1.4 s (2.6 M answers, one statement),
66 ms, 0.2 to 9 ms, 2 to 10 ms. Their code paths are unchanged, apart from what is under "Also changed".

A recursive moved relation (not in Confluence; a folder chain where `view` comes `from parent`) is solved one level a
round: 50 deep 0.07 s, 200 deep 0.32 s, 600 deep 1.4 s. Faster than in proportion at depth; before, `check` per object
raised `RecursionError` past some hundred levels.

## How

`UsersetMoves` names the moved relations, as before. For each, the compiled plan is applied to sets of names:
`or` union, `and` intersection, `but not` difference; a closure leaf is what the subject's own nodes reach; a granted
userset or a `from` is the children of the set of the relation below; a recursive component iterates from empty sets.
A relation that is not moved is the stored residue. On the subject's own object every derived relation is decided by
`check`. Inside a write call the old loop still runs.

Also changed: a userset lookup no longer keeps the closure of its nodes for later checks (there are no per-object
checks left), so `_keep_reach` is gone; `_reach` now holds only the reverse lookup's rows. With it went one test of
`tests/test_tk349_lookup_once.py` (`test_a_bare_name_is_read_from_the_database_beside_a_kept_closure`): nothing keeps
a closure any more. Its twin for the reverse rows stays.

## Proof that the answers are equal (measured)

- `tests/test_tk384_self_sets.py`: each leaf kind over several objects, random worlds with three names, check and
  both lookups against `tests/oracle.py`; a bound on checks and statements. Sabotage in its docstrings.
- `tests/test_tk356_group_reads.py` unchanged and green.
- Two campaigns outside the gate, the same comparisons, 0 differences: about 1,300 random worlds with two names
  (216,000 checks, 16,000 userset lookups), and about 2,300 with three names and up to 24 tuples (about 860,000
  checks, 42,000 lookups).
- PostgreSQL: `test_tk384_self_sets.py` and `test_tk356_group_reads.py`, 39 passed.
- The three engines of `benchmarks/full_scale.py` give the same answer to the new row on a small Confluence site
  (f=0.002, 16 answers).

## Not covered

- Lean: lookups were never modelled; `formal/CORRESPONDENCE.md` says so for this path too. Nothing proved.
- PostgreSQL timings: not measured (correctness only).
- Sets between the operators can be larger than the answer (an `and` of a large `from` and an empty stored set reads
  the large one first). The bound is the sizes of the operands, not strictly the answer.
- "Who can see Y" was already fast here and is unchanged; its recursion limit is unchanged.
