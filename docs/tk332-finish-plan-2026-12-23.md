# TK-332: what is left to finish the roaring engine (plan, 2026-12-23)

> **ACTIVE-PLAN, opened 2026-12-23 for `TK-332`.** Live state is the task row. Corrections are appended dated at the
> top, never edited into the body. Freeze when `TK-332` closes. Base read: branch `wt/roaring` at `cc8bfd0`.
> Owner words: `docs/decisions/DEC-43-*` (a roaring bitmap per subject is a REQUIRED output) and `DEC-42-*` (a lookup
> under 0.5 s). Design it finishes: `docs/tk332-bitmap-engine-design-2026-12-12.md` ("the design" below).

Labels: **READ** (first-hand in the tree), **RUN** (executed for this plan, section 1), **REASONED** (not run).
Nothing here is built, and no time was measured. All decisions are the agent's, PROVISIONAL.
**Reviewed 2026-12-23** (before the first commit, so the body was corrected in place): an attack round found 10 problems, all
real; section 10 says what changed for each. Order of work and file ownership: `docs/roaring-build-plan-2026-12-23.md`.

**The result in one paragraph.** The engine becomes a view that only a tuple log feeds, behind its own front door,
`zanzibar.store.bitmap.BitmapStore`. It decides admission from its own tables, so no process holds the set engine in
memory, and opening reads two rows. Every read runs inside one database snapshot, so it cannot mix two states, and starts
with one header row: the log position, which catches a view that is behind, and a random **stamp** replaced by every write,
which keys the answer cache. Missing surfaces: the object-bound side, the bitmap output with SQL forms, paging,
and a rebuild that regroups ids. Pins are not built unless a named number asks for them.

## 1. What the probes showed (RUN, 2026-12-23, SQLite, no timings)

Scripts: `objbound.py`, `cycle.py`, `small.py`, `attack-engine/{a,pg}.py`, `reconcile/snap.py` in the session scratchpad
`roar/` (not tracked: build step 1 copies them to `docs/evidence/tk332-finish-probes-2026-12-23/`, or they are lost). They import the prototype unchanged.

| # | question | result |
|---|---|---|
| P1 | Can `expand` / `lookup_reverse` / `check` be answered object-bound from `BmObj` alone, with one query per relation and level? | Yes. Three clean runs, the largest 137 generated worlds, 294,836 (subject, relation, object) facts, 17,016 true, 0 wrong against `tests/oracle.py::Oracle.check`; the last, 148,558 facts, includes object wildcards and stored cycles. At most 20 queries per object. |
| P2 | Does P1 notice mistakes? | Self-relation dropped: wrong. Ghost object left out of the universe: wrong. `T:*` object row ignored: wrong, but only once the crossable star pools were added. One fixpoint round instead of all: wrong, but only on a schema with TWO recursive arms under `and`; one-arm cycles stayed green over 124,174 facts. |
| P3 | Can the cycle refusal be answered from stored rows and the schema, without the in-memory flow graph? | Yes: 2,016 writes asked, 164 cycle refusals, 0 disagreements with `SetEngine.add_tuple`. In 2,415 (edge, write) questions the schema alone said "no path" and nothing was read; 256 writes needed a walk. |
| P4 | Does P3 notice mistakes? | In-bridge dropped: wrong on `group:*#member member team:t1`. Crossing hop dropped: wrong on the TK69 write C (`tests/test_reg_tk69_entity_crossing.py`). Both stayed green until those two schemas were put in. |
| P5 | Is `BmStore.epoch` safe as a change detector? | **No.** Add d1, roll back, add d2: both states read epoch 2, generation 1, ordinal {0}, which names d2. |
| P6 | Is `BmStore.fingerprint` safe as one? | **No**, for anything that holds ordinals: the same tuple set by two routes has equal fingerprint and generation, but `doc:d1` is ordinal 0 in one and 1 in the other. |
| P7 | Is a many-statement read safe on SQLite? | **No.** WAL file, two sessions: the writer takes u out of g and commits, then grants g on d and commits; `check(u, viewer, d)` answers **True**, true in neither state. So the design's section 8 sentence "On SQLite a read transaction already sees one snapshot" is wrong for the default driver mode (READ: `graphindex/core.py::take_row_write_lock`, "runs SELECTs in autocommit"). The same schedule at READ COMMITTED on PostgreSQL 16 is also True. |
| P7b | Does one snapshot per read fix P7? | **Yes** (`snap.py`). SQLite in WAL mode with an explicit `BEGIN`: False. PostgreSQL with a `REPEATABLE READ READ ONLY` transaction: False, and the pooled connection is back at READ COMMITTED afterwards. SQLite without WAL: the writer waits for the reader. |
| P8 | Do ordinals fit on PostgreSQL? | **No.** `ordinal`, `subj_ord`, `obj_ord` compile to `INTEGER` (signed, max 2,147,483,647) while `storage.py::MAX_ORDINAL` is 4,294,967,294. |

Lesson for every sabotage below (P2, P4): name the schema that makes it red; a generic sweep passed two of the breaks.

## 2. Decisions

### D1. Only a tuple log feeds the view; the stand-alone writer goes

**Choice.** `BitmapEngine` stops owning a `SetEngine` and stops accepting writes of its own. Writes go through
`BitmapStore`, which appends to `TupleLog`. The store id must have a `SchemaRecord`.
**Why.** This closes the declared stale-ALLOW limit with code that exists: once the id has a `SchemaRecord`,
`SetEngine.add_tuple` / `remove_tuple` refuse (`setengine/engine.py::SetEngine._probe_log_governance`,
`UnloggedWriteRefused`, READ). A write that is allowed therefore always leaves a log row, and "is the view behind" is
`watermark < max(log id)`: one indexed probe (`ix_zanzibar_tuple_log_store_id_id`, READ). **The log head IS the
per-store version the prototype lacked.**
**Runner-up.** A version row bumped by `SetEngine` on every write. It costs every set-engine user a table and one more
update per write, puts a hot row in front of concurrent PostgreSQL writers, and changes code the proofs describe.
**What it leaves (READ, the same as for the graph index today).** A plain `SetEngine` that asked about ownership
earlier in the same transaction can still write once. SQL typed by hand is not seen. `verify()` (D7) finds both.

### D2. Its own front door, not a flag on `Store`

**Choice.** A new class `zanzibar.store.bitmap.BitmapStore`: `add_tuple`, `remove_tuple`, `check`, `check_many`,
`lookup`, `lookup_reverse`, `expand`, `result_keys`, `excluded_keys`, `watermark`, `lag`, `catch_up`, `refresh`, with
`Store`'s call forms, tokens and refusals, plus section 3's surfaces. The storage class of the same name is renamed
`BitmapView`. The module is not imported by `zanzibar/store/__init__.py`, so a `Store` user still gets ten tables.
**Runner-up.** `Store(index='bitmap')`. One class for the user, but `Store._write`, `_catch_up`, `check` and
`_require_index_freshness` assume `self.widx`, `self.proc` and an in-memory set engine (READ), and `Store.catch_up`
and `advance_index` are anchors in `formal/CORRESPONDENCE.md` (READ). A thin selector can be added later.

### D3. The write applies the view in the same transaction, always; there is no `sync=False`

**Choice.** `BitmapStore` has no `sync` argument. **Why (REASONED).** Admission reads the view (D4), so the view must be
at the log head before a write is admitted, and applying one tuple is a handful of row writes whatever its reach.
Deferring it saves nothing and opens a window. **Runner-up.** Copy `Store`'s two schedules.

**One writer door per id, checked on every write.** A `BitmapStore` write does not advance a graph index on the same id, and a
sync `Store` serves untokened reads without looking at its lag (READ: `_store.py::Store._fresh_enough`), so a revoke made
here would stay ALLOW there with no bound (RUN: check True at lag 1, in a freshly opened `Store` too). So: under the source
lock, a `BitmapStore` write looks for an `IndexCursor` whose `source_store_id`
is this id and raises `GraphIndexOwnsWrites` if there is one. One indexed probe per write, because a graph `Store` can be opened
at any time. Reads and `catch_up` stay allowed: **with both on one id, the graph `Store` writes and this view follows.**
Runners-up. Judge lag inside `Store` on untokened reads: changes a documented contract for every async user. Advance the graph
index from here: 17 to 58 s per new issue (`tk314`).

The view can still be behind when another front door (a graph `Store` on the same id) wrote. Then:

- `catch_up(batch=None)` applies log rows past `BmStore.watermark`, one transaction per batch, watermark and rows
  together, with `store/source.py::log_rows` and `::log_gap` (`WatermarkGap`), as `advance_index` does.
- An **untokened read** that sees a lag catches up first (on D5's own session, never the caller's), then answers. If it cannot (read-only server, a recorded
  stall) it raises `LookupNotFresh` / `IndexStalled`. It never answers silently from a view it knows is behind.
- A read with `at_least=token` is served when `watermark >= token`: this is how a caller accepts a known lag.
- A failed `catch_up` records the stall on the `BmStore` row (`stalled_after`, `stall_error`, same rule as
  `store/models.py::IndexCursor`). There is no set engine to fall back to, so `check` refuses too.

### D4. Admission from the engine's own tables

**Choice.** New `bitmapengine/admission.py`, the same three refusals in the same order and words as
`SetEngine._validate`: object-wildcard gate, the schema's `Filter`s, cycle. The first two are schema code already
shared. Presence (duplicate add, absent remove) is one bit in `BmSubj`. The cycle question, set at a time (P3):

1. At open, run `RuleSet.apply` once per declared restriction on placeholder names. It yields, per stored family, the
   derived `(from predicate, to relation)` pairs. Rewrites keep both entities (asserted in P3 on every schema).
2. From those pairs, the static graph over `(type, predicate)` shapes. If the object's shape cannot reach the subject's
   shape, no cycle is possible and nothing is read. Every ticket, page or role grant in Jira ends here (REASONED).
3. Otherwise walk stored rows, pruned to shapes that can still reach the target, **from both ends, always advancing the
   smaller frontier**, and stop when they meet or either end runs dry. Under a `parent` tree one end is the ancestor
   chain, so moving a 32,000-page subtree reads about its depth, not the subtree. P3 ran the forward walk only.
4. Bridges as in `SetEngine._flow_reaches`: concrete to `w_any` on `bridged_in_shapes`; `w_all` to the type's
   population on `bridged_out_shapes`; `w_all` to `w_any` on `crossable_shapes`; plus the three pointwise rules of
   `_would_cycle`.

**Runner-up.** Keep delegating to a `SetEngine`. Correct today, but 4.7 GB per writing process at one million tickets
(`docs/tk314-scale-results-2026-12-06.md`, quoted in the design, not re-measured) and an O(store) open.
The set engine stays the referee in tests: accept and refuse must match on every write.

### D5. Every read runs in one snapshot, on its own short session

**Choice.** A read opens a short session on the caller's engine, starts a snapshot, reads the header (`stamp, generation,
watermark, stall` and the newest log id) in its first statement, judges the lag (D3), evaluates in as many statements as it
takes, and ends the transaction. All statements see one commit point (RUN, P7b), so there is no retry, no second header read
and no lock, and a lookup costs the same under any write rate.

- **PostgreSQL:** `REPEATABLE READ, READ ONLY`, set for that one transaction. A hot standby accepts it (REASONED).
- **SQLite file:** an explicit `BEGIN`. In WAL mode writers are not held up; without WAL a writer waits for the read.
- **SQLite on one shared connection** (in-memory): the caller's session is used as it is. Nothing else can write in between.
- **Not a breach of the isolation rule.** `store/source.py::assert_read_isolation` refuses a pinned snapshot because a catch-up
  under one can skip a committed log row for good (READ). This transaction advances nothing and cannot write, and its lag is
  judged inside the same snapshot. The helper sits beside that function; everything that writes stays at READ COMMITTED.
  `CLAUDE.md` says "the only accepted isolation level", so the coordinator shows the owner this exception and its new wording; no
  builder edits that file.
- **The caller's transaction is never ended by a read.** A catch-up owed by a read also runs on a short session. On SQLite, a caller
  that already holds the write lock would block it, so that case raises `LookupNotFresh` ("commit first").
- A session bound to a `Connection` instead of an engine is refused at open on PostgreSQL: a second connection could not see it.
- Cost: a caller already inside a transaction holds two pooled connections during a read. Documented.

`BmStore` gains `stamp`, a random 63-bit number, new on every applied write and rebuild; `epoch` is dropped (P5). It is the
key of D9's cache only. `generation` becomes a random 63-bit number too, drawn at every build and rebuild: as a counter, dropping
and rebuilding the view gave generation 1 again with ordinal 1 naming another object (RUN). `FORMAT_VERSION` becomes 2; an older
view is refused with "rebuild".

**Runners-up.** Read the stamp before and after under READ COMMITTED and retry, with a lock after 3 losses (the first draft):
sound, but one stamp per store makes unrelated writes void a read. At 5 writes a second a 0.5 s lookup loses 92% of its
rounds (REASONED), and overlapping share locks keep a waiting writer out (RUN on PostgreSQL 16). Versioned rows need a garbage
collector. One recursive SQL statement brings a second evaluator.

### D6. Writers on PostgreSQL

Order, one order everywhere: `SchemaRecord` row `FOR UPDATE` (the existing source lock), then `BmStore` row
`FOR UPDATE`, then catch up, admit, write `RelationTuple`, `TupleLog`, entity rows, the two bitmap rows, `BmStore`,
commit. **`rebuild` and `build_bitmap_view` take both locks in the same order, before the first DELETE, and read the log head after
both.** With the source lock alone, a `catch_up` worker's row written under old ordinals survived the rebuild, and a user
created later could read a document nobody gave them (RUN on PostgreSQL 16). A `catch_up` worker takes the `BmStore` lock only
and finds no row to lock before the first build, so it refuses. Readers take no lock, so no cycle of waits exists (REASONED). `_lock_source`'s body moves to a function both front doors
call; its memo on `(transaction, savepoint)` moves with it. Both locks go through `core.py::take_row_write_lock`, the
one dialect seam.

- The transaction is rolled back on **any** exit, `BaseException` included: `TK-347` is exactly this hole in
  `Store._write`, whose handlers catch `Exception` only (READ). Copy the pattern that lands there.
- The engine holds **no tuple-derived memory** except caches keyed by `(stamp, generation)`, so a rollback, a savepoint
  or an interrupt leaves nothing to repair. The prototype's `_admitted` / `_sync_admission` machinery goes.
- `ordinal`, `subj_ord`, `obj_ord`, `watermark` become `BigInteger` (P8).

### D7. Opening reads two rows; the audit is separate

**Choice.** Open reads `SchemaRecord` (compile) and the header of D5, and trusts the watermark. If there is no view row:
create one only when the log AND `RelationTuple` are empty for this id, both probed in one statement under the source lock;
otherwise raise and name `build_bitmap_view(session, store_id)`, which reads `RelationTuple`. An adopted store has tuples and no
log (RUN: a view born empty there gives a false ALLOW under `but not`). The fingerprint stays, moved
by each write, and is compared with `RelationTuple` only by `verify()`, which runs all of `check_invariants` and reads
the store. **Runner-up.** Today's `BitmapStore.open`, which hashes every tuple and rebuilds silently. That compares the
view with what else might have written, and D1 has already refused that writer.

**`build_bitmap_view` / `rebuild()` in bounded memory.** Today `BitmapStore.rebuild` holds every ORM row and every
group in dictionaries (READ). New form, under both locks of D6: allocate ordinals from a grouped query; then stream
`RelationTuple` as Core rows ordered by the subject-side key and write each group when its key changes; then again in
the object-side order. Each stream uses `yield_per` (a server-side cursor on PostgreSQL): a plain `execute` there fetches every
row first (RUN: 600,000 rows cost 102 MB before the first one, 0 with `yield_per`). Memory is one name-to-ordinal map, one
batch and one group.

### D8. The object-bound side

**Choice.** `bitmapengine/objects.py`, the shape P1 ran, for one object key `(T, o, r)`:

1. **Cone.** Breadth first over the data keys it can read, one query per relation and level (`BmObj` rows of the whole
   frontier plus the `T:*` row). A wildcard userset or star parent adds every mentioned instance of the type.
2. **Evaluate** the cone's components, dependencies first; a cyclic component is iterated from empty until nothing
   changes. Values are per subject shape `(type, predicate)`: a bitmap over that type's known ordinals and a star flag.
3. **Self-relation**: each key adds its own object to its own shape, outside the rewrite. In ordinals this needs none
   of `SetEngine._self_relation_corrected`, because a ghost object has the reserved virtual ordinal.

- `check` walks the same cone with one truth value per key and never reads a population. Where no `and` / `but not` is
  reachable it stops at the first hit. `check_many` shares one cone over all objects of the batch.
- `lookup_reverse` returns `SetLookupResult` (ids = shape number and ordinal), `BitmapStore.expand` the existing
  `ExpandResult`. Shapes that `check` refuses are dropped at the boundary with `schema/readcheck.py::lists_subject_shape`.
- The virtual ordinal becomes the constant 0xFFFFFFFF, which is never allocated, instead of `next_ordinal(type)`.
- `lookup` gains `object_type` / `relation` and evaluates only what those need, not the whole schema.

**Runner-up.** Port `SetEngine.expand`'s one-key-at-a-time recursion: one query per key, and the least independent
choice. The subject-bound `check` stays as an internal cross-check (BI3), no longer as the answer.

### D9. Pins: not built

The base answers everything. Pins (design section 6.3) are bought only by the numbers in section 6. An answer cache is
not a pin: a small per-process map from `(stamp, generation, subject, relation key)` to the bitmap makes page 2 free
and cannot be stale: key and value come from one snapshot, stamps never repeat, and an entry is added only after the whole
evaluation ended inside that snapshot. Nothing computed outside a snapshot is ever put in it.

### D10. Grouped ids: at rebuild now, live ranges only on a number

The owner's "IP addresses and defrag" (`TK-345` log). **Choice, first half:** `rebuild()` orders each type by its
grouping object, then by first mention. The group is the parent under the type's first tupleset whose parent type
differs from its own (`ticket.project`; for a page its space), or what the caller passes as `group_by={'ticket':
'project'}`. No answer can depend on it: it is a permutation, and a test holds it to that.
**Second half, gated:** reserve an aligned power-of-two range per group on first use, double it when full, never reuse
an ordinal within a generation (new table `zanzibar_bm_range`). An object first mentioned by some other tuple gets a
range-less ordinal until the next rebuild. **Runner-up.** Build both now: the second half touches the allocator that
"never reused" rests on, for a gain nobody has measured. A rebuild starts a new generation, so held ordinals and page
cursors are refused after it, never misread.

## 3. The bitmap a caller gets

### D11. Our ordinals inside, the caller's ids at the edge

```
bm = store.lookup_bitmap("user:alice", object_type="ticket", relation="can_view",
                         ids=BitmapIds("tickets", resolve), at_least=token)      # -> BitmapLookup
store.lookup_reverse_bitmap("can_view", "ticket:T-1", subject_type="user", ids=...)   # the same for "who can"
```

**Choice.** The call and result types are the ones the sibling plan defines for the graph index
(`docs/tk335-roaring-index-plan-2026-12-23.md` section 3.2, READ), so an app can swap backends: `BitmapLookup` holds
`ids` (portable roaring bytes; `.bitmap()` decodes), `covers_all` (a grant on `ticket:*` also covers objects no tuple
mentions), `excluded` (with `covers_all`: refused all the same) and `unmapped` (names the resolver did not know: listed,
never dropped in silence). This engine adds three things: `watermark` and `generation` on the result;
`BitmapIds.from_names()` for object names that are decimal integers, the common primary-key case; and `ids=None`, which
returns our own ordinals for `join_allowed` below, valid for one generation. Inside, ordinals stay the library's.
Two names on one id, or an id outside uint32, raise. **Under `covers_all` an EXCLUDED name without an id raises too**:
listing it as unmapped would let the SQL condition show an object the subject is refused.
**Runners-up.** (a) Let the app's integer BE the ordinal: free output, but a name that is not such an integer would
have to be refused or renumbered, which breaks "all backends accept the same tuples", and ids could not be regrouped.
(b) Hand out ordinals only: they change at a rebuild, so an app that stores them would one day read other objects.
**Limit.** Caller ids must fit uint32; a larger one raises. `BitMap64` exists in the pinned pyroaring 1.2.0 (RUN).

The types live in `src/zanzibar/bitmap_lookup.py` and the SQL form in `src/zanzibar/bitmap_sql.py`, the sibling plan's
names; neither knows a backend. The build plan's stage S1 writes them once, for both. The encoding is the one that exists:
`setengine/setops.py::SetOps.serialize` / `deserialize` (portable roaring bytes, both `SetOps`). No second codec is written.

### D12. In SQL

`bitmap_sql.allowed_ids_clause(column, result, dialect)` returns a SQLAlchemy condition:

- **PostgreSQL, nothing installed:** `column = ANY(:ids)` with a bigint array. With `covers_all`: `NOT (column = ANY(:excluded))`.
- **PostgreSQL with `pg_roaringbitmap`**, opt-in by argument: `rb_contains(:ids, column)`. That it reads our portable
  bytes and compares ids above 2^31 as unsigned is UNVERIFIED; the round-trip test decides.
- **SQLite:** `column IN (SELECT value FROM json_each(:ids))`.

Where the app's rows carry only the name, `store.join_allowed(name_column, bm)` joins `zanzibar_bm_entity` on
`(store, type, name)` and applies the condition to `ordinal`. Under `covers_all` the join is OUTER and the condition is
`ordinal IS NULL OR NOT (ordinal = ANY(:excluded))`: an unmentioned name has no entity row and is allowed, and without the
`IS NULL` arm it is dropped as soon as the exclusion list is not empty (RUN: `NULL NOT IN` a non-empty list is NULL). **That statement also requires
`zanzibar_bm_store.generation = :generation`**, outside the `OR`. Without it, a rebuild between the lookup and the query would show rows
the subject may not see. With it the query returns nothing, which is a denial. Runner-up: a dense bit string and
`get_bit`, no extension and smaller for huge sets; kept for section 6.

### D13. In search, and how old a bitmap may be

A bitmap is right as of `bm.watermark` and is not updated. The documented recipe is the owner's own: filter with the
bitmap, then `check_many` on the page about to be shown (at most a page of checks), so a revoke since the lookup cannot
reach the screen. The library never caches a bitmap past its stamp.

### D14. Paging

`lookup_page(subject, relation, object_type, limit, cursor=None)` returns names in ordinal order and the next cursor.
The cursor holds store, generation, question and last ordinal. Each page is computed from the current state (page 2
normally from D9's cache), so a revoked object never appears; one granted behind the cursor is missed until the next
listing, as with any keyset paging. After a rebuild the cursor raises `StaleCursor`. **Runners-up.** Order by name
(needs every name of the answer first); offsets (skip rows after a revoke). With `covers_all` the page lists mentioned objects
only and says so.

**Where exclusions happen.** Only in the "who can" direction (`[user:*] but not blocked`). A forward answer with exclusions needs an
object wildcard feeding a boolean relation, and every backend refuses that (RUN; `tests/test_tk116_oracle_only_setengine.py`).
Tests and sabotages of `excluded` therefore use `lookup_reverse_bitmap`. `covers_all` has one meaning per direction: forward, a star
on the OBJECT side; reverse, a star on the SUBJECT side.

## 4. The nets it joins

- **`tests/parity.py::ParityEngine`**: a `_BitmapSide` in `stateful`, through `BitmapStore`, roaring only. Its grid
  goes through `check_many` plus a random tenth through `check`; `post_op` runs `verify()`. Because it refuses
  undeclared reads like the set engine, it joins the loops over `set_sides` too (`_assert_refused`). The stateful
  hypothesis machines use `ParityEngine`, so they get it for free.
- **`tests/test_matrix.py`**: a `BitmapBackend` under BOTH `SetOps`, in all three 4-way matrices and De Morgan's laws.
- **`tests/test_lookup_oracle.py`**: a third side for `lookup`, `lookup_reverse`, `expand`; the crossable pools are the
  ones that made P2's star break red.
- **`tests/test_hypothesis.py`**: permutation invariance (answers, not bytes) and add-then-remove on the new side.
- **BI3**, in `verify()` on a sample: subject-bound, object-bound and `check` agree, asked at EVERY key of a cone, not
  only its root (P2: the root hid a one-round fixpoint).
- **PostgreSQL**: the new concurrency module imports `tests/dbengine.py`, so `scripts/pg_leg.py` derives it.
- Lean: nothing is modelled. One line in `formal/CORRESPONDENCE.md` section 7 says so.

## 5. Build steps, in order

Each step is committed alone, fast-checked on its own modules, with its sabotage output written in the test docstring.
`tests/` floors go up with each step; no step may lower the net count.

| # | step (size) | files | tests | sabotage that must turn red |
|---|---|---|---|---|
| 1 | View format 2: random `stamp` and `generation`, bigint, virtual constant, header read, the evaluator proven under the snapshot helper (built in the build plan's stage S2; the stand-alone engine keeps reading the caller's own uncommitted writes until step 4 wires the helper in); keep the probe scripts (M) | `bitmapengine/models.py`, `storage.py` (class renamed `BitmapView`), `evaluator.py`, `engine.py`; `docs/evidence/tk332-finish-probes-2026-12-23/` | `test_bitmap_storage.py`, new `test_bitmap_read_isolation.py` with a hook between any two statements (P7's schedule at every position), both databases | read without the snapshot: P7's false ALLOW. Make `generation` a counter: drop the view rows, rebuild, and a held ordinal names another object. `Integer` columns: an ordinal above 2^31 on PostgreSQL |
| 2 | Object-bound side: `check`, `check_many`, `expand`, `lookup_reverse`, narrowed `lookup`, BI3 (L) | new `bitmapengine/objects.py`; `engine.py`, `evaluator.py` | new `test_bitmap_objects.py`; `test_bitmap_engine_parity.py` (its stage-3 stub test becomes a parity test) | drop the self-relation; ignore the `T:*` row (crossable pool); one fixpoint round (two recursive arms under `and`); apply `but not` per userset |
| 3 | Admission from the view (M-L) | new `bitmapengine/admission.py` | new `test_bitmap_admission.py`: each write of the sweep, swarm, nested-group and TK69 pools against `SetEngine`, plus all orders of the TK69 writes; `test_tk320_acceptance_parity.py` | drop the in-bridge (`team` / `group:*#member` schema); drop the crossing hop (TK69 schema); answer "no path" for a recursive shape; give up the walk after one round |
| 4 | `BitmapStore` on the log: write path, lag rule, stall, `catch_up`, two-row open, streaming build, `verify()`; the stand-alone writer and its `SetEngine` go (L) | new `store/bitmap.py`; `bitmapengine/engine.py`, `storage.py` (the lock body in `store/source.py` was moved to a function in stage S2) | new `test_bitmap_store.py`; `test_bitmap_storage.py` (the known-limit pin and "a Store's id is refused" turn into "a plain `SetEngine` is refused" and "an unowned id is refused") | apply the view after the commit (test: a second session reads watermark = log head straight after, `catch_up` disabled; otherwise the next read repairs it and stays green); create the empty view when only the log is empty (an adopted store with a `blocked` tuple); drop the `IndexCursor` probe (graph `Store` and `BitmapStore` on one id, revoke here, untokened check there); drop `yield_per` (test: at most one batch of rows held); one read surface that skips the snapshot (step 1's hook, on every surface); a read that ends the caller's transaction (a flushed app row, a lagging read, a rollback: the row is gone); advance the watermark without applying; serve an untokened read while behind; catch `Exception` only and send a real signal mid-write; assert that open reads no `RelationTuple` row |
| 5 | Join the nets of section 4 (M) | `tests/parity.py`, `test_matrix.py`, `test_lookup_oracle.py`, `test_hypothesis.py` | themselves | wire `_BitmapSide` to answer from a set engine, corrupt a `BmObj` row, turn `verify()` OFF, and require the GRID to be red (`verify()` alone would go red and prove nothing about the wiring) |
| 6 | PostgreSQL and many instances (M) | new `tests/test_bitmap_ha.py`; `tests/dbengine.py` (register the tables) | two writers; reader against writer; `catch_up` worker with a lag against a writer, and against a rebuild; graph `Store` and `BitmapStore` on one id, both directions; rebuild under readers; reads on a read-only server session; peak client rows of a build | drop the `BmStore` lock, in the schedule lagging worker against writer (two writers stay serialized by the source lock and would stay green); rebuild skips the `BmStore` lock (the orphan-row schedule of D6); reverse the lock order in `rebuild` ONLY, against a writer (deadlock; reversed everywhere, no cycle forms) |
| 7 | Output: `lookup_bitmap`, `lookup_reverse_bitmap`, ids, SQL forms, paging, answer cache (M-L); closes `TK-318` for this engine | `store/bitmap.py`; it calls `src/zanzibar/bitmap_lookup.py` and `bitmap_sql.py` (stage S1) | new `test_bitmap_output.py`: equals `lookup()` through the map; SQL rows equal `check` per row, both databases; `pg_roaringbitmap` round trip where installed | through `lookup_reverse_bitmap`: drop exclusions under a star, and drop the `IS NULL` arm; drop the generation condition and rebuild between lookup and query; key the cache by fingerprint (P6) and by a counter (P5); fill the cache from an evaluation outside a snapshot (P7's schedule, then a second call); leave an unmapped name out of `unmapped`; do not raise on an unmapped excluded name (a stale-style ALLOW) |
| 8 | Grouping at rebuild (S) | `bitmapengine/storage.py`, `store/bitmap.py` | answers equal before and after under any `group_by`; ticket ordinals of a project are contiguous | renumber `BmEntity` but not one key column |
| 9 | Benchmark, `TK-334` (M), idle machine | `benchmarks/atlassian_scale_bench.py` (a third backend), results doc | its own controls | the bench's answer check against the set engine at f=0.1 |
| 10 | Docs and release notes (S) | `README.md`, `docs/architecture/overview.md`, `CHANGELOG.md`, `formal/CORRESPONDENCE.md` section 7 | docs gates | none |

Steps 2 and 3 can run side by side after 1: step 3 touches only its own new files until step 4 wires it in. A fuzz run is owed after 2, 3 and 5, the
PostgreSQL leg after 1, 4, 6 and 7. Step 4 needs `TK-347`'s fix merged first (same pattern).
Bitmaps on the graph index (`TK-335`, `TK-345`) share only `bitmap_lookup.py` and `bitmap_sql.py` with this plan.

## 6. What a measurement decides

`TK-333` predicts, `TK-334` measures the built engine; where they differ, `TK-334` wins. Worlds at f=1.0, bar DEC-42.

| question | default | number that flips it |
|---|---|---|
| Pins | none | typical or heavy subject, `page#can_view` or `ticket#can_view`, bitmap ready: over 0.25 s predicted (M1 + M3) starts the design; over 0.5 s measured builds it, for that relation only |
| Before pins, on Confluence | IN lists, or one scan when 25% of the type is asked (`evaluator.py::_SCAN_FRACTION`, a guess) | M7's cost per range run against per row scanned: set the fraction where they cross |
| Shortcut in `check` by the subject's own groups | no | `check` p50 over 2 ms on SQLite (the graph index's figure in `tk314`), or M4's median cone over about 50 keys |
| Live id ranges | no, regroup at rebuild | bytes read per typical lookup at least 2x those right after a grouped rebuild, once 10% of tickets were added, AND that lookup over 0.25 s |
| Read one container, not the whole bitmap, on a write | whole (`storage.py::_flip`) | p50 of a write to a `user:*` family over 15 ms |
| A stored translation from ordinals to caller ids | no, read the names | translating the heavy answer over 0.25 s |
| Dense bit string in SQL | no, bigint array | the filtered query on a heavy subject's bitmap over 0.5 s with the array |
| Reads while a writer runs | no change expected (D5) | lookup p50 beside one busy writer over 1.5x the quiet p50: find the cause before any claim against DEC-42 |
| Bitmap side in every `ParityEngine` | yes | it adds over 25% to the `tests` tiles: then on in the matrix, lookup oracle and stateful machines only |

## 7. What stays out

- Pins, change-stop, differential rows (design stages 5 and 6), unless section 6 says so.
- Counts in bitmaps: they are for the graph index (`TK-345`); the base here is a set.
- A Lean model; caller-supplied ordinals; ids above uint32; vacuum of ghost names without a rebuild.
- `Store(index='bitmap')`, a graph `Store` that also maintains this view, a background worker, publishing.
- Bloom or XOR filters (they cannot be listed, paged or put in SQL; `TK-332` log 2026-12-12d).

## 8. Risks

- **R1.** Confluence may miss 0.5 s without a pin: about one range run per page of the answer
  (`docs/tk333-probe-2026-12-23.md` section 2). Known before step 9 if `TK-333` runs first; it blocks no step here.
- **R2.** On PostgreSQL every level of a cone is a round trip; a 40-deep page tree is about 40 levels. If the `check`
  row of section 6 flips on PostgreSQL only, a recursive query for one parent family is the first remedy.
- **R3.** Admission is now decided by a second implementation. A disagreement with `SetEngine` is a bug here by default.
- **R4.** A read takes a second pooled connection when the caller is inside a transaction. A pool as small as the number of such
  callers can stall. Documented, with the remedy (end the transaction first, or a larger pool).
- **R5.** On SQLite without WAL a long read delays the writer. The docs recommend WAL; the benchmark records the mode.

## 9. For the owner

1. In your app's tables and search index, what identifies a ticket or page: an integer id, or a key such as `PROJ-123`?
   Default until answered: both work, and integer names need no map.
2. May your PostgreSQL install the `pg_roaringbitmap` extension? Default: assume not; everything works without it.

## 10. The attack round, and what became of each finding (2026-12-23)

Each was checked again before the change; "RUN" means its probe was repeated for this reconciliation and gave the same result.

| # | finding | checked | outcome |
|---|---|---|---|
| 1 | A `BitmapStore` revoke stays ALLOW in a graph `Store` on the same id | RUN | D3: the write is refused when a graph index reads this id |
| 2 | A view born empty over tuples with no log | RUN | D7: both must be empty |
| 3 | Rebuild and a `catch_up` worker do not exclude each other | RUN, PostgreSQL | D6: rebuild takes both locks |
| 4 | Retry on a store-wide stamp starves long lookups, then writers | RUN (locks); arithmetic redone | D5 redesigned: one snapshot per read |
| 5 | `generation` as a counter repeats | RUN | D5: random |
| 6 | Five sabotages would prove nothing | READ, REASONED | section 5: moved or given a schedule |
| 7 | The cache could keep a torn answer | REASONED | D9: filled only from inside a snapshot |
| 8 | NULL ordinal under `covers_all` with exclusions | RUN | D12 |
| 9 | A read could commit or drop the caller's statements | READ | D5: reads use their own session |
| 10 | The streaming build is not streaming on psycopg2 | RUN | D7: `yield_per` |
