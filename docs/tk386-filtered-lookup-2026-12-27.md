# TK-386: `Store.lookup` filtered by type or relation reads only what it answers

FROZEN 2026-12-27 (session 2026-12-26a): TK-386 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, row TK-386. Freeze when it closes.

Labels: **RUN** (executed, literal numbers), **READ** (first-hand in the code), **REASONED** (argued, not run).
4 cores shared with other agents' tests and builds; load beside the numbers (5 to 8 throughout).

## The waste (READ)

`store/_store.py::Store.lookup` ran the unfiltered `WildcardIndex.lookup`, then `::WildcardIndex.filter_result`, which
loads a `Node` object for every id reached. `::Store.result_keys`, the way from the answer to names, loaded every `Node`
again (`::Store._node_keys` over `ReachabilityIndex._load_nodes`).

## What was built (READ)

No table change, both forms.

- `graphindex/wildcard.py::WildcardIndex._lookup_filtered`, which `Store.lookup` calls when either filter is given.
  For a plain subject one statement reads the pairs of the matching objects and the residues of the matching derived
  families (`::WildcardIndex._matching_rows`; on sets `graphindex/pairreads.py::reached_of`).
- A userset that applies the self-relation still takes `::WildcardIndex._self_lookup`, which now leaves out objects of
  other types and relations before it reads or checks them. Its closure reads take the filtered statement; when derived
  objects of the kind are to be checked, who the subject reaches is still kept for those checks (`::_keep_reach`), as
  before. What such a read computes is unchanged (TK-356 replaces the loop).
- Inside a write call (an open `Overlay`) it is `filter_result(lookup())`, which sees the staged rows.
- `lookup_bitmap` for a userset subject goes the same way (`::WildcardIndex._forward_names`).
- `Store.result_keys` / `excluded_keys` select three columns by primary key, 900 ids at a time; type and predicate
  strings are shared. A dead or foreign id raises `StaleLookupIds` with the same ids as before.
- `lookup`, `lookup_reverse`, `filter_result` and every content-pinned function are unchanged. `CORRESPONDENCE.md`
  names the new functions (their anchors are not content-pinned).

Each filter alone is supported by the same statements with one condition fewer, so neither was left to the old path.

## Why the answer is the same (REASONED; RUN by the tests)

`filter_result` keeps entries by the `(type, predicate)` of the node, marker or key, so putting that condition on the
node in the statement keeps the same set. Residues are only on derived families, so only those of the kind are asked.
`excluded_node_ids` and `implicit_excluded_keys` are empty from a forward lookup; a wildcard's exclusions act inside
`::_granted_by_residues`, unchanged. Leaf families are left out as before (`reach_where` omits them; the rows form tests
each row). One statement for a plain subject replaces up to four, so its pairs and residues are of one moment.

## A trap found on the way (RUN)

The first form of the names query had `store_id = ?` beside `id in (...)`. SQLite then read the store's whole unique
index for every chunk (`SEARCH zanzibar_node USING COVERING INDEX sqlite_autoindex_zanzibar_node_1 (store_id=?)`); on
full Jira it did not finish in ten minutes. `store_id || '' = ?` keeps it on the primary key, as
`graphindex/id_map.py::numbers_of` does. `tests/test_tk386_filtered_lookup.py::test_every_statement_takes_an_index`
pins the plan.

## Times, full-size Jira, sets form (RUN)

`/var/tmp/tk367full/jira.sets`, `mode=ro&immutable=1`. `Store.lookup(user, object_type=, relation=)`, then
`result_keys` and `excluded_keys`. A `Store` cannot be opened on a read-only file (it takes the writer's lock), so the
object was assembled by hand; every method measured is the library's. Seconds: lookup + names. MB: peak RSS of the
whole path over the process before the call. Before = `66d66b2`.

| subject, filter | ids answered | before | after |
|---|---|---|---|
| `u101`, `ticket` `can_view` | 883,244 | 70.6 + 30.9 s, 4,792 MB | 5.6 + 5.4 s, 224 MB |
| `u121`, `ticket` `can_view` | 929,536 | 74.4 + 21.6 s, 5,981 MB | 3.2 + 3.6 s, 228 MB |
| `u652`, `ticket` `can_view` | 945,164 | 100.7 + 19.1 s, 6,701 MB | 3.6 + 4.1 s, 231 MB |
| `nobody` (no node), `ticket` `can_view`: the public tickets | 92,168 | 7.2 + 3.0 s, 509 MB | 3.2 + 0.3 s, 50 MB |
| `nobody`, `ticket` `can_edit`: sees nothing | 0 | 5.3 s, 509 MB | 1.2 s, 2 MB |
| `u121`, `ticket` (type alone; measured by the independent check) | 2,916,933 | 65.8 + 66.5 s, 6,164 MB | 12.4 + 9.5 s, 724 MB |
| `nobody`, `ticket` (type alone; same) | 247,217 | 5.1 + 4.2 s, 514 MB | 8.2 + 0.8 s, 130 MB |
| `u121`, `project` (type alone) | 6,160 | 67.5 + 0.2 s, 5,982 MB | 0.7 + 0.0 s, 7 MB |

Of the 230 MB, the lookup itself is about 100 MB; the rest is the set of name tuples the caller gets. Every before and
after pair has the same digest of node ids, markers, excluded ids, implicit keys and names.

## Times, rows form (RUN)

Jira at f = 0.05 with 100 users, built by `build_index` on SQLite (the world of TK-381), `ticket` `can_view`, warm.

| subject | ids | before | after |
|---|---|---|---|
| `u10` | 46,898 | 4.67 + 0.88 s, 294 MB | 1.12 + 0.15 s, 14 MB |
| `u7` | 48,236 | 4.86 + 1.13 s, 302 MB | 1.10 + 0.16 s, 14 MB |
| `u28` | 49,152 | 5.36 + 0.73 s, 324 MB | 1.09 + 0.16 s, 14 MB |
| `nobody` | 5,832 | 0.89 + 0.06 s, 33 MB | 0.34 + 0.02 s, 5 MB |
| `nobody`, `can_edit` | 0 | 0.85 s, 33 MB | 0.30 s, 2 MB |

Equal digests. On rows the statement still walks the subject's own closure rows in the database (no index by object
kind); only the matches leave it.

## `lookup_reverse` with filters (RUN, READ)

It does load a `Node` object for every subject of the one object twice (`_classify_ids`, then `_filter_shapes`), but
that is bounded by the subjects of one object, not by the store: full Jira `ticket:T0`, 1,000 users, 0.07 s warm and
4 MB; a public ticket (one marker), 2 MB. Not changed (REASONED: nothing to gain at these sizes, and `lookup_reverse` is
a content-pinned anchor).

## Sabotage (RUN)

The literal red outputs are in the docstrings of `tests/test_tk386_filtered_lookup.py`.

## Checked (fast-checked: no gate run)

- SQLite (RUN): the module, the modules of TK-381, TK-369, TK-366, TK-138, TK-156, TK-349 (lookup once), TK-318, TK-154,
  TK-155, TK-185, TK-179, TK-304, TK-123 and TK-169, `test_lookup_oracle.py`, `test_matrix.py`, `test_reads.py`,
  `test_userdocs_examples.py`, `test_tk120_package_layout.py`, `test_claim_rot_gate.py`. Green. The skips of that run
  are `formal/conformance/test_conformance_leaf_rules.py`, which needs the Lean `zcli` this worktree has not built.
- PostgreSQL 16, own server (RUN): the module and the modules of TK-381, TK-369, TK-156, TK-318, TK-154 and TK-349.
  Green, none skipped.
- `scripts/lint_gate.py`, `scripts/handoff_lint.py`, `anchor_check.py`, `claim_rot.py --check` after `--generate` (two
  lines added to the pin, both new anchors): clean.

## Not done

- No timing on PostgreSQL, and no plan there with real statistics; it was used for correctness and, with
  `enable_seqscan` off on a small world, for plans.
- No full-size timing of a userset subject: its loop is TK-356's.
- On full Jira a filtered question about a derived relation reads the residue of each object of that family that has a
  star (1.2 s for an answer of nothing). A partial index would fix that and is a table change (TK-379 part 2).
- `lookup_reverse`, `SetEngine.filter_result` and the bitmap view are untouched.
