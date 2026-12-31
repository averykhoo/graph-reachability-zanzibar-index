FROZEN 2026-12-31 (session 2026-12-26a): TK-372 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, row TK-372.

# The in-memory count referee (step S4 of `tk372-cut-over-plan-2026-12-27.md`)

## Plan (REASONED, written before the edit)

- `tests/count_referee.py`: direct edges as a multiset; closure, direct counts and path counts
  computed outright from them; imports nothing from the package.
- Meaning of the counts (read in `graphindex/core.py::ReachabilityIndex._add_direct_edge_unsafe`
  and `pairaudit.py::_Audit.checked_pairs`): `direct_edge_count` is how many times the direct edge
  was added; `indirect_edge_count` is the number of ALL paths, direct edges included, an edge
  added `d` times being `d` edges.
- `tests/test_tk372_count_referee.py`: referee = `RowPairs` = the set form on random histories.
- Referee comparisons added to `test_tk367` to `test_tk370`; nothing removed.

## Results (RUN, 2026-12-27)

- SQLite, `test_tk372` with `test_tk365`, `366`, `367`, `368`, `369`, `370`: first run `2 failed, 334
  passed` (a history floor of the new module, and `test_tk365`'s pair-read census, which now lists the
  new lines); both fixed, `test_tk372` and `test_tk365` then `43 passed`.
- PostgreSQL 16, `ZANZIBAR_PG_REQUIRED=1` with `-p scripts.pg_leg`: `304 passed`. Tests collected /
  that held a server connection: `test_tk367` 106/105, `test_tk368` 49/48, `test_tk369` 48/48,
  `test_tk370` 85/84, `test_tk372` 16/14.
- Planted faults, all red: six kept in `test_tk372::test_sabotage`; the runs against the older modules
  are in their docstrings.

## What compares with what (RUN unless said)

| comparison | where | the direct edges come from |
|---|---|---|
| referee = rows = sets: pairs, both counts, nodes, reference counts, every `RowPairs` / `SetPairs` read, after each write of random histories (adds, removes, node removal, repeated edges, refused cycles) | `test_tk372_count_referee.py::test_random_histories` | the history itself |
| the same with `T:*` and `*` bridges, through `WildcardIndex` | `::test_histories_with_wildcard_bridges` | the history, plus the bridge rule written in the test |
| `SetPairs` reads = `RefereePairs` over the history's dictionary, beside the rows | `test_tk368_pair_facts.py::compare`; `::test_the_referee_comparison_needs_no_edge_rows` | arbitrary counts of the test's `Model`; no closure is computed |
| stored counts = closure of the stored direct counts, and node reference count = direct edges at it | `test_tk370::state`, `test_tk369::referee_closure`, `test_tk367::differences` | the store's own (REASONED: not independent of the writer; only the path counts and the reference column are checked) |

`test_tk369::internals` also compares `lookup_reachable`, `lookup_reverse`, `_direct_incoming`,
`check_reachable_by_id` and `direct_edge_exists_by_id` of both forms with that closure.

No wrong count of the set form was seen.

## For S10

- `test_tk368`: drop `world.rows` from `Both.referees`, the edge statements in `Both.write`, and the `rows` uses in
  `test_long_lists_and_the_borders_of_the_layout` go with `referees`; `history(..., edge_rows=False)` is what is left.
- `test_tk372`: drop `'rows'` from `FORMS` and `_RowsSorted`.
- `test_tk370`, `test_tk367`, `test_tk369`: drop the rows side; the referee call stays.
- `test_tk365_pairstore.py::_ALLOWED` / `_MOVED`: the guard goes with `Edge`.

## Not covered (REASONED)

- At the level of the composed store (tuples), no referee derives direct counts from the history: that
  would need the rules, the processor and the bridges, which are the product. A wrong direct count
  that keeps the closure, the reference counts and the answers right would pass after S10.
- Node removal with wildcard bridges (`WildcardIndex.remove_node`) is not in the referee history.
- Crossing middles (a shape bridged both ways) are only in the closure check of `test_tk370` and others.
- `MAX_PATH_COUNT` and the fan-out cap are not modelled;
- The batch write `core.py::ReachabilityIndex._change_edges_from_unreached` is reached only through
  `test_tk370`'s processor histories (UNVERIFIED that they take it).
