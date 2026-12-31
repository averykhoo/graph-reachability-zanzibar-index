# How the graph index has stored its pairs

**LIVING** (2026-12-28). What each generation stored, and the commit where you can read it.

A *pair* is "u reaches v". For each pair the index keeps two counts: the **direct** edges from
u to v, and the **paths** from u to v. The same arithmetic keeps them right in every generation
(why: [`theory.md` §1.2](./theory.md#12-the-counting-theorem-why-updates-are-exact)).

| generation | what it was | how it stores a pair | how both directions are found | commit to jump to | path there |
|---|---|---|---|---|---|
| v1 (2024-04) | in memory | counts in two dicts keyed by (u, v) | a forward dict of sets and a backward one | `606a648a0c1d` | `legacy/index_v1.py` |
| v2 (2024-04) | in memory | path count inside the forward dict; direct count in a dict keyed by (u, v) | forward dict `{u: {v: paths}}`, backward `{v: {u}}` | `606a648a0c1d` | `legacy/index_v2.py` |
| v3 (2024-04) | SQLite tables | one row per pair, holding both counts | an index on each end of the row | `606a648a0c1d` | `legacy/index_v3.py` |
| v4, row form (2026-07 on) | many stores in one database | the same: one row per pair | two indexes: (store, u, v) and (store, v) | tag `v0.1.3` (`6560444`, newest release as of 2026-12-28), or `4df5cb1` (last commit that holds the row form) | `src/zanzibar/graphindex/` (`core.py`, `models.py::Edge`) |
| set form (2026-12 on) | the same index, pairs packed into sets | counts in `zanzibar_reach_in_v2` only | `zanzibar_reach_out_v2` forward, `zanzibar_reach_in_v2` backward | work branch, not yet on `master` | `src/zanzibar/graphindex/pairsets.py`, `models.py` |

`606a648a0c1d` is the one commit to remember for the old ones: v1, v2, v3 (`legacy/`) and v4
(`index_v4/`) sit side by side there. `legacy/` was deleted by the next commit, `86e329823c23`,
and the one after, `2f12d4c5ba96`, renamed `index_v4/` to `src/zanzibar/graphindex/` (2026-10-06).

## Adding and removing, and what came next

**v1** (`DirectedAcyclicMultiGraphReachabilityIndex`, first commit `6f29b58c3502`). To add
u to v: refuse it if v already reaches u; read everything that reaches u and everything v
reaches, with path counts; give every such combination the product of the two counts; then count
the new edge itself. To remove: the same products, subtracted. A pair whose count reaches zero
leaves both the forward and the backward set.

**v2** (first commit `1e939f78e27a`). Same arithmetic, with add and remove as one routine that
takes +1 or -1. Nodes became objects instead of plain strings, and a whole node could be removed. The path counts moved into the
forward dict, so a backward walk looks each count up there.

**v3** (first commit `c7465784add7`, "db based solution"). Same arithmetic, over rows in SQLite.
Its header comment records the flaw: on PostgreSQL, nothing stops two writers from losing each
other's count changes, or from together making a cycle. Importing it creates `database.db` in the current folder.

**v4, row form** (first commit `85ac9e067fd1`). Already one row per pair. It added many stores
in one database, a session passed in by the caller (so that several edges commit together) and a
list of what changed. Its first version had the same race as v3; today every write locks the
store's row first (`core.py::ReachabilityIndex._lock_store`). Adding and removing still read the
rows around the edge and add or subtract the products
(`core.py::ReachabilityIndex._add_direct_edge_unsafe`); a row with no paths left is deleted.

**Set form** (first commit `8b2228f1cf6b`; reads `b88a6f8d0453`, writes `d69ee99ba424`). Made
because rows grow too large: for the synthetic full-size Jira site, the pairs take about 4 GB on
PostgreSQL as sets (measured) against about 610 GB as rows (estimated) (2026-12-25,
[the plan](../tk350-full-size-plan-2026-12-25.md)). A write does the same arithmetic, then
rewrites the changed sets in place (`pairwrites.py::SetWrites`).

## Back to the original idea

v1 and v2 kept a forward structure and a backward structure, separately, in memory. v3 and v4
folded both into one row per pair with two indexes. The set form keeps the two directions apart
again, compressed and in the database:

* `zanzibar_reach_out_v2`: what u reaches, one row per u and chunk of ids. A plain set.
* `zanzibar_reach_in_v2`: who reaches v, one row per v and chunk of ids. The only home of both counts.
* `zanzibar_reach_family_v2` and `zanzibar_reach_where_v2` are lookup aids, so that "which documents
  can u view" does not read everything u reaches.

A pair is in `reach_out` and `reach_in`, or in neither.

## Where this stands today

The set form is the only one (2026-12-29, TK-372). It is on the work branch
`claude/festive-lovelace-90qtk0`, not on `master` or in a release as of that date; `v0.1.3` is
the newest release tag, and it is rows only.

**The last commit that holds the row form is `4df5cb1`**: there both forms are in the tree, so
it is the place to run one against the other. New stores there are kept as sets; the row form is
`models.py::Edge`, `pairstore.py::RowPairs` and `pairform.py::start_in_rows_form`
(`bulk_build.py::bulk_build` with `pair_sets=False`).

## The change log (removed, DEC-50)

Up to `339ef32` the graph index also wrote a row for each pair that became reachable or stopped
being so, into `zanzibar_delta_outbox_v2` (0.1.x: `zanzibar_delta_outbox`), for code that
followed the index and for the cascade, which later took the changes from memory instead. It is
gone; the tuple log stays. An optional, off-by-default form of the log was built and not shipped:
the commit to go back to is named `HERE: the optional change log`
(`git log --grep='HERE: the optional change log' claude/festive-lovelace-90qtk0`).

## How to look at an old version

A shallow clone does not have the old commits, so fetch them first (git refuses `--unshallow`
on a full clone). `0e1bd9e` and the set-form commits are on the work branch, so a clone of
`master` alone needs that branch too.

```sh
git fetch --unshallow
git fetch origin claude/festive-lovelace-90qtk0
git show 606a648a0c1d:legacy/index_v1.py
git show 4df5cb1:src/zanzibar/graphindex/pairstore.py
git worktree add ../index-old 606a648a0c1d    # a whole old tree, beside this one
git worktree remove ../index-old              # when done
```

Without fetching, GitHub serves one file at one commit:

```sh
gh api "repos/averykhoo/graph-reachability-zanzibar-index/contents/legacy/index_v1.py?ref=606a648a0c1d" \
  -H 'Accept: application/vnd.github.raw'
```
