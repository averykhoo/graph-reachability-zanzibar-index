p='formal/CORRESPONDENCE.md'; s=open(p).read()
O='src/zanzibar/graphindex/overlay.py::Overlay'
C='src/zanzibar/graphindex/core.py::ReachabilityIndex'
def rep(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
rep(f"`{C}._add_direct_edge_unsafe` → `::ReachabilityIndex._add_direct_edge_unsafe_impl`, `::ReachabilityIndex._add_db_edges_unsafe`, `::ReachabilityIndex._add_indirect_edges_batch_unsafe`, `::ReachabilityIndex._remove_edge_locked`; since 2026-12-25 also `::ReachabilityIndex._change_edges_from_unreached`, many edges to one object at once (§7.1).",
 f"`{C}._add_direct_edge_unsafe` → `{O}.change_direct` (the edge's own row) and `{O}.change_block` (the products `phat a u * phat v b`, a block of subjects x objects), and `{C}._remove_edge_locked`; since 2026-12-25 also `::ReachabilityIndex._change_edges_from_unreached`, many edges to one object at once (§7.1). The rows are changed in memory and sent when the write call ends (§7.1, the overlay entry).")
rep("`::WildcardIndex._concrete_nodes_of_shape`; shapes from",f"`{O}.nodes_of` (the concrete nodes of a shape); shapes from")
rep(f"delta rows emitted by `{C}._emit` (buffered) and `::ReachabilityIndex._flush_outbox`.",f"delta rows made by `{O}._set` (one per pair that starts or stops being reachable, kept in order) and written by `{O}._send_flips`.")
rep("""`core.py:319-342`; that range is now inside
`src/zanzibar/graphindex/core.py::ReachabilityIndex._add_indirect_edges_batch_unsafe`
(a different function entirely — the P2 batching landed between). `_emit` was
cited at `core.py:31`; that is inside `::ReachabilityIndex.__init__`.""",f"""`core.py:319-342`; that range later held the batch writer of P2, a different function.
2026-12-25 (`TK-349` step 3): `_emit`, `_flush_outbox`, `_add_direct_edge_unsafe_impl`,
`_add_db_edges_unsafe`, `_add_indirect_edges_batch_unsafe`, `_change_edges_piece`, `_closure_rows`,
`_evict_node` and `_name_entity` of `{C}`, `_concrete_nodes_of_shape` of
`WildcardIndex` and `_sync_residue_refs` of `DeltaProcessor` are gone. What they did is in
`{O}`: `_set` / `_send_flips`, `change_direct`, `change_block`, `read_into` / `read_block`,
`kill`, `_name_entities`, `nodes_of` and `_send_records`.""")
rep(f"(`::_SetContext`, read once through `{C}._closure_rows`)",f"(`::_SetContext`, read once through `{O}.read_into` / `::Overlay.read_block`)")
rep("(a thin wrapper installing TWO perf caches — `idx._node_cache_scope()` (N15) and `::DeltaProcessor._stored_cache_scope` (R6-10); neither is part of the modeled algorithm)","(a thin wrapper that opens the write call, `_write_call`, and one perf cache, `::DeltaProcessor._stored_cache_scope` (R6-10); neither is part of the modeled algorithm, §7.1 the overlay entry)")
rep("(`rows = outbox_rows(...)`, then `frontier_start = max((persisted_id(r) for r in rows), default=frontier_start)`), reading `src/zanzibar/graphindex/outbox.py::outbox_rows`",f"(`{O}.listen` at the watermark, then `{O}.hear` per round: every flip since the last round, in order; those that still wait in memory come from there, those already sent, by this call or by somebody else, through `src/zanzibar/graphindex/outbox.py::outbox_rows`)")
rep("is now the cache-scope wrapper: `_node_cache_scope()` (perf N15) plus `::DeltaProcessor._stored_cache_scope` (perf R6-10, 2026-08-20)","is now the wrapper: the write call (`_write_call`) plus `::DeltaProcessor._stored_cache_scope` (perf R6-10, 2026-08-20)")
rep("is now the cache-scope wrapper (both scopes).","is now the wrapper (write call and cache).")
rep(f"kept by `{C}._name_entity`",f"kept by `{O}._name_entities`")
rep(f"  - `{C}._add_indirect_edges_batch_unsafe` raises\n",f"  - `{C}._check_path_counts` raises\n")
rep(f"  - `{C}._add_direct_edge_unsafe_impl` raises\n",f"  - `{C}._region` raises\n")
rep("    `::ReachabilityIndex._change_edges_piece`) asks both bounds too, each as for one edge (additions only).","    `::ReachabilityIndex._check_path_counts`) asks both bounds too, each as for one edge (additions only).")
rep("over the region `_add_indirect_edges_batch_unsafe` already loads.","over the region the write loads.")
rep(f"  `{C}._closure_rows` (since 2026-12-24; `lookup_reverse` before),",f"  `{O}.read_into` (since 2026-12-25; `lookup_reverse` before 2026-12-24),")
rep(f"  `{C}.remove_node` / `::ReachabilityIndex._evict_node`. Lean",f"  `{C}.remove_node` / `{O}.kill`. Lean")
rep("  `src/zanzibar/graphindex/processor.py::DeltaProcessor._sync_residue_refs` from\n  `src/zanzibar/graphindex/processor.py::DeltaProcessor._store_residue` (plus the offline",f"  `{O}._send_records` (since 2026-12-25; `_sync_residue_refs` before) from what\n  `src/zanzibar/graphindex/processor.py::DeltaProcessor._store_residue` leaves (plus the offline")
rep("  it via `::ReachabilityIndex._add_indirect_edges_batch_unsafe`: one chunked\n",f"  it as one batch (since 2026-12-25 `{O}.change_block`): one chunked\n")
rep("### 7.1 Cascade-model gaps (three added 2026-07-26 — they were previously undeclared)\n",f"""### 7.1 Cascade-model gaps (three added 2026-07-26 — they were previously undeclared)

* **NEW 2026-12-25 (`TK-349` step 3) - Python works out a whole write call in memory and sends its
  rows once; the model has one state and no database.** `{O}` holds the rows a call
  has read and changed. Every read of the write (`{C}._write_call`,
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_internal`,
  `src/zanzibar/graphindex/processor.py::_SetContext`, the cascade's frontier) asks it first and the database only for
  what it does not know; `{O}.send` writes what is left at the end. The model's
  `GraphState` is that joined view, so no Lean definition describes code that is gone: the sums of T4,
  the order residue-then-edges, the rounds and the frontier are the same, in the same order (READ).
  What has NO model, and is argued in the docstrings and held by tests only:
  (1) that the joined view equals the state the same steps would have written: memory first,
  `{O}._add`, and rows of a node or an object that is gone are left out of what is
  read; (2) that the end of the call, `{O}.send`, writes that state: an edge counted
  up and down to nothing is never written, an outbox row is, in order, so a consumer sees the same rows
  as before; (3) that a reader outside the call never meets an open one
  (`src/zanzibar/graphindex/overlay.py::_before_statement`, `::_before_commit`), and that a call cut off half way is
  dropped and its commit refused; (4) the sending in between when `src/zanzibar/graphindex/overlay.py::PAIRS_IN_MEMORY`
  pairs wait. The processor also NAMES what an evaluation will read before it starts
  (`src/zanzibar/graphindex/processor.py::DeltaProcessor._declare`), and a read that was not named raises
  `src/zanzibar/graphindex/overlay.py::UndeclaredRead` (`{O}.closed`): the model's evaluation
  reads the whole state, so it has no such refusal, and a refusal only ever aborts a write.
  Nets: `tests/test_tk349_overlay.py` (worlds, routes, three bounds, rows and outbox rows, one
  sabotage per rule), `tests/test_tk349_small_bound.py`, the matrix, the hypothesis campaign and
  `formal/conformance/`.
""")
open(p,'w').write(s)
