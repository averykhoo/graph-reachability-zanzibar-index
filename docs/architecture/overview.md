# Architecture overview

Zanzibar-style relationship/permission indexing: **two evaluation backends with
identical semantics and opposite cost models**, and since 0.1.4 a third that keeps bitmaps in the
database, pinned together by an independent
reference oracle and a validation matrix.

> For current project status and the ranked open items, run `python scripts/task.py
> board` (the task tree is the sole authority since the 2026-09-06 cutover); the root
> [`HANDOFF.md`](../../HANDOFF.md) is the one-hop note it opens with. This file is the
> architecture index — start here for the code, go deeper per file:

| doc | covers |
|---|---|
| [`theory.md`](./theory.md) | the math: path-counting closure (why removal is exact), split wildcard nodes, stratified fixpoints, residues, the star-closed set algebra |
| [`correctness.md`](./correctness.md) | the correctness argument: what's by-construction vs empirically pinned, the redundancy structure, known gaps |
| [`system.md`](./system.md) | the composed system: source-of-truth tuple store + log, the apply step, sync/async schedules, freshness tokens, bootstrap |
| [`graph-index.md`](./graph-index.md) | closure maintenance, path counts, wildcard split-node model, the ≤4-probe check |
| [`index-history.md`](./index-history.md) | how the graph index has stored its pairs, v1 to the set form, and the commit to read each at |
| [`derived-predicates.md`](./derived-predicates.md) | boolean operators in the graph index: taint, leaf routing, the delta processor, residues |
| [`verification.md`](./verification.md) | oracle contract, validation matrix, ParityEngine, paranoia/invariants, hypothesis campaign |
| [`../../formal/ARCHITECTURE.md`](../../formal/ARCHITECTURE.md) | the **Lean formal layer**: a machine-checked proof that both backend algorithms compute `sem` (hence are equivalent), pinned to Python by a conformance harness. Scope is asymmetric — set engine at full scope, graph index only at a documented fragment — which since 2026-08-05 includes `Direct`-arm boolean stores for every graph theorem **except T2a `graph_reached_inv`, still vacuous there**. The exact claim is [`../../formal/FINAL_REVIEW.md`](../../formal/FINAL_REVIEW.md) (§3.0 for the Direct-arm history), and nothing anywhere may claim more than it |
| [`decision-log.md`](./decision-log.md) | load-bearing decisions + rejected alternatives, compressed from the specs |
| [`p13-bulk-build-design.md`](./p13-bulk-build-design.md) | the P13/N18 bulk closure builder for `build_index` (offline bootstrap fast path) |
| [`r4bf-bulk-backfill-design.md`](./r4bf-bulk-backfill-design.md) | the R4-BF in-memory Phase-D boolean backfill used by the bulk builder |
| [`bulk-merge-design.md`](./bulk-merge-design.md) | ⚠ **SKETCH, unbuilt** — batch closure update seeded from EXISTING state; the crux is the coupled invariants the from-empty builders are exempt from |
| [`../spec-deviations.md`](../spec-deviations.md) | dated implementation record: where the builds diverged from the specs and why. Append-only — an entry is true as of its date key, so it is not a status page |
| [`../latent-gaps.md`](../latent-gaps.md) | the companion status page: which of those divergences is **still open today**, what would close it, and which are closed despite how the ledger reads |
| [`../specs/`](../specs/) | the full original design specs (see "Citations" below) |

## The memoization spectrum

Same questions, same answers, opposite place to spend the work:

* **Graph index** (`src/zanzibar/graphindex/`) — memoizes *everything at write time*: the full
  transitive closure as ref-counted edges. `check` is O(1) point reads; writes pay
  O(closure delta), and boolean relations pay the delta-processor cascade on top.
* **Set engine** (`src/zanzibar/setengine/`) — memoizes *nothing across queries*: stores raw tuples
  (`RelationTuple`, the repo's ground-truth table), evaluates memberships on demand with
  bitmap algebra (`MemberSet`), O(1) writes.
* **Bitmap engine** (`src/zanzibar/bitmapengine/`, new in 0.1.4) — the set engine's end of the
  spectrum, but its state is in the DATABASE: roaring bitmaps, one row per (subject, relation)
  and one per (object, relation). A write rewrites the few rows it touches; a read fetches rows
  in rounds and evaluates the schema over them. An application reaches it through
  `src/zanzibar/store/bitmap.py::BitmapStore`. It is not modelled in Lean
  (`formal/CORRESPONDENCE.md` §7.3). Plan and stages: `docs/roaring-build-plan-2026-12-23.md`.

## Module map (live code)

The library is the one package `src/zanzibar/` (distribution `zanzibar`,
`pyproject.toml`); `tests/`, `formal/`, `benchmarks/` and `scripts/` are outside it.

```
src/zanzibar/_autoflush.py   own_autoflush: every entry point that writes, builds or
                         verifies runs with the session's autoflush on (TK-342)
src/zanzibar/_interrupt.py   the mark that keeps an interrupted call from being committed
                         half done (TK-347)
src/zanzibar/bitmap_lookup.py   the bitmap form of a lookup's answer: BitmapLookup, BitmapIds,
                         the id-map contract IdMapTable (TK-318)
src/zanzibar/bitmap_sql.py   join_allowed / allowed_ids_clause: that answer as a SQL condition
src/zanzibar/schema/     shared schema layer (a package; __init__ re-exports the API)
  errors.py              identifier validation, AdmissionRejected & the shared errors
  syntax.py              SchemaAST: Direct/Computed/TTU/Union/Intersection/Exclusion
  rules.py               Entity/RelationalTriple/Filter/Rule, SchemaInfo, RuleSet
  parser.py              DSL tokenizer + parser, parse-time refusals
  boolean.py             boolean derived-predicate compilation (plans, taint, strata)
  compiler.py            compile_ruleset, wildcard scope refusals, parse_openfga_schema
  unparse.py             unparse_schema_ast
  json_frontend.py       OpenFGA JSON front end
  reports.py             w4_fragment_report / graph_admission_report (opt-in)
src/zanzibar/graphindex/
  core.py                ReachabilityIndex: ref-counted closure, cycle pre-check,
                         _lock_store writer serialization
  overlay.py             Overlay: the rows of one write call, worked out in memory and sent
                         to the database once (edges, nodes, residues, outbox rows, names)
  wildcard.py            WildcardIndex facade: bridges, ≤4-probe check (one SQL stmt),
                         derived read path (edge + residue), lookups
  processor.py           DeltaProcessor: stratified IVM cascade for boolean relations
  blocks.py              one stratum of a cascade evaluated as blocks: the same people on many objects at once
  id_map.py              the numbers of the index's names (zanzibar_index_entity_v2), one
                         generation per build; lookup_bitmap answers in them
  cascade_mark.py        marks a cascade that has not finished, so a commit cannot store it
  outbox.py              DeltaOutbox (the change log, off unless store/build.py::set_change_log
                         turned it on): watermark / rows / drain_deltas / SNAPSHOT row
  invariants.py          I1-I13 checker, paranoia mode, delta-scoped verifier
  models.py              Store / Node / Residue / DeltaOutbox; the pair sets
  closure_stream.py      ClosureBuilder: the whole closure from the tuples, object by
                         object, with set operations (no SQL)
  bulk_build.py          build_index's bulk path: feeds ClosureBuilder and writes the rows
src/zanzibar/setengine/
  engine.py              SetEngine: interner (ref-counted, recycled int32 ids),
                         NodeSets, check/expand/lookup, rebuild() from RelationTuple
  memberset.py           star-closed MemberSet (pos/stars/neg) algebra -- the pinned
                         star×boolean table lives here
  setops.py              pluggable SetOps seam: RoaringSets (default) / PySets
  write_journal.py       undoes this engine's writes in memory when their transaction or
                         savepoint is rolled back (TK-341)
src/zanzibar/bitmapengine/   the bitmap engine (internal; BitmapStore is its front door)
  models.py              the four zanzibar_bm_* tables
  storage.py             BitmapView: apply a tuple, build, rebuild, load rows
  admission.py           which writes are accepted, from its own tables
  evaluator.py           lookup: what can this subject reach
  objects.py             who can, check, check_many: from the object's rows
  engine.py              BitmapEngine: the reads behind one door; it never writes
src/zanzibar/store/bitmap.py   BitmapStore: transactions, locks, tuple log and snapshots over
                         that engine; build_bitmap_view. Not imported by zanzibar.store,
                         because importing it registers the zanzibar_bm_* tables
src/zanzibar/store/          the composed system (imports both backends, never imported
                         by them): SchemaRecord (write-once schema source), TupleLog
                         (permanent tuple log = tokens), IndexCursor, TupleSource
                         (validated source-of-truth writes), advance_index (THE
                         apply step), Store (sync/async schedules,
                         freshness-gated reads, refresh(), catch_up()),
                         build_index (offline bootstrap)
tests/
  oracle.py              INDEPENDENT reference oracle: own parser, stdlib only,
                         pointwise, boolean-aware. Ground truth for semantics.
  parity.py              ParityEngine: all backends in lockstep per op
  test_matrix.py         THE validation matrix (4-way, boolean stores included)
  snapshots/             compiled-RuleSet goldens (byte-identity gate)
```

## Renamed in TK120 (2026-10-06)

The key for FROZEN / ACTIVE-PLAN docs, closed task rows and history files, which keep the
old names on purpose. There are no compatibility shims: the old names do not import.

| before | after |
|---|---|
| `zanzibar_utils_v1.py` / `zanzibar_utils_v1` | `src/zanzibar/schema/` / `zanzibar.schema` (split into submodules, see the map above) |
| `index_v4/` / `index_v4` | `src/zanzibar/graphindex/` / `zanzibar.graphindex` |
| `setengine/`, `connectedstore/` | `src/zanzibar/setengine/`, `src/zanzibar/connectedstore/` |
| `legacy/` (v1-v3 indexes) | deleted; `MultiSet` -> `zanzibar.graphindex.multiset`, itself deleted 2026-12-25. Where to read v1-v3: [`index-history.md`](./index-history.md) |
| `StoreV4` / `NodeV4` / `EdgeV4` (table `store_v4` / `node_v4` / `edge_v4`) | `Store` / `Node` / `Edge` (`store` / `node` / `edge`) |
| `ResidueV1` / `ResidueRefV1` (`residue_v1` / `residue_ref_v1`) | `Residue` / `ResidueRef` (`residue` / `residue_ref`) |
| `DeltaOutboxV1` (`delta_outbox_v1`) | `DeltaOutbox` (`delta_outbox`) |
| `TupleV1` (`tuple_v1`) | `RelationTuple` (`relation_tuple`) |
| `SchemaV4` (`schema_v4`) | `SchemaRecord` (`schema_record`) |
| `TupleLogV1` / `IndexCursorV1` (`tuple_log_v1` / `index_cursor_v1`) | `TupleLog` / `IndexCursor` (`tuple_log` / `index_cursor`) |
| `NodeV2` | deleted (dead code) |
| `tests/test_index_v4{,_core,_models}.py`, `tests/test_zanzibar_utils.py` | `tests/test_graphindex{,_core,_models}.py`, `tests/test_schema.py` |

Constraint and index names follow their tables (`node_v4_unique_constraint` ->
`node_unique_constraint`). A dated `file::symbol` cite into the old schema module maps by
symbol: the plan doc `docs/tk120-repo-restructure-2026-10-05.md` records which submodule
each top-level name went to.

**Tables renamed again in TK122 (2026-10-07):** every table name in the right-hand
column above now carries a `zanzibar_` prefix (`node` -> `zanzibar_node`, ...), and so do the
explicit constraint names (`zanzibar_node_unique_constraint`) and index names
(`ix_zanzibar_edge_store_object`). Class names did not change. Since TK-372 the graph index's
tables, constraints and indexes also end in `_v2` (`zanzibar_node_v2`). The tables no longer set
`extend_existing`, so a clash with a consumer's own table is a loud `InvalidRequestError`,
never a silent merge (`tests/test_tk122_table_namespace.py`). Why:
`docs/pypi-readiness-2026-10-07.md` sec 2 B2.

## Renamed in TK123 (2026-10-15)

The same kind of key, for the public API break (`TK123` item 3; plan
`docs/tk123-api-review-2026-10-14.md` § S1). No compatibility shims: the old names do not
import (`tests/test_tk123_rename.py`, which also fails if a shipped string names them).

| before | after |
|---|---|
| package `src/zanzibar/connectedstore/` / `zanzibar.connectedstore` | `src/zanzibar/store/` / `zanzibar.store` |
| class `ConnectedStore` | `Store` (import it from `zanzibar.store`) |
| module `connectedstore/store.py` / `zanzibar.connectedstore.store` | `store/_store.py` / `zanzibar.store._store` |
| graph-index model `zanzibar.graphindex.Store` (`graphindex/models.py::Store`) | `IndexStore` |

Unchanged on purpose: the table `zanzibar_store` (0.0.x databases must open), and the test
file names `tests/test_connectedstore*.py` (FROZEN docs and `formal/verify.sh` cite them by
path). So a pre-2026-10-15 cite `connectedstore/store.py::ConnectedStore.X` maps to
`store/_store.py::Store.X`, and any other `connectedstore/<m>.py` to `store/<m>.py`. The
`zanzibar.graphindex.Store` row of the TK120 key above is today's `IndexStore`. Lean
docstrings under `formal/lean/` still cite the old paths (left untouched to avoid a Lean
rebuild for comments; this key maps them).

## Key semantics (pinned -- see decision-log.md for why)

* **Strict ∀⇒∃**: no vacuous grants; a star grant reaches concretes only if instances
  exist. Object-side `'*'` queries are intensional, per branch; subject-side `'*'`
  queries are **flow-through** (a `user:*` subject resolves through granted usersets,
  a literal-subject reading — blind-audit D1; unverified against OpenFGA, whose check
  refuses a `user:*` subject on a `but not` relation).
* **TTU parents are STORED tupleset tuples**, never computed membership (the oracle's
  `ttu_leaf` reads raw tuples -- authentic Zanzibar). A TTU over a derived relation
  with no direct restrictions is constantly empty.
* **Raw tuples are a set** (duplicate add = idempotent no-op at the tuple API
  boundary); the graph core stays ref-counted internally because two *different* raw
  tuples can rewrite to the same derived edge.
* **Identifiers**: writes validate `[A-Za-z0-9_./@+=-]` (1-256); `*` reserved for
  wildcards, `...` for the bare subject predicate, `.` reserved in *declared relation
  names* (compiled leaf predicates are `<relation>.<index>`). Reads are lenient.
* **Validity parity**: both live backends accept/reject the same op sequences;
  rejected ops roll back completely everywhere (I12).

## Citations in code comments

Three spec series are cited by section number; all live in `docs/specs/`:

* `spec §N` in `src/zanzibar/graphindex/{core,wildcard,models}.py` and wildcard tests →
  `wildcard-materialization-spec.md`
* `spec §N` in `src/zanzibar/setengine/*` and set-engine/matrix/oracle tests →
  `set-engine-spec.md`
* `boolean spec §N` anywhere → `graph-boolean-ivm-spec.md`

Where a spec and the code disagree on a name, the code wins; behavioral divergences
from the boolean spec are recorded in `docs/spec-deviations.md`.

## Running things

Conda env named after the repo folder. The gate is `bash formal/verify.sh`, run in
phases — and since 2026-07-27 that includes `tests/`, which used to sit outside it
(running the backend suite was an agent typing `pytest tests/` and reading the tail).
Counts ARE now enforced: every phase carries a `-ge` floor, so growth is free and
losing coverage is loud. Still re-measure rather than quoting a number from prose —
`formal/FINAL_REVIEW.md`'s header explains why a count is never coverage. The suite
exceeds the ~10-min agent command cap; run it cap-safe per
[`../gate-runbook.md`](../gate-runbook.md), which lists every floor and budget.

```
"C:/Users/user/anaconda3/envs/graph-reachability-zanzibar-index/python.exe" -m pytest -q
```

Nothing needs installing for that: `pytest.ini` puts `src` on the path and the repo-root
`conftest.py` refuses a `zanzibar` imported from anywhere but this checkout. For scripts
outside pytest, `pip install -e . --no-deps --no-build-isolation` into the env.

### Supported database backends

**SQLite** for dev/test and **PostgreSQL** for the real server. **MySQL is not
supported** and never was exercised; stale InnoDB prose is treated as a bug here, not
as harmless colour (a wrong InnoDB claim was half the justification for accepting
`SERIALIZABLE`, which turned out to reproduce a live authorization fail-open —
`../spec-deviations.md` 2026-07-27).

* **`READ COMMITTED` is the only accepted isolation level.** `TupleSource` and
  `Store` raise `UnsafeIsolationLevel` at construction for anything else,
  SERIALIZABLE included; the check is a no-op on SQLite, which has no server-side
  level to pin.
* **The PostgreSQL leg of the gate** is `verify.sh pg` (every test module that reaches
  `tests/dbengine.py`): tiled in CI (`postgres-tile` jobs, judged by `postgres`), optional locally
  (`docs/gate-runbook.md` § 1b). Without a DSN `tests/test_postgres_ha.py`
  is dropped at COLLECTION (`tests/conftest.py`), not skipped at run time — `verify.sh`
  tolerates zero `skipped`, and a tolerated skip is how coverage leaks out of a gate
  while it keeps printing green. `ZANZIBAR_PG_REQUIRED=1` keeps it collected and turns a
  missing DSN into a hard error. The other modules run on SQLite when no DSN is set.
* **The dialect-specific surface is deliberately tiny** — everything else is
  flavour-agnostic SQLModel/SQLAlchemy. It is exactly `src/zanzibar/graphindex/core.py::is_sqlite`,
  `src/zanzibar/graphindex/core.py::take_row_write_lock`, and
  `src/zanzibar/store/source.py::assert_read_isolation`. Put new dialect branching in those
  three places; do not spread it through call sites or documentation.

Deps: `sqlmodel`, `pytest`, `pyroaring`, `hypothesis` (+ `psycopg2-binary` for the
PostgreSQL leg only). Paranoia mode (invariants inside
every commit) is ON by default **in tests only** (`tests/wildcard_helpers.make_wildcard_index`).
`Store` does now wire it — `ZANZIBAR_PARANOIA` or a constructor argument, tiered —
but `DEFAULT_PARANOIA` is OFF, so a stock production deployment still runs with the I1–I13
layer dark. That default is a decision (no write cost is imposed without consent), not an
oversight, and `ZANZIBAR_PARANOIA=residue` is the recommended setting for anything
security-sensitive. It checks at commit what the write wrote and deleted (TK-389), to
refuse the write that would leave a dangling residue id (the ZT-P0-1 escalation class); it
does not find damage already stored elsewhere, or every faulty write. The full checker costs ~2x runtime;
`HYPOTHESIS_PROFILE=deep`
enables the heavy fuzzing profile locally.
