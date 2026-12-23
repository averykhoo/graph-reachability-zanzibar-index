# TK-332: bitmap engine design (the third backend), 2026-12-12

**ACTIVE-PLAN, opened 2026-12-12 (session 2026-12-12c), for `TK-332`. The body is provenance, not a living status.**
Live state is the task row (`context-engine task show TK-332`). Corrections append **dated at the top**, never
edited into the body. Freeze it when `TK-332` closes. Owner words: `docs/decisions/DEC-43-*.md` (the ask) and
`docs/decisions/DEC-42-*.md` with its 2026-12-12c amendment (the bar: under 0.5 s per lookup at every result size;
1 s tolerable only for 1,000+ results, because paging bounds the wait).

Author: a `claude-fable-5-2` design agent (the owner asked for fable, DEC-43). **Nothing here is built or measured.**
Every claim carries a provenance label:

- **READ** = I read the named file or symbol first-hand this session.
- **REASONED** = my inference from READ facts. Not run.
- **UNVERIFIED** = not checked; a guess or a number carried from elsewhere.

What I read first-hand: `src/zanzibar/setengine/memberset.py`, `setops.py`, `models.py` in full;
`src/zanzibar/setengine/engine.py::Interner`, `::NodeSets`, `SetEngine._reset_state`, `._apply_add`, `._apply_remove`,
`._validate`, `._would_cycle`, `._check_eval`, `.lookup` / `._lookup`, the head of `.expand`;
`src/zanzibar/graphindex/core.py` (module head, `MAX_PATH_COUNT`, `DEFAULT_MAX_CLOSURE_FANOUT`,
`ReachabilityIndex._add_direct_edge_unsafe_impl` head, `._remove_edge_locked`); `graphindex/models.py::Edge`,
`::Residue`, `::ResidueRef`; `graphindex/processor.py` (module docstring, the N3 note, `DeltaProcessor.run_cascade`,
`._run_cascade` head, `._reconcile` head, `._solve_scc`); `src/zanzibar/store/source.py::assert_read_isolation`;
`tests/fga_schemas/jira.fga` and `confluence.fga`; `docs/tk314-scale-results-2026-12-06.md` in full; rows `TK-318`,
`TK-326`, `TK-332`. **Outline only (symbol names, not bodies):** `graphindex/wildcard.py`, `schema/compiler.py`,
`schema/boolean.py`, `schema/rules.py`, `tests/test_matrix.py`, `tests/parity.py`, `store/_store.py`, `store/apply.py`.
Anything said about those bodies is REASONED or UNVERIFIED and marked so.

**Note 2026-12-23 (run, fix round after the independent check in `docs/evidence/tk332-check-2026-12-23/`).**
Store ownership is now asked on every public read, write and rebuild, once per transaction
(`src/zanzibar/bitmapengine/engine.py::BitmapEngine._refuse_store_owned`); its docstring states what that leaves.
Still open: a plain `SetEngine` that writes the store while a `BitmapEngine` is open on it leaves a stale ALLOW until
`rebuild()` or a reopen. No read can see it cheaply, because a deleted `RelationTuple` row leaves no trace and the set
engine keeps no per-store version; closing it means `SetEngine` bumping one on every write (REASONED, not built). The
lost re-add after such a removal is now refused. Pin:
`tests/test_bitmap_storage.py::test_a_plain_set_engine_writing_behind_a_live_engine_is_a_known_limit`.

**Correction 2026-12-23 (run, attack round on stages 1 and 2).** Section 7.3 item 7 is wrong: the byte-level
restoration property does NOT go red on an off-by-one container split. The wrong layout is self-consistent, so add
then remove restores the same wrong bytes. What goes red is a check that a segment row holds only its own
65,536-block, on ordinals that straddle the boundary: `storage.py::BitmapStore.check_invariants` and
`tests/test_bitmap_storage.py::test_restoration_across_the_container_boundary`. Section 4.1 "never reused" also needs
a limit: a rollback removes the entity row, and the ordinal goes to the next name (`models.py::BmEntity.nonce` detects it).

---

## 1. Verdict

**Build shape (c): a "transposed set engine" on disk, with materialization as a per-relation dial, not as the
foundation.** Three parts:

1. **L0, the base (always): every stored tuple as two roaring-bitmap adjacency rows**, object to subjects and
   subject to objects, over stable per-type entity ordinals. This is the set engine's `node_sets` and `member_of`
   (`SetEngine._reset_state`, READ) persisted. Tuples are a set, so L0 needs no counts and a removal is a bit clear.
   This is the owner's "id, parents, children".
2. **Reads are set-at-a-time evaluation of the schema with one side bound.** `lookup(s)` binds the SUBJECT and
   computes, per `(type, relation)`, a bitmap of OBJECTS, bottom-up over the schema: union / intersection /
   difference of object bitmaps, and "image" steps that push an object set across a stored edge family (a TTU
   tupleset, or a userset-subject grant). `and` / `but not` are applied to the subject's own object sets, so they
   are applied after the union over the subject's usersets by construction (the TK-332 trap cannot occur).
   `expand` / `lookup_reverse` bind the OBJECT and reuse the `MemberSet` algebra. `check` is demand-driven over the
   object's upward cone.
3. **Pins (optional, per relation key): persist `F[s][(T, r)]`, the subject's object bitmap, for chosen relations.**
   A pinned relation gives the owner's "roaring bitmap per user in constant time". Pins are maintained by
   **re-evaluation of the affected subjects, never by patching a pin from its own old value** (stolen from the
   delta processor: "Deltas are invalidation signals, never state transfers", `processor.py` module docstring, READ).
   The owner's "materialized ancestors and descendants" is the policy "pin everything"; the default policy pins
   nothing, and the first candidate is the userset layer (group / organization membership, TK-326's lower layer).
   Every policy must give the same answers; that is a test (section 7).

**Why not the owner's full-closure framing as the foundation:** it is correct and it is strictly cheaper than the
graph index (rows touched per write fall from `ancestors x descendants` to at most that, usually to
`ancestors + descendants`), but (i) a closure of userset nodes cannot be OR-propagated through `and` / `but not`,
so it drags in the graph index's whole derived-predicate and residue machinery; (ii) it pays its write cost on
every relation whether or not any lookup needs it; and (iii) the set engine's lookup is slow for a reason the
closure does not address and set-at-a-time evaluation does (section 2, fact F4). Full closure stays reachable:
it is the "pin everything" setting of the same engine, so the measurement decides, not this document.

**The claim this design lives or dies on (REASONED, the first thing to measure, section 9):** a subject-bound,
set-at-a-time lookup over L0 costs a few thousand bitmap operations on the Jira and Confluence worlds at 1M issues
/ 600k pages, i.e. tens of milliseconds, where `SetEngine.lookup` measured 317-563 s
(`docs/tk314-scale-results-2026-12-06.md` section 3.2, READ).

---

## 2. Facts the design rests on

**F1 (READ). The set engine is already two adjacency maps plus an evaluator.** `SetEngine._reset_state`:
`node_sets: object id -> NodeSets(entities, usersets)` and `member_of: subject id -> object ids`. `_apply_add`
sets one bit in each; `_apply_remove` clears them. No derived state is stored (the flow graph is admission-only).
Writes measured 2-13 ms p50 and independent of reach (`tk314` section 3.3, READ).

**F2 (READ). The semantics is pointwise in the subject.** In `SetEngine._check_eval` the subject
`(s_type, s_name, s_pred)` is fixed for the whole evaluation; every recursive call `sat(ot, on, rel)` asks about
the same subject on another object key. The four places a leaf consults the subject are: direct match in
`direct_leaf` (concrete id, or the star sentinel of the subject's shape when the restriction is a wildcard);
`member_via_usersets` (a stored userset `u` at the leaf, then `sat(u)` for the same subject; for a wildcard
userset `T:*#p`, any tuple-mentioned instance of `T`); `ttu_leaf` (a stored parent `p`, then `sat(p, target)`;
plus the from-chain identity, plus star parents over tuple-mentioned instances); and the implicit self-relation in
`sat` (a concrete userset subject is a member of its own node).
**Consequence (REASONED): `F[s]`, the map from `(T, r)` to "objects of type T on which s has r", is a function of
the stored tuples and of `s` alone.** No fact about subject `s` depends on a fact about a different subject. This
"per-subject independence" is what makes subject-bound evaluation well defined, makes `but not` trivially correct
(it is a difference of two object sets of the same subject), and bounds what a write can change (section 6.3).
It is the lemma a Lean model would start from (section 7.4).

**F3 (READ). Cycles: the brief's "group-in-group cycles are legal" is wrong at the data level; a narrower thing is
true.** `SetEngine._validate` rejects (`AdmissionRejected`) any tuple whose routed edges would close a loop
(`SetEngine._would_cycle`: bridge-aware reachability over the graph backend's derived edges), and
`tests/test_tk116_oracle_only_setengine.py` documents `test_data_cycle_admission_is_at_parity` ("a `group#member`
data cycle is refused on every backend"). So nested groups are legal, a group inside itself is refused.
**But** data cycles through a *derived* (boolean) recursive relation ARE admitted and answered as a least fixpoint:
`tests/test_tk312_scc_cascade.py::test_data_cycle_world` ("a <-> b parents"), `DeltaProcessor._solve_scc`
(over-delete then re-derive, because "a self-supporting cycle keeps itself alive"), and
`docs/tk228-lookup-measurement-2026-12-09.md` fix round 1 ("a stored TTU parent cycle on a boolean schema is
admitted"; "every ADMITTED cycle is positive", recursion through `but not` being refused at parse). Confluence's
`page.can_view` (`can_view from parent` under an `and`) is that shape. **So the new engine needs (a) the same
admission refusals and (b) least-fixpoint evaluation that is correct on cyclic data, and it needs SCC handling
only for pinned recursive derived relations.**

**F4 (READ + REASONED). Why the set engine's lookup is slow.** `SetEngine._lookup` is a reverse walk that confirms
**every candidate by a full `check`** (`_lookup_check` per dequeued node, and one check per interned object of a
shape under every marker). Measured cost is about 0.2 ms per raw id whatever the scale, and the raw-id count is
what grows: 3.3M raw ids, 563 s for the heavy Jira user at f=1.0; and a Confluence user who sees nothing still
pays 318 s because the walk follows every `user:*`-marked page (`tk314` section 3.2, READ). REASONED: the cost is
"one Python recursive evaluation per candidate object", not anything inherent in the answer. A subject-bound
evaluation handles a `user:*` marker family as ONE bitmap (the objects that carry it) and a TTU hop as a union of
child bitmaps.

**F5 (READ). Why the graph index stops at tenant scale.** One closure row per (subject, reachable object): 3.6-5.7k
`zanzibar_edge` rows per issue with 1,000 users, build wall between 1,000 and 2,000 issues (open) in 900 s, single
writes of 17-58 s, role-member writes past 240 s (`tk314` section 3.4). One direct-edge add materialises
`c_anc * c_desc + c_anc + c_desc` rows (`ReachabilityIndex._add_direct_edge_unsafe_impl`, the `c_fanout`
expression, READ), each a ref-counted row update; the default sync cap is 100,000 rows
(`core.py::DEFAULT_MAX_CLOSURE_FANOUT`, READ), and counts are bounded by `core.py::MAX_PATH_COUNT`.
**Stale note:** `tk314` records Confluence as REFUSED by the graph index; `TK-312` has since landed positive
recursion (the UNREACHABLE entry dated 2026-12-08 in `tests/test_tk116_oracle_only_setengine.py`, READ), so the
graph's Confluence numbers at scale are simply not measured (UNVERIFIED either way).

**F6 (READ). Set-engine ids cannot be persisted.** `Interner.release` returns a freed id to a free list and
`Interner.acquire` reuses it. A persisted bitmap holding a recycled id would silently name a different entity.
The stable identity is the `(type, name, predicate)` key. TK-318 wants a caller-supplied stable id map for the
same reason.

**F7 (READ). `MemberSet` is engine-independent and already property-tested.** `memberset.py` has "NO engine
dependencies"; `pos` / `stars` / `neg` with the renormalisation recipe `pos = E - starpop`, `neg = starpop - E`
is validated under both `SetOps` (`tests/test_memberset.py`, named in the module's N4 comment; test body not
read). The new engine reuses it in BOTH directions (section 5).

**F8 (READ). READ COMMITTED is the only accepted isolation level, and the reason binds this design.**
`store/source.py::assert_read_isolation` refuses anything else because a pinned snapshot can hide a committed
tuple-log row. So a multi-statement read cannot get a consistent view by raising the isolation level
(section 8).

**F9 (REASONED, cause not proven). The 220 s first-write outlier at 1M issues** (`tk314` section 3.3, "cause
unverified") matches the lazy flow-graph build: `SetEngine._reset_state`'s N10 comment (READ) says the
cycle-detection graph is built "LAZILY (`_ensure_flow_graph`) on the first flow-graph touch", and replay skips it.
An on-disk engine must not have an "O(store) on first write" step; see open call 1.

---

## 3. The owner's framing, answered directly

> "we would need to store the entity's id, parents, and materialized ancestors, children, and materialized
> descendants. So any update starts getting pretty insane, but in theory it should be about no worse off than the
> graph engine?"

- **id, parents, children: yes, always.** That is L0. It is exact, count-free and O(1) rows per write.
- **materialized ancestors and descendants: possible, and no worse than the graph index, but not needed
  everywhere and not maintainable by OR alone.** Precisely (REASONED):
  - *No worse:* a change of truth on a region of `A` subjects by `D` objects costs the graph index `A x D` row
    updates. Subject-major bitmaps cost one container rewrite per (subject, 65,536-id block of objects touched):
    at most `A x D` (when every changed object sits in a different block), typically `A x (D / thousands)`, and
    `A` rows for a single-object change. Object-major bitmaps are the mirror. Keeping both orientations costs the
    sum. So the product becomes, in the common case, a sum. The bit work is still `A x D / 64` machine words;
    bitmaps do not repeal the size of the truth, they stop charging a row per bit.
  - *Not by OR alone:* "ancestors of a node = union of the ancestors of its parents" holds only for pure-union
    relations. Under `and` / `but not` a userset node's own row is not what its members get: in `jira.fga`,
    `browse_named` contains `role_developers and browse_to_developers from scheme`, where `browse_to_developers`
    is `[user:*]`. The subject `group:g#member` is not a `user`, so it fails the second arm, while every user in
    `g` passes it. A closure keyed by the userset node therefore under-grants, and with `but not` it over-grants.
    The graph index met exactly this and answers it with edge-free `Residue.upos` records ("a derived EDGE from a
    userset node would leak through the closure to every member, defeating each member's own pointwise exclusion",
    `graphindex/models.py::Residue`, READ). The fix here is F2: evaluate (or pin) per final subject.
  - *Removals:* bitmaps carry no counts, so a pinned cell cannot be decremented. The answer is the one the delta
    processor already uses for derived relations: recompute the affected cells from the base and write the
    difference; stop where nothing changed (section 6.3).
- **"What if we used graph and just materialized bitmaps?"** (DEC-43, second message). Rejected. The graph index's
  correctness argument IS the path counts (ref-counted closure, `MAX_PATH_COUNT`, the Lean algorithm-twins in
  `formal/`); replacing `Edge` rows by count-free bitmaps changes the modelled algorithm of the backend that has
  the proofs (CLAUDE.md "Perf work & the Lean model"), and it keeps the leaf-family / residue design whose
  complexity is the thing to get away from. A third backend should be a third argument, which the owner also
  asked for ("a whole new way to do it is not bad, helps with correctness too").

### Shapes weighed

| shape | verdict | reason |
|---|---|---|
| (a) full closure, both directions, per node | **not the foundation; reachable as "pin everything"** | Correct only per final subject (above), so "per node" must become "per subject x relation" and "per object x relation". Bits stored = the full users x objects truth matrix per relation, twice. Every write pays for every relation. Needs SCC over-delete for recursive derived relations (F3). |
| (b) layered at userset nodes: A = subject to usersets, B = userset to objects per leaf relation, booleans after the union | **adopted in corrected form** | As written, B "per userset to objects" is only well defined for STORED (leaf) relations: through a boolean TTU target the userset's own set is not its members' set. B restricted to leaf relations is exactly L0's subject-to-objects rows. A is "pin the userset-shape relations". What (b) leaves unsaid, how the layers above the leaves are computed, is the subject-bound evaluator. |
| (c) L0 + subject-bound / object-bound set-at-a-time evaluation + per-relation pins | **chosen** | One mechanism covers every schema feature; writes are O(1) rows unless a pin is bought; a pin's correctness is "equals the evaluation", which is also its test; (a) and (b) are two settings of the pin policy. |

Layer A's boundary deserves one warning for arbitrary schemas (REASONED): "usersets a subject belongs to" is small
for `group#member` and `organization#member`, but a schema may admit `[ticket#can_view]` as a subject shape, and
then layer A is as large as the top of the schema. So the pin policy is chosen per relation key from the schema
and from measurement, not assumed small. TK-326's cut condition (a lower layer that references nothing above it)
is the natural default for "pin this".

---

## 4. Storage layout

All tables are named `zanzibar_bm_*`, indexes `ix_zanzibar_bm_*`, no `extend_existing` (the TK122 namespace rule,
CLAUDE.md). The source of truth stays `RelationTuple` + `TupleLog`; everything below is a **view rebuildable from
`RelationTuple`**, as the graph index is. The package would be `src/zanzibar/bitmapengine/`, importing
`zanzibar.schema` and `zanzibar.setengine.memberset` / `setops` only (REASONED design; all of section 4 is
REASONED, none built).

### 4.1 Ids: per-type entity ordinals, never recycled

`zanzibar_bm_entity(store_id, type, name, ord, mentions)`, unique on `(store_id, type, name)` and on
`(store_id, type, ord)`.

- `ord` is a dense uint32 **per type**, allocated on first mention, **never reused** while the view lives (a
  rebuild may compact). This answers F6. A bitmap in this engine is always "a set of entities of ONE type", so a
  userset node `T:o#p` needs no id of its own: it is the pair (shape `(T, p)`, `ord(o)`).
- Per-type ordinals make TK-318 native: if the app supplies the ordinal (its own ticket id, when it fits uint32),
  `F[s][(ticket, can_view)]` IS the bitmap over the app's ids, exclusions included, with no translation. Whether
  ordinals are library-allocated or caller-supplied is open call 3.
- `mentions` is a **count** (the one place counts are needed): how many stored tuples mention the entity, in
  either position. The semantics distinguishes tuple-mentioned names from ghosts (`_instances_of_type`, "strict
  forall-implies-exists", in `SetEngine._check_eval.member_via_usersets`, READ), so the engine must know when an
  entity stops being mentioned. `mentions > 0` defines the population bitmap `POP[T]`.
- The set engine also interns "reverse-dependency candidate" keys at write time (`SetEngine._apply_add`,
  `_object_deps` / `_chain_targets`, READ) and its lookup result form depends on which keys are interned
  (marker exclusions range over `ids_of_shape`). The bitmap engine needs the same notion of "tuple-anchored
  object key of shape `(T, r)`". **UNVERIFIED how much of that is observable through `result_keys` /
  `excluded_keys`**; it is risk R4.

### 4.2 L0: tuple adjacency, both directions

One logical row per (relation key, subject shape, bound entity), holding a roaring bitmap of the entities on the
other side, plus a star flag:

| table | key | value |
|---|---|---|
| `zanzibar_bm_subj` (subject to objects; the set engine's `member_of`) | `(store_id, obj_type, relation, subj_type, subj_pred, subj_ord or STAR, seg)` | bitmap of object ordinals of `obj_type`; `obj_star` flag = the tuple names the object `obj_type:*` |
| `zanzibar_bm_obj` (object to subjects; `node_sets`) | `(store_id, obj_type, relation, obj_ord or STAR, subj_type, subj_pred, seg)` | bitmap of subject ordinals of shape `(subj_type, subj_pred)`; `subj_star` flag = the tuple names the subject `subj_type:*` (`#subj_pred`) |

- `subj_pred` is `'...'` for a bare entity, so the split `NodeSets.entities` / `.usersets` (the set engine's
  "performance invariant", READ) is the key itself.
- Key order puts the relation key first on purpose: "all children of ANY parent under tupleset `(ticket, project)`"
  is one index range, so an image step over many parents is a range scan, not one probe per parent.
- `seg`: a bitmap is stored whole in one row (`seg = -1`) while its serialized form is small (threshold to be
  tuned, about 8 KB), and as one row per roaring container (`seg` = high 16 bits) above that. Reason: a bit flip
  must not rewrite a 100 KB blob (the `user:*` marker families hold 30k-300k objects), and a read of 800 small
  bitmaps must not be 12,800 container probes. REASONED; measured as M3 in section 9.
- Value encoding: the portable roaring serialization, through the `SetOps` seam (a `serialize` / `deserialize`
  pair is a new seam member; `PySets` gets a trivial sorted-array encoding so both `SetOps` still run the whole
  suite). On PostgreSQL the column may be `bytea` or `pg_roaringbitmap`'s type; open call 6.
- Size (REASONED from `tk314` section 1: 3.08M tuples for Jira f=1.0): two rows-or-bits per tuple, so on the
  order of the `RelationTuple` table itself (hundreds of MB), against 4.7 GB resident / 9.6 GB peak for the
  in-memory set engine and a projected 4-5 billion rows for the graph index. UNVERIFIED; M2.

### 4.3 Pins: materialized subject rows

`zanzibar_bm_pin(store_id, obj_type, relation, subj_type, subj_pred, subj_ord or GENERIC, part, seg)` with
`part` in `pos` / `neg` and a `star` flag row, i.e. a persisted **`MemberSet` over objects**: `pos` = objects the
subject has the relation on, `star` = "every object of the type" (from an object wildcard), `neg` = exclusions
under the star. It is the transposed twin of what `SetEngine.expand` returns and of `SetLookupResult.markers` /
`excluded_node_ids`.

- One row set per MENTIONED subject, plus one **GENERIC row per subject shape**: the answer of a subject of that
  shape that appears in no tuple. A ghost subject reads the generic row (plus the self-relation correction, which
  is computed, never stored). This is ghost-safety without enumerating anything.
- An object-major pin table (`M[(T, o, r)]`, the persisted `expand`) is the same idea mirrored, for a deployment
  whose hot surface is `lookup_reverse`. Not in the first build: `lookup_reverse` measured 9-60 ms on the set
  engine with flat groups (`tk314` section 3.2).

### 4.4 Meta

`zanzibar_bm_store(store_id, schema_sha, pin_policy, format_version, watermark, epoch)`: the lock row (section 8),
the applied `TupleLog` id (freshness tokens work as for the graph index), and `epoch`, bumped by every applied
write, which readers use to detect a torn read.

---

## 5. Read surfaces and their costs

All costs below are REASONED from the schemas (READ) and the world sizes in `tk314` section 1 (READ). None is
measured. "Fetch" means one indexed row read; a range scan of n adjacent rows is priced as far cheaper than n
probes, which is itself an assumption to measure (M3).

### 5.1 The subject-bound evaluator (`lookup`)

For subject `s`, compute `F[s][(T, r)]` as a `MemberSet` over objects, for the relation keys the query needs, in
dependency order (strata from the schema; `schema/boolean.py::_stratify` exists, body not read), each recursive
SCC by semi-naive least-fixpoint iteration from empty:

| AST node (`SetEngine._check_eval`, READ) | subject-bound, set-at-a-time form |
|---|---|
| `Direct`, concrete subject match | `L0.subj[(T, r)][shape(s), ord(s)]`: one row |
| `Direct`, wildcard restriction `[S:*]` | `L0.subj[(T, r)][shape(s), STAR]`: one row, shared by every subject of the shape |
| `Direct`, userset restriction `[U#p]` | image: union over `u` in `F[s][(U, p)]` of `L0.subj[(T, r)][(U, p), u]`; one range scan when the set is large |
| `Direct`, wildcard userset `[U:*#p]` | if `F[s][(U, p)]` intersects `POP[U]` (a tuple-mentioned witness): `L0.subj[(T, r)][(U, p), STAR]`. One intersection where the set engine loops over instances |
| `Computed r2` | `F[s][(T, r2)]` |
| `TTU target from ts` | image: union over parents `p` in `F[s][(P, target)]` of `L0.subj[(T, ts)][(P, '...'), p]`, plus the from-chain identity and the star-parent arm (mirrored from `ttu_leaf`) |
| `Union` / `Intersection` / `Exclusion` | `memberset.union` / `intersect` / `subtract` over the object population of `T` |
| implicit self-relation (TK138/TK144) | for a concrete userset subject `T:o#p`: add `o` to `F[s][(T, p)]` outside the rewrite, as `sat` does |
| object wildcard `T:*` as stored object | the row's `obj_star` flag sets `star` on the result; `neg` by the `MemberSet` recipe over the tuple-anchored population |

Expected cost on the measured worlds (REASONED):

- **Jira, `ticket#can_view`, any user, f=1.0:** the lower relations (groups, organization, 25 schemes, 800
  projects, security levels) are tens of rows. The ticket-level leaves are: the user's own reporter / assignee
  rows; the `user:*` marker rows (`has_level`, `archived`); and images over `ticket.project` (at most 800 parents,
  one range scan of about 1M ordinals in total, a few MB) and over `ticket.security_level`. Every TTU on `ticket`
  uses the same two tuplesets, so their child bitmaps are fetched once per lookup and reused by each leaf.
  **Estimate: about 1,000-2,000 rows, a few MB, tens of ms. UNVERIFIED.** The result is one bitmap of up to 945k
  ordinals. Turning that into 945k NAMES is a separate cost (one `zanzibar_bm_entity` range read); that is the
  1,000+ results case DEC-42 leaves to paging, and `lookup_bitmap` (TK-318) skips it entirely.
- **A subject with no permissions:** the same handful of star rows; no walk over marked objects. The 318 s ghost
  lookup (F4) becomes a few fetches. REASONED.
- **Confluence, `page#can_view`, f=1.0: the hard case, and the kill measurement.** `can_view` recurses through
  `can_view from parent` under `and view_ok`. `view_ok` for a user is a few rows (one `view_open` star row of about
  300k pages, plus the user's and their groups' `restricted_*` rows). The fixpoint then descends the page tree:
  each round is the image of the newly visible pages under `page.parent`, intersected with `view_ok`; up to 40
  rounds (spine depth, `tk314` section 1). Total child-row fetches are about the number of visible pages that have
  children: for a typical user (24,033 visible pages) up to about 24k small rows over about 40 range/IN queries;
  for a `super_admin`-like user, all internal pages (order 200k). **Estimate: 0.1-0.6 s for the typical user,
  over the bar for a user who sees most of a 600k-page site. UNVERIFIED, and the widest error bar in this
  document.** If it misses, the remedies in order: (i) one range scan of the whole `(page, parent)` family when the
  frontier is large; (ii) pin `(page, can_view)` (section 6.3 prices the writes); (iii) a tree-shaped auxiliary
  index. (iii) is schema-specific and I would not build it.
- **Nested groups:** `F[s][(group, member)]` is a fixpoint over at most the nesting depth, each round a handful of
  rows. The set engine's 14-69x check penalty and 4 s `lookup_reverse` at depth 6 (`tk314` section 3.1 / 3.2) come
  from per-object recursion, REASONED; here depth costs rounds over tiny sets.

### 5.2 `check`

`check(s, r, o)` is the object's question, answered over the object's **upward cone** (its tupleset parents, the
usersets stored at its leaves, and theirs), with each arm a bitmap test instead of a recursion where possible:

- direct arm: is `ord(s)` in `L0.obj[(T, r, o)][shape(s)]`, or is the star flag set;
- userset arm: does `L0.obj[(T, r, o)][(U, p)]` (the usersets granted here) intersect `F[s][(U, p)]`? With the
  userset layer pinned this is one row fetch and one intersection per shape, the Leopard trick, and group nesting
  depth disappears from `check`. Unpinned, it recurses per stored userset as the set engine does;
- TTU arm: for the stored parents `P` of `o`, recurse on `(p, target)`; or intersect `P` with a pinned
  `F[s][(P, target)]`;
- a relation key that is itself pinned: one container fetch and one bit test, the graph index's O(1) check.

Cost (REASONED): the cone of a Jira ticket is about 5-15 keys, so 10-50 row fetches cold, a few with a pinned
userset layer. The graph index's check measured 2.0 ms p50 on SQLite (one ORM round trip, `tk314` section 3.4);
the in-memory set engine 0.1 ms. **Target: at or under the graph's 2 ms on SQLite with a per-process container
cache keyed by `epoch`. UNVERIFIED (M4).** On PostgreSQL each fetch is a network round trip, so the evaluator
batches one query per cone level; without that, 30 round trips per check is not "fast" (R5).

The first build may answer `check` as "`o` in the subject-bound evaluation" to get into the validation matrix
early; it is correct and slow, and it stays afterwards as a cross-direction invariant (section 7.2).

### 5.3 `expand` and `lookup_reverse`

Object-bound: `M[(T, o, r)]` as a `MemberSet` over subjects, per subject shape, by the same recursion as
`SetEngine.expand` (head READ, body not read) with L0 rows in place of `node_sets`, and `memberset.py` unchanged.
This direction is closest to a port, and it is where the third backend is least independent of the set engine;
the independence comes from the subject-bound direction and from the cross-direction invariant. Cost: the set
engine's measured 9-60 ms with flat groups, plus row fetches (REASONED). With the userset layer pinned
object-major as well, nested groups cost one row per granted group instead of a recursion.

### 5.4 Paging

The lookup result is a bitmap per `(type, relation)`, so a page is "the next k set bits after ordinal x":
`rank` / `select` on the bitmap, then k name reads. First-page cost is the evaluation (or one pin fetch) plus k
rows, independent of the answer size. The paging API itself is an owner question already raised under DEC-42
(not reopened here).

---

## 6. The write path

All REASONED; nothing built. Costs are compared with the graph index's READ numbers in section 6.5.

### 6.1 Admission (before any mutation)

The same three refusals as `SetEngine._validate` (READ): object-wildcard gating, the schema's strict `Filter`s,
and cycle rejection over routed edges, bridge-aware. Accept / reject parity between backends is a tested property
(`tests/test_tk320_acceptance_parity.py`, name READ), so this is not optional. Two ways to get it, open call 1:

- **delegate** to the shared admission code (under a `Store`, `TupleSource` already validates with its
  `SetEngine` before any view is touched, so a view never sees a refused tuple); or
- **own it**: the filters are shared schema-layer code; the cycle question "would this routed edge close a loop"
  becomes (i) a static test on the schema's shape graph (most Jira / Confluence writes cannot close a loop at all:
  only `group#member` in `group#member` and the `parent` tuplesets are recursive shapes), then (ii) for the
  recursive shapes, an upward walk over L0 from the new parent looking for the child, bounded by nesting depth;
  with the userset layer pinned it is one bit test. This avoids F9's O(store) first-write step. Reproducing the
  bridge-aware star cases of `_would_cycle` exactly is the risk (R3).

### 6.2 L0 (every write)

Add `(s, r, o)`: upsert the two entity rows (`mentions + 1`, allocate `ord` if new), set one bit in
`zanzibar_bm_subj` and one in `zanzibar_bm_obj` (or the star flags), bump `epoch` and `watermark`. Remove: clear
the two bits, `mentions - 1`, delete emptied rows. A handful of row writes, independent of reach, the same class
as the set engine's measured 2-13 ms plus disk. No counts are involved because `RelationTuple` is a set (its
unique constraint, `setengine/models.py`, READ). **With no pins this is the whole write path**, including under
cycles, `but not` and every wildcard form: those are read-time matters.

### 6.3 Pins (only for pinned relation keys)

A pinned cell is `F[s][R]` for one mentioned subject `s` (or a GENERIC shape row) and one pinned relation key `R`.
**Rule: after a write, every pinned cell that could have changed is re-evaluated from L0 and from pinned cells of
strictly lower strata, compared with what is stored, and rewritten only where different.** A pin is never updated
from its own previous value. That one rule is what makes removals, `but not`, wildcards and cycles the same case
as an add.

**Which cells can change (the affected set).** By F2, a write of `(s0, r0, o0)` can change `F[s]` only for a
subject `s` whose evaluation consults that tuple:

| the written tuple | affected subjects `S_aff` |
|---|---|
| `s0` a concrete entity on a leaf that is not a tupleset | `s0` |
| `s0` a star sentinel `S:*` (or `S:*#p`) | every mentioned subject of that shape, and the shape's GENERIC row |
| `s0` a userset `U:u#p` (or wildcard userset) | the members of `(U, u, p)`: one object-bound `expand`, taken in the state before AND after the write; if it contains a star shape, every mentioned subject of that shape and its GENERIC row |
| the tuple is a tupleset edge (`o0`'s parent is `s0`) feeding `X: target from r0` | the members of `(s0, target)` for each such `target`, as above; plus the from-chain userset subject `s0#target` |
| `s0` or `o0` gains or loses its last mention | additionally, subjects whose wildcard-userset or star-parent witness it was (the `POP` arm) |

and only for pinned relation keys downstream of `(type(o0), r0)` in the schema's dependency graph, and only on
objects downstream of `o0`. Over-approximating `S_aff` is always sound (a recomputed cell that did not change is
written nowhere), so the first build takes the union of "before" and "after" members and does not try to be tight.
**The proof obligation is the converse: no cell outside the set changes.** That is the lemma a sabotage must hit
(section 7.3) and the one that needs the per-subject independence of F2.

**Which side computes the new truth.** The changed region is `S_aff x O_aff`. A membership write (user into
group) has one subject and many objects: evaluate subject-bound, once. A structural write (new ticket under a
project) has one object and many subjects: evaluate object-bound (`expand` of the new ticket's pinned relations,
one `MemberSet` over subjects), then set the ticket's bit in each member's row. A region large on both sides
(restrict the root of a 32k-page subtree; grant a 1,000-member group a role on a 100k-ticket project) is computed
object-bound top-down over the region and applied per subject. The engine picks by region shape; both must agree,
which is the cross-direction invariant again.

**Change-stop ("recompute from the parents downwards").** For a pinned relation in a NON-recursive position (the
userset layer over a DAG of groups; cycles there are refused at admission, F3), the owner's recipe is exactly
right and is the cheap form: recompute the changed node from its direct parents (`new = union over direct parents
p of ({p} + pin[p])`), compare, and descend to the node's members only if it changed. On a DAG the worklist
converges because a node is recomputed again whenever one of its parents changes. This is an optimisation over
"re-evaluate each affected subject from L0" and comes after it, guarded by the from-scratch invariant.

**Cycles.** For a pinned relation inside a recursive derived SCC, where cyclic data is admitted (F3), recompute
from the parents is unsound: a stale cell supports itself around the cycle. Steal `DeltaProcessor._solve_scc`
(READ): take the region (the affected keys closed under same-SCC dependents), **over-delete** it, and re-derive
by least-fixpoint iteration from empty with everything outside the region held fixed. In this engine "re-evaluate
from L0" already starts from empty, so the first build is correct on cycles without a special case; the SCC
routine is needed only once change-stop is added for such relations.

**`but not` and `and`.** Nothing special at write time: the re-evaluation applies them. Stratum order matters
only between pins: a pinned relation is re-evaluated after the pinned relations it reads (the processor's
per-stratum rounds, `DeltaProcessor._run_cascade`, READ). Negation through recursion is refused at parse, so
every recursive SCC is monotone (F3).

**Wildcards.** A `user:*` grant written to one object changes the truth for every user. With one pin row per
subject that is one container rewrite per mentioned user (1,000 in the measured worlds). The cheaper encoding is
the graph index's residue idea transposed: store each subject's row as a difference against its shape's GENERIC
row, so a star write touches the generic row and only the subjects that deviate at that object. That is the
`MemberSet` normal form once more (`stars` = the generic row, `neg` = deviations). I would build the plain form
first and add the differential form only if M5 shows star writes dominate.

**Bounds.** No path counts exist, so `PathCountExceeded` has no analogue. The sync-admission blast-radius bound
does: a pinned write is refused when `|S_aff| x (containers of O_aff)` exceeds a cap, atomically across log, L0
and pins, as `ClosureFanoutExceeded` is today; removals are never capped (CLAUDE.md, operational knobs).

### 6.4 Bulk build

`rebuild()` writes L0 by one pass over `RelationTuple` grouped by key (bitmaps built in memory per key, written
once), then fills pins by evaluating each mentioned subject once. No per-tuple cascade. REASONED cost for Jira
f=1.0 with every ticket relation pinned: 1,000 subjects x one lookup evaluation each; minutes, not the graph
index's "does not build past 2,000 issues".

### 6.5 Worst-case write cost against the graph index

| write (worlds of `tk314`) | graph index (READ, `tk314` 3.3 / 3.4) | set engine (READ) | bitmap engine, no pins (REASONED) | bitmap engine, that relation pinned (REASONED) |
|---|---|---|---|---|
| any single tuple, general law | `anc x desc + anc + desc` closure-row updates (`c_fanout`), plus a reconcile per affected derived key; refused past 100,000 rows in sync mode | 2 bit flips in memory | about 5 row writes, independent of reach | `S_aff x containers(O_aff)` container rewrites, at most `S_aff x O_aff`, plus one re-evaluation of the region |
| add an issue (3 tuples) | 17-58 s at 50-2,000 issues; cannot build 1M | 2-9 ms | about 15 row writes | one object, about 1,000 subjects: about 1,000 container rewrites per pinned ticket relation |
| add a user to a project role | 8-89 s, then past the 240 s wall | 4-9 ms | about 5 row writes | one subject: the containers spanned by the project's tickets (1 to 16) |
| grant a 1,000-member group a role on a 100k-ticket project | 10^8 closure rows: refused by the cap | ms | about 5 row writes | up to 1,000 x 16 container rewrites (about 100 MB written): seconds |
| restrict the root of a 31,997-page subtree | not measured (was refused); 32M cells if every user is affected | 13 ms | 4 tuples: about 20 row writes | 1,000 subjects x the subtree's containers, plus a top-down pass over 32k pages: seconds |
| remove any of the above | symmetric with the add (count decrements) | same as add | same as add | same as add (re-evaluation, no counts) |

Summary (REASONED): **unpinned, the bitmap engine's worst-case write is the set engine's; pinned, it is never more
row writes than the graph index's closure rows for the same relation and typically 100-10,000 times fewer, but
each row is a blob of up to 8 KB rather than two integers.** The owner's "no worse off than the graph engine" is
right, with room to spare; "sane" is true unpinned and is a per-relation purchase pinned.

---

## 7. How equivalence is assured

The goal is EQUIVALENCE first (CLAUDE.md "Who decides"). All of this is plan (REASONED); the harness shapes named
were read as outlines only.

### 7.1 Into the existing nets, as a third engine

- **`tests/test_matrix.py`**: a `BitmapBackend` beside `GraphBackend` / `SetBackend` / `OracleBackend`, in the
  union-wildcard, boolean and crossable-star-TTU matrices, under both `SetOps`, and under each pin policy
  (`none`, `default`, `all`).
- **`tests/parity.py::ParityEngine`**: a `_BitmapSide` with the same `apply` / `check` / `snapshot` / `post_op`
  shape as `_SetSide`. Unanimity on accept / refuse, full-grid oracle parity and the lookup surfaces then cover it
  in every integration-style test and in the hypothesis stateful machine for free. `post_op` runs the invariants
  of 7.2 (its paranoia mode).
- **`tests/test_lookup_oracle.py`**: the brute-force reference lookups pin `lookup` / `lookup_reverse` / `expand`
  on the third backend. A divergence gets a positive pin, never an xfail.
- **`tests/test_tk320_acceptance_parity.py`** and **`tests/test_p23_parser_refusal_parity.py`**: the third backend
  accepts and refuses the same schemas and the same tuples.
- **Hypothesis** (`tests/test_hypothesis.py`): the existing properties, plus the two that are specific to bitmaps:
  multiset restoration at the BYTE level (add then remove returns a store whose rows equal a fresh rebuild's,
  given a canonical serialization), and permutation invariance of the stored bytes modulo ordinal allocation.
- **PostgreSQL leg**: the HA / concurrency modules, since this engine adds multi-statement reads (section 8).

### 7.2 Invariants (run in paranoia mode, and as a whole-store audit)

| id | statement | what it catches |
|---|---|---|
| BI1 | L0 equals a rebuild from `RelationTuple`; the two L0 tables are exact transposes of each other | a missed or half-applied bit flip |
| BI2 | every pinned cell equals the unpinned evaluation of the same subject and relation (**recompute from scratch**) | every pin-maintenance bug, including a too-small `S_aff` |
| BI3 | cross-direction: for a sampled grid, `o` in subject-bound `F[s][R]` iff `s` in object-bound `expand(o, R)` iff `check(s, R, o)` | an error in one evaluator; two directions written differently must agree |
| BI4 | `mentions` equals a recount; `POP` equals `mentions > 0`; no bitmap holds an ordinal with no entity row | ghost / witness errors, dangling ordinals |
| BI5 | pin-policy invariance: `none`, `default` and `all` return identical answers on the same op sequence | a pin that changes semantics |
| BI6 | the stored `epoch` / `watermark` advance exactly once per applied log row | torn or replayed applies |

BI2 is the instrument most at risk of being a mirror (`docs/sabotage-procedure.md`): if the pin maintainer and the
checker call the same evaluator, an evaluator bug moves both. So BI2 is not the equivalence argument; the oracle
is. BI2 only says pins equal evaluation, and BI3 plus the oracle say evaluation is right.

### 7.3 Sabotage (each seen red before the check is believed; literal output into the test docstring)

1. Apply `but not` per userset instead of after the union (the TK-332 trap): oracle parity must go red on a
   schema like `ok: member but not blocked` with a group grant.
2. Drop the star row from the direct leaf; drop the `POP` intersection from the wildcard-userset arm (a ghost
   becomes its own witness).
3. Shrink `S_aff`: leave out the "before" members on a removal; leave out the tupleset-edge row. BI2 must go red.
4. Skip the `zanzibar_bm_obj` half of a remove. BI1 must go red.
5. Re-evaluate an upper pinned stratum before the lower one it reads. BI2 red.
6. Add change-stop to a recursive derived pin WITHOUT over-delete, on `test_data_cycle_world`'s shape: the
   revoked cycle must be seen to keep itself alive, then the SCC routine makes it pass.
7. An off-by-one in the container split (`seg`): the byte-level restoration property must go red.
8. Instrument control: a `BitmapBackend` wired to return the set engine's answers must be caught as not
   independent by a test that corrupts L0 directly and expects a wrong answer.

### 7.4 What a Lean model would need

Not proposed for now (DEC-22 / DEC-24: tests and benchmarks that say what they cover, before a wider proof).
If wanted, in increasing cost (REASONED; I did not read `formal/`):

1. **Transposition** (the unpinned engine): over the existing semantics, `o` in `EvalSubj(s)(R)` iff the
   pointwise `sat(s, R, o)`. Bitmaps abstract to finite sets; image steps to set comprehensions; a recursive SCC
   to a Kleene iteration of a monotone operator; strata by induction. No counts, no deltas, no order of updates:
   far smaller than the closure proofs, and it would cover every read of the unpinned engine.
2. **Per-subject independence** (F2) and from it the **affected-set lemma**: a write changes `F[s]` only for `s`
   in `S_aff`. This is the whole correctness of pins, because "re-evaluate" is correct by (1).
3. The DAG change-stop and the SCC over-delete, only if those optimisations are built.

TK-326's stacking lemma is (1) restricted to a cut, so a proof of (1) would subsume it.

---

## 8. Locking, PostgreSQL, multiple instances

REASONED throughout; the constraints are READ (F8, CLAUDE.md "Concurrency" and "Supported backends").

- **Writers:** one writer per store. The bitmap view takes its own row lock on `zanzibar_bm_store` through
  `graphindex/core.py::take_row_write_lock` (name READ; the only dialect seam allowed), AFTER the source lock,
  the same ordering as today (source before view). Read-modify-write of a bitmap row is safe only under that
  lock; nothing else may write these tables.
- **Readers under READ COMMITTED: the new problem.** A graph-index check is one probe. A bitmap evaluation is
  many statements, and under READ COMMITTED each sees the latest commit, so one evaluation could mix two store
  states and return an answer that was never true. Raising the isolation level is refused by design (F8).
  Chosen: **optimistic epoch validation.** Read `epoch`, evaluate, read `epoch` again; if it moved, retry; after a
  small number of retries take the store row `FOR SHARE` for one evaluation (it blocks writers for at most the
  lookup time). On SQLite a read transaction already sees one snapshot. Alternatives and their costs are open
  call 2. This also defines the freshness token: an answer is "as of `watermark` w", read in the same validation.
- **Pinned rows make reads short** (one or two statements), which is a second reason to pin the userset layer on
  PostgreSQL: fewer statements, a smaller torn-read window, fewer round trips.
- **Per-process cache:** deserialized containers keyed by `(row key, epoch at read)`, valid while the store's
  `epoch` is unchanged (one cheap probe per evaluation). Replicas need no in-memory replay and no `catch_up` of
  their own state: the view is in the database. That removes the set engine's 120-140 s cold open and 4-10 GB
  per process (`tk314` section 3.1) for any process that only reads through this engine.
- **Async apply and stalls:** applied from `TupleLog` by the same kind of step as `store/apply.py::advance_index`
  (name READ), in log-id order. With no pins the apply cannot fail on size, so the "stalled index is not served"
  machinery has nothing to do; with pins, a capped region stalls the pins exactly as `PathCountExceeded` stalls
  the graph index, and reads fall back to unpinned evaluation, which is still this engine: an availability
  degradation to slower lookups, not to refusal.
- **Row size on PostgreSQL:** a container row is at most about 8 KB, around the TOAST threshold; segments keep a
  bit flip from rewriting a large TOASTed value. Write amplification per bit flip is the number to watch (M5).
- **SQLite:** single writer already; `SQLITE_BUSY` retry as today.

---

## 9. Measure before building: the numbers, and the one that kills the design

Step 2 of TK-332. **One throwaway probe, benchmark-only, no `src/` change:** a script under `benchmarks/` that
opens the existing `SetEngine` on a `benchmarks/atlassian_scale_gen.py` world, builds L0-shaped bitmaps from
`node_sets` / `member_of` in memory, and runs the subject-bound evaluator for the relations of `jira.fga` and
`confluence.fga`. It needs only `Direct` (with subject stars and usersets), `Computed`, `TTU`, the three boolean
operators and the recursive fixpoint; no object wildcards. Size S-M. Its results go in a dated tracked doc the
same hour (CLAUDE.md, scouting).

**Instrument controls first:** (c1) answer equality: the probe's bitmap equals
`filter_result(SetEngine.lookup(...))` for all 31 lookup subjects at f=0.001 and f=0.01, and equals the oracle
on a 400-query sample; (c2) a deliberately broken probe (drop the `view_ok` intersection) is seen to differ;
(c3) the timer control from `tk314` section 2.

| id | measurement | worlds | reads as |
|---|---|---|---|
| M1 | wall time of one subject-bound lookup, in memory, per subject class (ghost, groupless, typical, nested, heavy); the top relation as a bitmap, names not resolved | Jira open and scoped, Confluence; f = 0.1 and 1.0; flat and nested d=6 | the evaluator's own cost, before any I/O |
| M2 | serialized bytes and row count of L0, both tables, whole vs segmented | same, f = 1.0 | disk size; the segment threshold |
| M3 | rows and bytes one lookup would fetch (distinct L0 keys touched, counted by the probe), times a measured per-row and per-range-scan cost on SQLite and on PostgreSQL (`scripts/pg_local.sh`) | same | the on-disk lookup time, predicted |
| M4 | keys touched by one `check` (cone size), flat and nested | same | on-disk check time, predicted, against the graph's 2.0 ms |
| M5 | for each write in `tk314` table 3.3, with the top relation pinned: `S_aff`, containers rewritten, bytes written | same | the price of a pin |
| M6 | total bytes of the pin for the top relation over all 1,000 subjects, run-optimized | same | the size of "a bitmap per user" |

**Decision rules (set before measuring):**

- **Unpinned is enough for a world** if M1 + M3 is under 0.25 s for the typical and heavy subjects at f=1.0 (half
  the DEC-42 bar kept for name resolution and the first page). Then no pin is built for that world's top relation.
- **A pin is affordable** if, with it, every routine write in table 3.3 rewrites under about 20,000 containers
  (a few seconds) and M6 is under about 4 GB at f=1.0.
- **THE KILL NUMBER: Confluence f=1.0, typical user (about 24k visible pages), `page#can_view`, M1 + M3.** It is
  the case where set-at-a-time evaluation is weakest (recursion of depth up to 40 whose work follows the answer).
  **If that exceeds 0.5 s AND pinning `(page, can_view)` fails the affordability rule on "restrict the root of the
  largest unrestricted subtree" (31,997 pages), no setting of this design meets DEC-42 on Confluence with sane
  writes, and TK-332 stops at the measurement doc.** The fallbacks are then the owner's paging decision and
  TK-326, not more engineering here.
- A softer kill for the Jira side: M1 for the heavy user at f=1.0 above 0.5 s in memory. I expect tens of ms; if
  it is not, F4's reasoning is wrong and the design's central claim with it.
- M4 above 2 ms on SQLite with a warm cache means `check` needs the userset layer pinned by default (a design
  adjustment, not a kill).

---

## 10. Staged build plan

Sizes use the board's S / M / L. Each stage ends green in the nets named, with its sabotage seen red, and is
fast-checked and committed on its own (DEC-33 / DEC-34). Stages 5-7 are bought only if stage 0 says so.

| stage | what | size | done when |
|---|---|---|---|
| 0 | The measurement probe and its results doc (section 9) | S-M | controls pass; decision rules applied; go / no-go recorded on TK-332 |
| 1 | `bitmapengine` storage: entity ordinals with mention counts, the two L0 tables, apply add / remove from raw tuples, `rebuild()`, BI1 and BI4, `SetOps` serialization seam; SQLite and PostgreSQL | M | byte-level restoration property green under both `SetOps`; sabotage 4 and 7 red |
| 2 | Subject-bound evaluator for the full feature list (direct, stars, usersets, wildcard usersets, computed, TTU with from-chain and star parents, booleans with strata, recursive fixpoint, self-relation, object wildcards), `lookup` in the existing result form; `check` as "`o` in the evaluation"; `BitmapBackend` in the matrix and a `_BitmapSide` in `ParityEngine`; admission delegated | L | 4-way becomes 5-way green incl. boolean and crossable-star matrices, lookup oracle green; sabotage 1, 2, 8 red |
| 3 | Object-bound evaluator: `expand`, `lookup_reverse`, and the demand-driven `check`; BI3 | M-L | lookup-oracle reverse surfaces green; BI3 in paranoia |
| 4 | Under `Store`: apply step from `TupleLog`, watermark and freshness tokens, epoch-validated reads, per-process cache; PostgreSQL HA leg; admission per open call 1 | M-L | `ZANZIBAR_PG_REQUIRED=1` leg green; acceptance-parity tests green |
| 5 | Pins: policy, GENERIC rows, affected set, re-evaluation in stratum order, region cap; BI2 and BI5; default policy = the userset layer | L | policy `none` / `default` / `all` all green in the matrix and hypothesis; sabotage 3 and 5 red |
| 6 | Pin optimisations, each only on a measured need: DAG change-stop, SCC over-delete for recursive derived pins, differential rows against GENERIC | M each | sabotage 6 red then green; BI2 still green |
| 7 | Scale re-measurement on the `tk314` ladder against DEC-42; `lookup_bitmap` and paging (with TK-318); decide which pins ship as defaults | M | a results doc; the decision recorded |
| 8 | Optional: the transposition lemma in Lean (7.4) | L | recorded either way |

A fuzz sweep and the full gate are owed at stages 2, 3 and 5 (algorithm changes), and the PostgreSQL leg at 1, 4
and 5 (locking and multi-statement reads).

---

## 11. Open risks

- **R1. The Confluence recursion.** The kill number. Evaluation work follows the size of the answer's internal
  frontier; an estimate with a 5x error bar either way (section 5.1).
- **R2. Per-row cost dominates.** The design counts rows fetched; if a blob read costs 100 us instead of 20 us on
  SQLite, or a round trip each on PostgreSQL without batching, "tens of ms" becomes hundreds. M3 exists for this.
- **R3. Admission parity on wildcard cycles.** `_would_cycle`'s bridge-aware star cases are subtle (two PARITY
  PARTNER notes in the code, READ). An own implementation can diverge on accept / reject; delegation costs the
  in-memory set engine's footprint.
- **R4. The lookup result's canonical form.** Which object keys are listed, which are covered by a marker, which
  appear as exclusions or as implicit keys (`SetLookupResult`, TK116 / TK144 comments in `SetEngine._lookup`,
  READ) depends on the set engine's write-time interning. Matching it exactly is fiddly; the tests compare
  through `result_keys` / `excluded_keys` (UNVERIFIED how strictly).
- **R5. Torn reads and retry storms** under a write-heavy tenant on PostgreSQL (section 8); the `FOR SHARE`
  fallback trades this for brief writer blocking.
- **R6. Independence erosion.** The object-bound side and the `MemberSet` algebra are shared with the set engine
  in spirit or in code; a shared misreading of the semantics passes both. The oracle (which shares nothing) and
  BI3 are the answer; sabotage 8 guards the instrument.
- **R7. The wildcard extensions** (`[T:*#p]`, star tuplesets, object wildcards) are outside the proven fragment
  and are where the set engine's leaf rules are most intricate (strict forall-implies-exists, from-chain star
  identity). They are in stage 2's scope on purpose: a third reading of them is worth having, and it is where a
  new engine is most likely to disagree. A disagreement is a finding, default "the Python is wrong", possibly in
  either existing backend.
- **R8. Ordinals never recycled** grow with lifetime churn, not live size (the trade the set engine's `Interner`
  made the other way). A rebuild compacts; whether that is acceptable belongs with open call 3.
- **R9. Pins cost more than estimated** when object ordinals of one project or subtree are scattered across the
  id space (every changed object in a different container). Ordinal locality is not in the engine's control
  unless ordinals are allocated with a locality hint or supplied by the app.
- **R10. Scope creep toward the graph index.** Each pin optimisation (change-stop, SCC, differential rows) is a
  piece of the delta processor rebuilt. Stage 6 is gated on measurement for that reason.

---

## Open calls

Design calls I could not settle. Each needs either the stage-0 numbers or a decision above my brief; the lead
takes them further.

1. **Admission: delegate or own?**
   - *Delegate* to the set engine's admission (as `TupleSource` does today). Cost: the bitmap engine's accept /
     reject is not independent, and any process that writes still holds the in-memory set engine (4.7 GB resident
     at 1M issues, the lazy flow-graph build of F9). Cheap to build; fine for stages 2-3.
   - *Own* an on-disk admission (schema-shape prefilter, upward walk over L0). Cost: size M, and R3. Gain: a
     writer with no in-memory replay, and a genuinely third accept / reject implementation.
   - My lean: delegate through stage 3, decide at stage 4 with the memory numbers in hand.

2. **Read consistency under READ COMMITTED.**
   - *Epoch validation with retry, `FOR SHARE` fallback* (chosen provisionally). Cost: retries under write load;
     brief writer blocking in the fallback.
   - *Versioned rows* (each row carries the epoch it was written at; readers pin an epoch; old versions
     collected later). Cost: every table doubles in complexity, a GC to get wrong. Gain: readers never retry or
     block.
   - *A separate REPEATABLE READ read-only session.* Cost: contradicts the one-isolation-level rule
     (`assert_read_isolation`) and needs a second connection. Probably refused on principle.

3. **Ordinals: library-allocated or caller-supplied (TK-318), and never-reuse or vacuum?**
   - *Library-allocated, never reused*: simplest; needs a translation for `lookup_bitmap`; R8.
   - *Caller-supplied per type*: `lookup_bitmap` is free and locality is the app's (R9 goes away); cost: the app
     must supply a stable uint32 for every entity of every type it writes, and a wrong map is silent corruption.
   - *Hybrid*: caller-supplied for the types the app lists, allocated for the rest. Cost: two code paths.
   This touches the owner's product surface, so it is partly a goal question.

4. **Where the bitmap engine sits in `Store`.** A view beside the graph index (three backends in tests, one
   chosen per store), or the replacement for the in-memory set engine as the `Store`'s evaluator as well (which
   is what removes the cold open and the memory at tenant scale)? The second is the larger prize and the larger
   change to `store/`; it depends on open call 1.

5. **Is "a roaring bitmap per user in constant time" a requirement or a means?** (DEC-42 amendment, the owner's
   question.) If stage 0 shows unpinned lookups under the bar, stages 5-6 buy nothing the bar asks for and cost
   the write path. I would then stop after stage 4 plus stage 7, and keep pins as a documented option. If the
   owner wants the constant-time property for its own sake, stages 5-6 are owed regardless. This is a goal
   question for the owner; everything else in the design is the same either way.

6. **Blob column type on PostgreSQL:** `bytea` with the portable roaring format (no extension to install; all
   algebra in Python) or `pg_roaringbitmap` (server-side unions and intersections, so an image step can be one
   SQL aggregate; cost: an extension dependency on the only supported server, and two code paths). TK-318 already
   plans a round-trip test; decide after M3 shows whether client-side fetch is the bottleneck.

7. **Row segmentation rule:** whole-bitmap rows up to a size threshold and per-container rows above it (proposed),
   or always per-container, or range-split segments. Costs are write amplification against fetch count; M2 / M3 /
   M5 settle it.

8. **Lean:** whether the transposition lemma (7.4, item 1) is worth its L once the engine is in the matrix. Under
   DEC-22 the default is no; recorded here so the decision is made, not drifted into.
