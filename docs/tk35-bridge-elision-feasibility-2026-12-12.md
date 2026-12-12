# TK-35 feasibility: sink/source bridge elision (2026-12-12)

Status: FROZEN (a feasibility verdict, not a plan). Written by a fable subagent of session 2026-12-12a at the owner's request (DEC-41); its claims are labelled READ / REASONED / UNVERIFIED by that agent and were not re-verified first-hand by the coordinator.

# TK-35 feasibility: sink/source bridge elision (fable, DEC-41, 2026-12-12)

Read-only study. Nothing tracked was changed. Provenance labels: READ = first-hand this run,
REASONED = argued from what was read, UNVERIFIED = not checked.

## Verdict

FEASIBLE to do correctly (keep the row), but not worth building now: it should stay SOMEDAY
behind a stated trigger. A precise, decidable, tuple-independent safety condition exists for
the sink (out-bridge) half. The source (in-bridge) half has no real instances. The cost is
dominated by Lean, not Python.

## What exists today (READ)

- `src/zanzibar/schema/rules.py::SchemaInfo.bridged_in_shapes` drops bare `(T, '...')` shapes:
  the existing structural rule. `::SchemaInfo.bridged_out_shapes` returns every
  `object_wildcard_shapes` entry, comment "Sink-shape elision is a future optimization".
- `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_own_bridges` is the only bridge
  writer; it, `::_strip_bridges`, `::_bridge_degree`, `::backfill`,
  `graphindex/invariants.py` (I3), `graphindex/bulk_build.py` and `bulk_backfill.py` all read
  `bridged_out_shapes`. Probe gating reads `object_wildcard_shapes` separately
  (`wildcard.py::WildcardIndex._check_internal`, probes 3 and 4). So the code is already
  factored for "declared but not bridged".
- `wildcard.py::WildcardIndex.lookup_reverse` already unions the `w_all` node's reverse set
  for a declared shape, so it does not depend on the out-bridge.
- `wildcard.py::WildcardIndex.lookup` returns a `(T, p, 'all')` marker for a reached `w_all`;
  `tests/test_lookup_oracle.py` property G1 accepts "node id OR 'all' marker" as coverage.
- `src/zanzibar/schema/compiler.py::_expand_object_wildcard_shapes` closes the declared shapes
  over the rewrite rules (so `(doc, editor)` pulls in `(doc, viewer)`).
- `compiler.py::_reject_object_wildcard_scope` refuses object wildcards on derived relations
  and on TTU targets/tuplesets of tainted plans; `::_reject_doubly_bridged_shapes` refuses a
  literal `[T:*#p]` that is also an object-wildcard shape.
- Lean models the out-bridge: `formal/lean/ZanzibarProofs/GraphIndex/ObjStarWrite.lean`
  `GraphState.bridgedConcrete` / `GraphState.ensureBridges` (CORRESPONDENCE.md row, line 414
  as of 2026-12-12). `formal/audited_theorems.txt` pins `graph_correct_objStar`,
  `graph_complete_objStar`, `backend_equivalence_objStar`, `no_ghost_grant_objStar`,
  `exclusion_effective_objStar`, `ensureBridges_plainCount`, `structInv_ensureBridges`.
- Precedent for this bug class: `src/zanzibar/graphindex/processor.py` lines 80-83 (as of
  2026-12-12) record that an earlier elision (`_keys_referencing`, N3 leaf-kind) "was UNSOUND
  and produced an authorization escalation", pinned by
  `tests/test_reg14_residue_gc_elision.py`. TK-35's own row cites BL-1.

## The safety condition (REASONED)

Dual of the bare-shape rule. The bare rule says: nothing points INTO a `'...'` node, so a
bare hop is only ever the leading hop, which probe 2 covers. The dual: if nothing ever points
OUT of a concrete `(T, x, p)` node, the `w_all(T,p) -> (T,x,p)` hop is only ever the trailing
hop, which probe 3 (and probe 4) covers.

A declared object-wildcard shape `(T, p)` (after `_expand_object_wildcard_shapes`) is a SINK
when all hold, all read off the compiled schema:
1. no Filter admits `(T, p)` as a SUBJECT shape (no `[T#p]` restriction anywhere);
2. no Rule's then-pattern can produce subject type `T` with subject predicate `p` (no TTU
   `p from ts` whose tupleset admits `T`);
3. `(T, p)` is not in `bridged_in_shapes` (so not crossable, no in-bridge out of the node);
4. `(T, p)` is not a derived or leaf family, and no boolean plan or `self_seeds` entry reads
   its closure rows (today mostly guaranteed by the compile refusals; must be asserted, not
   assumed);
5. the sink set is a field populated only by `compile_ruleset` (like
   `unremovable_node_shapes`), empty for a hand-built `SchemaInfo`, so the raw facade stays
   conservative.

Why later writes cannot break it: the condition is about which SHAPES a write may have, and
write admission is by static Filters/Rules on a static schema. Tuples change, admissible
shapes do not. The risk is a write path that bypasses the filters (a new rewrite, a
processor write, a raw `WildcardIndex.add_tuple` under a compiled `SchemaInfo`).

Source (in-bridge) elision: a bridged-in userset shape whose concretes can never have an
incoming edge is a relation that can never have members. No real instance. Drop that half.

## Measured cost of bridges today (READ, one-off probe, 2026-12-12)

Inline probe through `benchmarks/_harness.py::build_graph`, schema `doc.viewer: [user]`,
shape `(doc, viewer)` declared, N docs each with one viewer, K users granted on `doc:*`
versus on `doc:d0`. `Edge` row counts (sqlite in-memory, paranoia off), exit code 0:

| K | N | rows with `doc:*` grants | rows with concrete grants |
|---|---|---|---|
| 10 | 100 | 1210 | 210 |
| 20 | 200 | 4420 | 420 |
| 40 | 400 | 16840 | 840 |

So the out-bridge costs K x N closure rows on a sink shape; elision would make it K + N.
Spec section 3.6 calls this "the accepted trade" and says "do not fix".

But nobody pays it: `benchmarks/atlassian_scale_bench.py` builds with
`object_wildcard_shapes=frozenset()`; `tests/atlassian_worlds.py` and
`benchmarks/atlassian_scale_gen.py` contain no object wildcard (grep, 0 hits);
CORRESPONDENCE.md (line 759-760 as of 2026-12-12) records both bridged sets EMPTY on all 23
schemas of that census. Object wildcards have no DSL syntax, are outside `W4Fragment`, and
warn `UnprovenExtensionWarning`. No tracked benchmark measures bridge cost.

## Costs and risks

1. Lean (the main cost). `ensureBridges` is unconditional in the model and seven audited
   theorems rest on it. Elision changes the modeled algorithm. Either re-prove the objStar
   family with a `isSink` predicate (new decider, Python twin, differential pin) or log a
   section 7 gap, which turns an existing proof into a proof of dead code for sink shapes.
   The second option is an assurance loss bought for an unmeasured perf gain.
2. Persisted stores. Stores built before the change hold out-bridges that I3 would then call
   illegal ("concrete of non-bridged-out shape has a w_all->concrete bridge",
   `graphindex/invariants.py`), and `_bridge_degree` would miscount them for GC. Needs a
   strip migration; `WildcardIndex.backfill` only adds.
3. Admission shift. Fewer closure rows changes which writes hit
   `ZANZIBAR_MAX_CLOSURE_FANOUT` and `MAX_PATH_COUNT`. More permissive, both backends still
   agree (the cap is graph-derived and atomic), but it is an observable change.
4. Forward `lookup` representation: sink concretes move from `node_ids` to marker-only.
   G1 accepts it; exact pins in `tests/test_lookup_oracle.py` may need review. UNVERIFIED:
   whether any consumer or test compares graph `node_ids` to the set engine's exactly on
   object-wildcard schemas, and what `expand` does.
5. Condition 4 above is UNVERIFIED in detail: I did not trace every processor reader.

## Assurance plan if it is ever built

- Python decider `sink_shapes` on `SchemaInfo` + a Lean `isSink` twin, differential-pinned
  like `w4_fragment_report`.
- Matrix/hypothesis: run every object-wildcard corpus schema with elision on, 4-way, plus a
  permanent sabotage test that forces one NON-sink shape into the sink set and must go red on
  a named check.
- I3 rewritten to "bridge iff not sink"; migration test on a pre-change store.
- Lean: re-prove the objStar family under `isSink`, or an honest section 7 entry.

## Size

L with the Lean re-proof (Python alone is M: property, lookup pins, I3, bulk paths,
migration). M if a section 7 gap is accepted, which I do not recommend.

## Open calls

- Keep at SOMEDAY with a trigger ("an app schema uses object wildcards at scale and the
  K x N rows are measured in a tracked benchmark"), or close as won't-do. Keeping costs
  nothing; closing loses nothing either, since this file's condition can be copied to the
  row. Owner priority call.
- If built: Lean re-proof (L, keeps the objStar theorems true of the code) versus section 7
  gap (M, loses them for sink shapes).
