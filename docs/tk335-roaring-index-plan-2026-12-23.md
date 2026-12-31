# Roaring graph index: a per-subject bitmap cache (TK-335), and counting bitmaps for the closure (TK-345)

FROZEN 2026-12-31 (session 2026-12-26a): TK-335, TK-345, TK-318 closed; below, the plan as it stood

> **ACTIVE-PLAN**, opened 2026-12-23. Rows: `TK-335` (part 1), `TK-318` (its bitmap API), `TK-345` (part 2). Design only: no
> source changed. Corrections append dated at the top; freeze when the rows close.

Labels: **READ** (source read first-hand 2026-12-23), **RUN** (a scratch probe, results in § 8), **REASONED** (argued, nothing run).
No timing was taken as evidence. Owner words: `DEC-43` amendments 12d, 12e, 13a and `DEC-42`.
**Reviewed 2026-12-23** (before the first commit, so the body was corrected in place): an attack round found 14 problems, all real,
though one named a remedy that does not exist; § 9 lists each. Order of work: `docs/roaring-build-plan-2026-12-23.md`.

## 1. Result in short

- **Part 1 is buildable, but not by the outbox alone.** The row's plan ("drop the rows of the subjects named by new outbox rows")
  leaves stale ALLOWs: a residue change writes no outbox row. RUN: over 475 random writes, 1,344 cached answers changed and the
  outbox-subject rule missed 825. Treating a `*` subject as "everyone" still missed 5. The rule below missed 0.
- **Rule:** a cached row is keyed by (subject, object type, relation, id space) and is deleted in the write's own transaction when an
  outbox row or a residue change touches that exact subject (or its star) AND that exact object type and relation.
- **Part 2 will probably be no-go for write speed.** RUN on small worlds: most statements of a write are outside the closure
  update, and with both directions stored the rows written fall by 1x to 5x, not by 10x or more. Closure payload does shrink
  a lot. The measurement in § 4 settles it at larger sizes; build nothing for part 2 before it has run.

## 2. Facts the design rests on

1. READ: `src/zanzibar/graphindex/core.py::ReachabilityIndex._emit` is the only live writer of outbox rows. It fires when a closure
   row appears or disappears, not when only its count changes. RUN: adding a role member who already had access wrote 6 to 9 count
   updates and 0 outbox rows. The answer does not change either, so no drop is needed.
2. READ: rows are buffered and inserted by `core.py::ReachabilityIndex._flush_outbox`, once per direct-edge change. Each row carries the
   type, name and predicate of both ends, so it stays usable after a node is deleted. It does not say which of the two `*` nodes
   (`w_any`, `w_all`) it means.
3. READ: `src/zanzibar/graphindex/processor.py::DeltaProcessor._store_residue` is the only live writer of `Residue`, and it emits no
   outbox row. RUN: `user:*` added to a boolean relation writes one outbox row, for the leaf `viewer.0`, and none for `viewer`;
   linking that folder to a doc gives every user a new doc and writes one row, whose subject is the FOLDER.
4. READ: for a bare subject S, `src/zanzibar/graphindex/wildcard.py::WildcardIndex.lookup` is a function of three inputs: closure rows
   from S's node, closure rows from `w_any` of S's shape, and residues (S's shape in `stars` and S not in `neg`, or S in `upos`).
   Restricted to one (object type, relation), it reads only closure rows whose object has that shape and residues of that
   relation on that type. **This is the whole dependency set, and § 3.3 covers each part of it.**
5. READ: for a concrete userset subject such as `group:eng#member`, `WildcardIndex._self_lookup` also runs `check` over derived keys, so
   the answer can depend on any state in the store.
6. READ, RUN: object wildcards feeding a boolean relation are refused by BOTH backends (since TK-320;
   `tests/test_tk116_oracle_only_setengine.py`), so a FORWARD lookup never has exclusions on any accepted schema. "Who can" lookups do:
   `[user:*] but not blocked`.
7. READ: node ids are never reused (`sqlite_autoincrement`; old tables refused by
   `src/zanzibar/store/schema_io.py::refuse_reusable_node_ids`), but a deleted name can return with a new node id.
8. READ: `core.py::ReachabilityIndex._lock_store` holds `FOR UPDATE` on the store row until the transaction ends, with a memo keyed
   (root, nested) transaction so a rolled-back savepoint re-locks. `processor.py` never calls it itself, so a direct `reconcile`,
   `backfill` or `audit_fixpoint` can change a residue without the lock.
9. READ: `src/zanzibar/graphindex/bulk_build.py` inserts edges, residues and outbox rows itself and passes through neither
   `_flush_outbox` nor `_store_residue`.

## 3. Part 1: the per-subject bitmap cache (TK-335, TK-318)

### 3.1 Decisions

| # | Choice | Runner-up | Why |
|---|---|---|---|
| D1 | Two hooks: `_flush_outbox` (reads the buffered rows) and `_store_residue` (diffs old and new) | Drop once after the cascade, from new outbox rows | The runner-up misses residue changes (RUN, 825 of 1,344). It also depends on outbox rows existing, which TK-238 plans to gate off on union-only schemas; a hook on the buffer must stay ahead of that gate |
| D2 | Delete by exact (subject or its star, object type, relation) | Delete every row of the subject | Both are sound. RUN: exact dropped 1,387 of 26,125 kept answers, per-subject 7,293. A write to `project#viewer` need not cost a user their ticket bitmap |
| D3 | Delete, do not patch (**open until M2**, § 3.7) | Record the changed objects next to the row; the next read rechecks only those | It is the owner's "invalidate cache directly". A writer also cannot patch: the bits are the caller's ids, and a writer does not know the id of a ticket it has just heard of. Measurement M2 can flip this |
| D4 | Delete in the database, inside the write's transaction | A `before_commit` listener | Rollback and savepoint rollback then undo the drop with the write. A listener misses a commit issued on the raw connection, the hole already stated in `src/zanzibar/graphindex/cascade_mark.py` |
| D5 | Key by subject NAME, object type, relation, id space, format | Key by node id | A subject with no node still has answers through a star, and nodes come and go |
| D6 | The caller supplies the ids: `BitmapIds(space, resolve)` with `resolve(names) -> {name: uint32}` | Library-owned ordinals | TK-318: the app joins on its own ids, and library ids must not leak out |
| D7 | Fill through a short claim row (§ 3.4) | Hold `FOR SHARE` on the store row for the whole fill | The runner-up blocks every writer while a large bitmap is computed |
| D8 | Bare subjects are cached; concrete usersets are answered live | A store-wide epoch for usersets | Fact 5. An epoch would drop them on every write; users are what a search filter needs |
| D9 | New read function; `lookup` is left as it is | Change `lookup` to read by shape | `lookup` is a pinned anchor of the Lean map, and the new read needs one statement and no ORM objects |
| D10 | `Store.lookup_bitmap` always runs the freshness check first | Let SQL join the cache table directly | A direct join skips the stall check. The supported SQL form takes the returned bitmap as a parameter (§ 3.6) |

### 3.2 Tables and API

Two new tables in `src/zanzibar/graphindex/models.py`, following the `zanzibar_*` naming rule:

- `zanzibar_lookup_bitmap`: `store_id, subject_type, subject_name, subject_predicate, object_type, relation, space, format` (unique
  together, in that order except that `object_type, relation` come second and third so a star drop is one index range),
  `token` (random per claim), `claimed_at`, `covers_all`, `payload` (portable roaring bytes; NULL means claimed, not ready),
  `unmapped` (JSON list of names the resolver did not know).
- `zanzibar_lookup_bitmap_shape`: `store_id, object_type, relation` (unique), `applied_log_id`. One row per shape anyone has ever
  cached. A writer reads this handful of rows once per transaction and ignores every flip of another shape, so a store that
  never caches pays one empty SELECT per write transaction.

`format` is a constant bumped whenever a library fix changes what a lookup answers, so rows written by the old code are not read.

```python
Store.lookup_bitmap("user:alice", object_type="ticket", relation="can_view",
                    ids=BitmapIds("tickets", resolve), at_least=token) -> BitmapLookup
# BitmapLookup: ids (portable bytes; .bitmap() decodes), covers_all, excluded, unmapped, cached
Store.lookup_reverse_bitmap("can_view", "ticket:T-1", subject_type="user", ids=...)   # "who can"; never cached
```

- `covers_all`: every object of the type, including ones the index has never seen; the caller reads it as "all rows minus
  `excluded`". **Only one marker variant counts per direction: `all` for `lookup_bitmap`, `any` for `lookup_reverse_bitmap`.** The other
  variant is a by-product with no claim (READ: `wildcard.py::LookupResult`) and is ignored. RUN: with `member: [user, group:*#member]`,
  alice in `g1` only gets the marker `(group, member, any)` while `check` on `g2` is False; reading it as "all" is a wrong ALLOW.
- `excluded`: only `lookup_reverse_bitmap` can fill it (fact 6). An excluded name without an id raises, on both backends.
- `unmapped`: names the resolver did not return. They are cached WITH the payload, and a hit resolves just that list again and adds any
  id found. That is sound: a name on the list is part of the answer, so the drop rule covers it like any other. Without this, one deleted
  ticket with leftover tuples would switch the cache off for everyone who can see it. Over 10,000 names: returned uncached.
- Refused: an id outside uint32, and two names mapped to one id (either would grant the wrong object).
- The id-space contract, in the docstring: within one `space`, an id keeps its meaning. Changing the numbering means a new
  `space` name. Reusing a deleted object's id is safe only after its tuples are removed, since that removal is what drops the row.
- `SetEngine` gets both calls in the same shape, computed live and never cached, so the backends can be compared.

### 3.3 The drop rule, case by case

**Edge rule** (hook in `_flush_outbox`): for each buffered row whose object type and predicate are a cached shape, delete the rows of
that shape for subject (type, name, predicate). If the name is `*`, delete the rows of that shape for EVERY subject with that type and
predicate. **Residue rule** (hook in `_store_residue`, which already has the object type and relation): for each star shape in
`stars` old XOR new, delete all subjects of that shape; for each id in `neg` or `upos` old XOR new, delete that subject by name;
if an id no longer resolves to a node, delete all subjects for that object type and relation. RUN: unresolvable ids did occur (2 in
475 writes), so that last arm is live code, not a formality.

| Case | What is written | Dropped by | Label |
|---|---|---|---|
| Union relation gained or lost | ADDED / REMOVED row for (S, object) | Edge rule | READ |
| Path count changes, still positive | No outbox row | Nothing; the answer is the same | READ, RUN |
| Derived edge added or removed by the processor | The same two hooks: derived edges go through `_add_direct_edge_unsafe` | Edge rule | READ |
| Derived relation gains or loses a star | Residue only | Residue rule, `stars` | RUN |
| Subject blocked or unblocked under a star | Residue `neg`; no outbox row for the public relation | Residue rule, `neg` | RUN |
| Subject held by `upos` | Residue only | Residue rule, `upos` | READ |
| `[user:*]` tuple on a union relation | Row with subject `*` | Edge rule, star arm. Covers users with no node | RUN |
| Object under an object star, no node yet | Nothing | Nothing; `covers_all` already covers it | READ |
| New node under an object star | ADDED rows from every ancestor of `w_all` | Edge rule | READ |
| Object star added or removed | Rows with object name `*` | Edge rule; the match is on object shape, so `covers_all` drops too | REASONED |
| `*` row that meant `w_all`, not `w_any` | Row with subject `*` | Edge rule; drops too much, never too little | READ |
| New object linked by TTU to a parent whose viewer is a star | One ordinary row plus a residue | Residue rule. This is the case the TK-335 row text would have missed | RUN |
| Node garbage-collected, then recreated | REMOVED rows while both ends are live, later ADDED | Edge rule; name keys do not care about the id | READ |
| Object node with a residue removed | `_clear_derived_key` ends in `_store_residue` | Residue rule | READ |
| `remove_node` | REMOVED rows before deletion | Edge rule | READ |
| Wildcard `backfill`, processor `backfill`, `audit_fixpoint`, recursive-group solve | All end in the two hooks | Both rules. The hook must take `_lock_store` itself (fact 8) | READ |
| `build_index`, `rebuild_index` | Bypass both hooks (fact 9) | Explicit: delete all cached rows of the store in the build's transaction | READ |
| `prune_outbox` | Deletes old outbox rows | Not needed: the drop happened when the row was written, and nothing reads the outbox later | READ |
| `catch_up` | `src/zanzibar/store/apply.py::advance_index`, one transaction with the cursor | Both rules; the drop, the change and the cursor commit together | READ |
| Apply fails, index stalls | The transaction rolls back, drops included | Rows are right for the old cursor but **not served**: `src/zanzibar/store/_store.py::Store._require_index_freshness` raises `IndexStalled` first (D10) | READ |
| Rollback, savepoint rollback | Database undoes write and drop together | See the memo rule below | REASONED |
| A writer running an older library version | Moves the cursor, drops nothing | The `applied_log_id` check below | REASONED |
| Raw SQL edits to index tables | Nothing | Not covered, as for every read today; `rebuild_index` clears it | REASONED |

**Memo rule.** While a writer holds the store lock no new claim can appear, so a key deleted once in a transaction need not be deleted
again. The memo of deleted keys and shape rows is held in one slot keyed by the (root, nested) transaction objects, like
`_locked_txn`. Entering or leaving a savepoint empties it, so rows brought back by a savepoint rollback are deleted again.

**Older writers.** `advance_index` finishes by setting `applied_log_id` on the shape rows to the new cursor. If, on entry, a shape row
does not equal the cursor, someone moved the index without dropping: it deletes that shape's cached rows before going on. Setting the
value without the entry check would hide the gap, so that is a sabotage (S7).

- **A reader compares database values only, in one statement:** the hit read joins payload, shape row and `IndexCursor`, requires
  `shape.applied_log_id = cursor.applied_log_id`, and returns the cursor and the stall columns for the freshness test. `Store.cursor` is
  never used here: it is an ORM copy nothing refreshes (RUN: after another instance wrote, it said 2 while the database said 3). With
  it, instances would delete each other's rows after every write, and could serve a revoked bitmap.
- On a mismatch the read is a miss. Its claim (T1, holding `FOR SHARE`) reads the cursor from the database, locks the shape row, deletes
  the shape's rows and sets the value.
- Below `Store` (the cache module driven directly, as in `tests/parity.py`) there is no cursor, so the caller passes `cursor=None` and the
  check is off. `Store` always passes one; a missing cursor row is then a miss, not a pass.

Runner-up: a release note saying "upgrade all writers first". A mechanical refusal is worth one small UPDATE.

### 3.4 Filling while someone writes (PostgreSQL, READ COMMITTED)

**T1 and T2 run on their own short session on the same engine; the caller's session only runs the hit read and is never committed.**
`source.py::_require_clean_session` would not protect the caller: a row already flushed or executed is invisible to it, and T1's commit
made one public (RUN). The own session also carries no paranoia guard, which would scan every residue of the store on each of the two
commits (RUN: 0.17 s per commit at 20,000 residues at the `residue` tier); T1 and T2 write only the two cache tables. Where no second
connection exists (in-memory SQLite, a session bound to a `Connection`): compute live, cache nothing.

1. **T1, claim.** `SELECT ... FOR SHARE SKIP LOCKED` on the `zanzibar_store` row. No row back (a writer is active, or no store row)
   means: compute live, return, cache nothing. Otherwise upsert the shape row, insert the claim with a random `token`, commit. A young
   claim by someone else means compute live; an old one (its process died) is replaced. Age decides only who fills, never correctness.
2. **T2, compute and publish.** One SELECT computes the answer (§ 3.5); the resolver maps names to ids. Then `SELECT ... FOR UPDATE SKIP
   LOCKED` on the claim row by key and `token`; nothing back means return the answer uncached. Otherwise set `payload`, commit.

**Why a stale row cannot survive.** Take any writer W that changes this answer. W takes `FOR UPDATE` on the store row before its DELETE.
That lock and T1's `FOR SHARE` exclude each other, so exactly one of these holds:

- **T1 commits before W has the lock.** W's DELETE is a later statement, so its snapshot sees the claim, and it matches on the key
  columns only (not on `token` or readiness). If T2 publishes first, W deletes the ready row. If W deletes first, T2 finds the row locked
  or gone and caches nothing. If W rolls back, the row returns and is right, because nothing changed.
- **W ends before T1 has the lock.** T2's SELECT is a later statement than T1's commit, so it sees all of W.

W may change rows before it takes the lock (fact 8). The first case still holds: only the order of W's lock and W's DELETE matters.
REASONED, not run: this needs the server, so it is step 5's test. Neither step waits for a writer, which matters because a write can
hold the store lock for many seconds, against a 0.5 s target.

**What the `token` is for.** Two sessions never need it: a deleted claim is simply gone. Three do: R1 claims and computes; W revokes, deletes
the claim, commits; R2 claims the same key; R1 publishes its old answer into R2's row unless the token is compared. The same holds
when R2 replaced R1's aged claim.

Runner-up: read the outbox watermark before and after, and cache if equal. Rejected: residue changes do not move it.

**SQLite.** T1 and T2's publish take the write lock, but **not** through `core.py::take_row_write_lock`, which waits (RUN: 40.1 s behind an
open writer). A sibling in `core.py`, `try_row_write_lock`, asks once with `busy_timeout` 0 on that connection, restores the old value
in a `finally` (the connection goes back to the pool), and reports busy, which means return uncached. On PostgreSQL the same
function is the `SKIP LOCKED` select, so the dialect branch stays in one place. With one writer at a time the two cases above apply.

### 3.5 The one-statement read

`UNION ALL` of (a) closure rows from S's node or `w_any` of S's shape to objects of this type and predicate, returning name and
wildcard variant, and (b) residues of this relation on this type with non-empty `stars`, or with a `ResidueRef` naming S; Python then decodes
the JSON and applies the same test as `WildcardIndex._collect_residue_memberships`. That test compares ids, so arm (b) also selects S's own
node id, as a scalar subquery: fetched in an earlier statement, S could be "no node" while a later one blocks it by id, and a star would
then let it through. Of the variants only `all` becomes `covers_all`. One statement is one snapshot, so a
concurrent commit cannot give half of each. Columns, not ORM objects: with `expire_on_commit=False` a loaded `Residue` could be stale.
`ResidueRef` does not say whether S is in `neg` or `upos`, so the JSON stays the authority.

### 3.6 Search filter and SQL

- **Search filter:** `ids` is the standard portable roaring format; send the bytes, or intersect with the engine's own bitmap.
- **PostgreSQL, no extension:** `WHERE ticket.id = ANY(:ids)`. **With `pg_roaringbitmap`:** pass the bytes as one parameter cast to
  `roaringbitmap` and test containment. The exact cast and operator are UNVERIFIED; the round-trip test decides.
- **SQLite:** `ticket.id IN (SELECT value FROM json_each(:ids))`.
- One helper, `src/zanzibar/bitmap_sql.py::allowed_ids_clause(column, result, dialect)`, builds these and handles `covers_all` and `excluded`,
  the two parts a hand-written clause would forget. `ids` above int4 need a bigint array; the helper picks it.

### 3.7 The cost to know about

READ, RUN: a new issue gives a new object to each person who can see it, so each such person's `ticket#can_view` bitmap is dropped.
In the small open world one new issue flipped 40 of 40 users; in the team profile, 3 for an ordinary project and 30 of 30 for a public one.

**And nobody can refill while a write runs.** T1 skips when the store row is locked, and on this backend a write holds it for 17 to 58 s per
new issue (READ, `docs/tk314-scale-results-2026-12-06.md`, 1,000 users). So in an open tenant with writes back to back the hit rate goes to
about zero (REASONED), and every read is a live lookup: 0.03 to 0.54 s median at the sizes that build. Answers stay right.

**So D3 is decided by M2 before the fill is built, not after.** For open tenants the runner-up is the likely winner: keep the payload, let the
two hooks write the changed object's name beside it, and recheck only those names on read. An old row then stays usable during and
after a write. Both hooks already know the object, so the hooks and their tests are the same work either way. M1 and M2 need no cache table:
M1 times `lookup` as it is, M2 counts what the hooks' rule would drop, so both can run first.

## 4. Part 2: the closure as counting bitmaps (TK-345)

### 4.1 What the small probes already say (RUN, § 8)

| Write (team profile, 318 issues, 30 people) | Closure rows changed | Blobs, both directions | Fall | Statements outside the closure update |
|---|---|---|---|---|
| Add ordinary issue | 102 | 44 + 21 | 1.6x | 714 of 1,164 |
| Add public issue | 202 | 42 + 20 | 3.3x | 1,069 of 2,903 |
| Add team member | 761 | 1 + 761 | 1.0x | 52,105 of 59,778 |
| Revoke team member | 567 | 1 + 567 | 1.0x | 47,410 of 51,232 |

In the open world (120 users): add issue 814 rows against 136 + 21 blobs (5.2x), set level 237 against 128 + 10 (1.7x).

- **Both directions are needed**: `lookup` reads subject to objects; a closure update and `lookup_reverse` read object to subjects. A change over
  A subjects and D objects then costs about A + D blobs, not A x D. When one side is 1, as when a person joins a team, there
  is no gain at all (REASONED, and RUN above).
- **The cascade dominates.** For a team member it is 87% of statements, so a free closure would speed that write by at most 1.15x.
- **Payload shrinks well.** 231,281 pairs: 87,502 bytes subject to objects and 870,011 bytes object to subjects. With ids
  scattered on purpose, 4,163,058 each. Row and index overhead is not counted.
- Path counts were all 1 in the team profile and at most 4 in the open one, so few count slices would exist.

These worlds are tiny, so this is a forecast, not the verdict.

### 4.2 The measurement, to be coded as `benchmarks/tk345_closure_blobs.py`

No product change. SQLite, `paranoia=False`, one process, writes a JSON of raw counts; a separate pure `decide(counts)` gives the verdict.

**Worlds.** `benchmarks/atlassian_scale_gen.py::make_world('jira', f, profile='team', n_users=1000, issue_mult=m)`, seed 20261206: f in
{0.003, 0.01, 0.02} at m = 0.3, and m in {0.05, 0.3, 1.0} at f = 0.003, to grow people and issues separately. Then jira
`profile='open'` at f = 1e-5 with `n_users` in {40, 120, 360}. A build or write stopped by the time box is reported as missing, never as a pass.
Built as `benchmarks/atlassian_scale_bench.py::build_cell` does (`build_index(..., bulk=True)`).

**Writes.** The kinds of `atlassian_scale_bench.py::phase_writes_team` and `phase_writes`, three different targets each, with the matching
revoke. Undo by restoring a copy of the database file, not by a reverse write.

**Counted per write**, from a snapshot of (subject, object, direct count, indirect count) before and after:

1. `rows`: closure rows inserted, updated, deleted. Also gross row-writes, by a statement listener, since a pair can change twice.
2. `blobs`: distinct (subject, object id >> 16) and (object, subject id >> 16) whose content changed, separately for the exist bitmap,
   each slice of count - 1, and the direct-edge set.
3. `bytes`: serialized size of every changed blob after the write. Compared with 162 bytes per closure row, from TK-325's 130 MB for
   801k rows (an upper bound, as that includes the other tables; the script measures its own with `dbstat` where available).
4. `rest`: statements outside `ReachabilityIndex._add_direct_edge_unsafe`, over all statements.
5. `outbox` rows, `residue` writes and `_reconcile_subject` calls: a bitmap closure removes none of these.
6. Once per world: histogram of path counts; pairs per blob; and bytes under four id orders: as built, grouped by project in aligned
   ranges (the owner's "IP addresses"), grouped then 10% of issues moved project (decay), and scattered.

**Verdict.** Routine kinds: add ordinary issue, add public issue, add team member, revoke team member, set level.

- **GO** only if, at the two largest completed worlds, EVERY routine kind has gross `rows` / `blobs` >= 10, changed `bytes` <= the row
  bytes they replace, and `rest` <= 0.20 (so the write could become at least 5x cheaper).
- **STORAGE ONLY** if not GO, but total closure bytes with overhead fall by >= 10x at every world. Record it; do not build, since
  the walls seen so far were write time (TK-314, TK-325), not disk.
- **NO-GO** otherwise. Close with the table.

The numbers 10 and 0.20 are PROVISIONAL and mine. Reason: moving the closure to blobs re-does the core write path, so it must buy
about one order of magnitude, and 5x is the least that moves a write of minutes toward the interactive range.
If TK-333 shows the bitmap engine serving whole lookups under 0.5 s, GO also needs a reason to want this backend for writes at all.

**Controls. Each must be seen to fail.**

- The blobs, decoded, must equal the closure rows exactly, both directions, before and after each write. Sabotage: drop the top slice; red
  in the open world, where counts reach 4. (The team world has only count 1 and would stay green, so it cannot be the control.)
- Scattered ids must give a `rows`/`blobs` ratio near 1. If not, the block count is wrong.
- A hand-worked world: 3 subjects joined to a group holding 2 objects, counts written out by hand.
- `decide` red cases: one routine kind missing; one kind at 9.9; `rest` at 0.21; an incomplete world offered as largest.
- A write that changes nothing must report 0 in every column.

### 4.3 If the verdict is GO

1. New tables `zanzibar_closure_blob` (store, direction, node, slice, block, payload), slice 0 = exist, slices 1 to 31 = digits of
   count - 1, since `core.py::MAX_PATH_COUNT` is 2**31 - 1. Direct edges stay as `Edge` rows: they carry `derived` and the cycle test. That is
   a floor on rows written (RUN: 576 of the team member's 761 changes were direct edges).
2. The closure update adds `count(a, u) * count(v, b)` for each pair: for each subject, shift-and-add over slices, with an
   overflow test before anything is written.
3. Outbox rows are still one per flip, taken from old exist XOR new exist. Keeping them keeps the cascade and part 1's hooks unchanged.
4. Dual run first: rows and blobs both written, compared inside each commit at the full paranoia tier, over the matrix, parity and hypothesis suites. Only
   then drop the rows.
5. Id ranges by project are a hint only: no answer depends on them, an id is never reused within a generation, and defragmenting is a
   full rebuild.

**Lean.** READ: `formal/CORRESPONDENCE.md` § 3 maps `Closure.lean::DirectGraph` and its path-count theorems to the counts, and says that
those theorems are not chain-connected to the state's edges. The arithmetic is the same, so the theorems stay true; what changes
is what represents the count. So: no theorem changes expected (REASONED); the anchors are re-pointed to the blob code; § 8.1 gets an entry like P2's
("same final counts, different storage"); and the claim that blobs hold the same counts rests on the dual-run test, stated as tested,
not proved. If the blob update ever computes anything other than the same final counts, the Lean model must change first.

**Part 1 needs no Lean change** (READ: § 7.3 says graph-side lookup has no Lean model). It gets a § 7.3 note, and the content pins of
`_flush_outbox`, `_store_residue` and `advance_index` in `formal/correspondence_anchor_pin.txt` are re-pinned after review, since all three gain a call.

## 5. Build steps, in order

Each sabotage is applied by hand, seen red, and its output recorded in the test's docstring.

1. **Bitmap API, no cache (TK-318).** Files: `store/_store.py`, `graphindex/wildcard.py` (new read function only), `setengine/engine.py`,
   `src/zanzibar/__init__.py`; the types and the SQL helper come from the build plan's stage S1. Tests: new `tests/test_tk318_lookup_bitmap.py`: both
   calls equal `lookup()` / `lookup_reverse()` mapped through the ids, on the matrix schemas, both backends, against the oracle grid; id refusals; `unmapped`;
   the `[group:*#member]` world of § 3.2. **S1:** drop `excluded` in `lookup_reverse_bitmap`, each backend; red on `[user:*] but not blocked`
   (the forward call has no case that could turn red, fact 6; its conversion gets one hand-built result). **S2:** skip `neg` in the new
   read; red. **S2b:** let either marker variant set `covers_all`; red.
2. **Tables and hooks.** Files: `graphindex/models.py`, new `graphindex/bitmap_cache.py`, `graphindex/core.py::ReachabilityIndex._flush_outbox`,
   `graphindex/processor.py::DeltaProcessor._store_residue`, `store/build.py`, the anchor pins, `tests/test_tk122_table_namespace.py` (its table count is 10, becomes 12). Tests: new
   `tests/test_tk335_bitmap_cache.py`: rows planted for every (subject, shape), random writes as in § 8 plus one named test per table row
   of § 3.3; after each write every surviving row must equal the oracle's answer. **S3:** remove the residue hook. **S4:** treat `*` as an ordinary name. **S5:**
   skip the drop in `rebuild_index`. The random walk stays green there, since rebuilding a healthy index changes no answer (RUN), so S5
   has two tests of its own: an async store with a pending revoke, and an index with one edge deleted by hand, cursor unchanged; plant a ready
   row from the wrong index, rebuild, and the row must be gone. **S6:** key the memo by root transaction only; the savepoint test goes red.
3. **Fill, read, older writers.** Files: `graphindex/bitmap_cache.py`, `store/_store.py`, `store/apply.py`. Tests: same file: hit, miss, dead claim, usersets
   not cached, stalled index refuses although a ready row exists, `at_least`; an unmapped name gains an id and appears with no write; a flushed app
   row, a miss, then a rollback: the row is gone; SQLite writer holding the lock: a miss returns within about 1 s; two instances with
   `expire_on_commit=False`: a write by A costs B only the affected subjects. **S7:** drop the entry check of
   `applied_log_id`; a write by a simulated older version then serves a stale ALLOW. **S7b:** compare `Store.cursor` instead of the database value; the two-instance test goes red. **S8:** read the cache before the freshness check; the stalled test goes red.
4. **Put it in the standing suites.** Files: `tests/parity.py`, `tests/test_hypothesis.py`. Every op of the ParityEngine plants the cache rows of a bounded sample of its
   grid subjects inside the op's own transaction, so each later op checks invalidation without two guarded commits per fill. It drives the cache module
   directly: the graph side there has no `Store` and no cursor. A `Store`-level version goes through `ConnectedBackend` in the matrix. Record the suite time before
   and after. S3 again, here; red.
5. **PostgreSQL races.** Files: new `tests/test_tk335_bitmap_races.py`, reached through `tests/dbengine.py` so the `postgres` job picks it up. Two sessions, stopped at
   each point of § 3.4, and the three-session schedule of its token paragraph (S9's test, also with an aged claim): writer between T1 and compute, between compute and publish, writer rolled back, writer holding the lock (reader must return
   without waiting), savepoint. **S9:** publish without checking `token`. **S10:** T1 without `FOR SHARE`. Both must go red.
6. **SQL helper against this backend.** Files: `tests/test_tk318_bitmap_sql.py` (the helper is stage S1's). Same rows as `check` one by one,
   `covers_all` and `excluded` included, both directions. **S11:** ignore `covers_all`. The extension leg is opt-in, and a hard error when required and absent.
7. **Records.** `formal/CORRESPONDENCE.md` § 7.3, `docs/architecture/overview.md`, `userdocs/`, `CHANGELOG.md`. The upgrade note is loud: existing databases must run
   `create_all` for the two tables; until then writes fail with `TablesNotCreated`. A silent skip was rejected, since a writer that cannot see the table cannot drop
   from it.
8. **Measure M1 and M2** in `benchmarks/`: **before step 3**, which they decide (§ 3.7).
9. **TK-345 measurement script** (§ 4.2). Independent of 1 to 8. Stop there unless GO.

## 6. What depends on a measurement

| Id | Measure | Number that flips the choice |
|---|---|---|
| M1 | Cold fill of `ticket#can_view` for the widest and the median user, at the largest worlds that build, with `paranoia` off AND at `residue` | Over 0.5 s for the median user: the cache alone does not meet DEC-42, so do the D3 runner-up or serve this from the bitmap engine |
| M2 | Rows dropped per write kind, and the hit rate of one writer beside several readers, at writer busy shares of 1%, 10% and 50% | Hit rate under 50% at the 10% share, with M1 over 0.1 s: build "keep payload, recheck changed objects" instead of delete |
| M3 | Statements and time the hooks add to a write with every user cached; stored bytes and dead rows | Over 10% of the write: collect keys and delete once at the end of `run_cascade`, still inside the transaction |
| M4 | `= ANY(array)` against the extension at 1k, 100k and 1M ids | None for v1. Decides only which form the docs recommend first |
| M5 | § 4.2 | `rows`/`blobs` >= 10 and `rest` <= 0.20 on every routine write: GO |

## 7. What stays out

- Caching concrete userset subjects, and caching `lookup_reverse` (users per object).
- Joining the cache table directly from application SQL: it would skip the stall and freshness checks.
- Ids above uint32; library-owned ids handed to callers.
- Pre-filling after a write. **Eviction is in, and simple:** a claim first deletes the oldest rows above a cap per store (10,000, PROVISIONAL, a
  `Store` argument), because one row can reach 125 KB (1,000,000 tickets), rows for any name can be created by reads, and an open tenant rewrites them.
  A subject with no node and an empty answer gets no row. Deleting a row is always safe.
- Patching payloads in place, unless M2 flips it.
- Speeding up the cascade. § 4.1 shows it is where write time goes, so a set-at-a-time `_reconcile_subject` is the better next lever if part 2 is
  no-go. It needs its own row and design.
- MySQL, and any isolation level but READ COMMITTED.

**Owner questions: none.** The D3 delete rule is the owner's own words; the TK-345 thresholds are provisional and cheap to change before the run.

## 8. Probes run (2026-12-23, SQLite, Python 3.13, scratch only)

Scripts were scratch files and are not kept; the recipes are here so step 2 and step 9 can rebuild them.

- **Residue changes and the outbox.** A folder with `viewer: [user, user:*] but not banned` and a doc with `viewer: viewer from parent`, through `Store`,
  printing new outbox rows, residues and lookups after each of four writes. Results are quoted in § 2 fact 3.
- **Drop rules.** 12 seeds x 40 random adds and removes on a schema with stars, nested groups, TTU, recursion and chained booleans; subjects `u1`, `u2`,
  `u3`, `*` and `ghost` (no node). Around each write, all answers for 11 (object type, relation) shapes were compared. 475 admitted writes, 1,344
  changed answers. Missed: outbox subject only 825; outbox plus star 5; § 3.3's rule 0. Answers were judged by the index's own `lookup`, not
  the oracle, and object wildcards were not in the schema; step 2's test must add both.
- **Write counts.** Jira worlds: open at f = 1e-5 with 40 and 120 users; team at f = 0.003 with `issue_mult` 0.05. Statement counts by listener, split on
  whether `_add_direct_edge_unsafe` was on the stack; closure rows by before and after snapshot. One write per kind. Results in § 4.1. A larger team
  world (`issue_mult` 1.0) ran out of its one-minute box at the team-member write and is not used.
- **Blob sizes.** Team at `issue_mult` 0.3, exist bitmap only (all counts were 1), serialized with `pyroaring`, ids as built and scattered by a multiplicative
  hash.
- **Reconciliation (2026-12-23).** `attack-index/{p,q,r}.py` in the session scratchpad `roar/` were run again with the same results; they are the RUN labels
  dated to the review above. Timings there are single samples on a shared machine: orders of magnitude, not evidence for M1.

## 9. The attack round, and what became of each finding (2026-12-23)

| # | finding | checked | outcome |
|---|---|---|---|
| 1 | Which cursor value the older-writer check compares | RUN | § 3.3: database values, one statement |
| 2 | S9 stays green with two sessions | REASONED | § 3.4 names the three-session schedule; step 5 |
| 3 | S5 stays green | RUN | step 2: two tests of its own |
| 4 | S1 stays green | RUN | Right. But the proposed remedy, a set-engine-only schema (`_OWC_BOOL_SHAPES`), no longer exists: the set engine refuses it too, and `tests/test_lookup_oracle.py` now pins that refusal. S1 moved to the new `lookup_reverse_bitmap` |
| 5 | The read commits the caller's transaction | RUN | § 3.4: own session |
| 6 | No fill while a write runs, and the commit drops everyone | READ, REASONED | § 3.7: M2 runs first and picks D3 |
| 7 | Two guarded commits per fill | RUN | § 3.4: no guard on that session; M1 at both tiers |
| 8 | SQLite waits 40 s | RUN | § 3.4: `try_row_write_lock` |
| 9 | One unmapped name disables caching | REASONED | § 3.2: the list is cached and resolved again |
| 10 | Marker variant `any` read as "all" | RUN | § 3.2, S2b |
| 11 | The subject's node id outside the statement | READ, REASONED | § 3.5 |
| 12 | The parity engine has no cursor | READ | § 3.3, step 4 |
| 13 | Unbounded growth | REASONED | § 7: a cap |
| 14 | Wrong path in D4 | READ | fixed |
