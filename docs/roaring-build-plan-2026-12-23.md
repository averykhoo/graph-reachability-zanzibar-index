# Roaring engine and roaring index: the build plan (2026-12-23)

> **ACTIVE-PLAN**, opened 2026-12-23 for `TK-332`, `TK-333`, `TK-334` (engine) and `TK-318`, `TK-335`, `TK-345` (index).
> Live state is the task rows. Corrections are appended dated at the top; freeze when the last of these rows closes.
> Designs: `docs/tk332-finish-plan-2026-12-23.md` ("E-plan"), `docs/tk335-roaring-index-plan-2026-12-23.md` ("I-plan").
> This file holds order, ownership and gates only; what to build is in those two.

**Update 2026-12-24 (M-P): the probe ran at full size** (`docs/tk333-probe-2026-12-23.md`, top). Predicted bitmap lookup, SQLite, warm: Jira 0.02 to
0.04 s; Confluence typical 0.16 to 0.24 s, heavy 0.27 to 0.40 s, worst 0.52 s. No pins now. **E8 also builds an order in which a parent's children
get neighbouring ordinals** (one range run per visible page today). M-E must time PostgreSQL too: its round trips, one per tree level, are unmeasured.

**Update 2026-12-24 (E4): the front door is built, checked by two other agents (PASS after one fix round) and merged** (`b110c43`, `fed0d07`).
Their first round found two stale ALLOWs, both a graph index built beside a `BitmapStore` revocation; fixed, 0 stale in 360 and 400 rounds.
One checker compared 1.14 million facts on both databases, 0 wrong.

- **Next: M-P, the probe at f=1.0, on the idle machine, BEFORE E5 to E9** (the owner asked on 2026-12-24 whether the engine will scale).
- **E6 also owes, from the last check:** `verify()` can call a healthy view corrupt while another writer commits (require watermark = log head in
  the audited snapshot, or retry); `build_index` / `Store.adopt` against a first `Store` open deadlocks on PostgreSQL (source lock and `zanzibar_store`
  row taken in opposite orders; nothing wrong is stored); tests for three rules that have none (`lag()` counts one store only, a `*` beside a
  named subject in `one_tuple_of_each_kind`, an `IntegrityError` in a catch-up recorded as a stall).
- **D1 also owes:** the `GraphIndexOwnsWrites` text and docs must say to build the index first: a graph `Store` opened on a
  `BitmapStore`'s id denies everything until `catch_up()` or its next write.

**Update 2026-12-24 (later): M-G ran, and the cache (G3 to G6) is not built.** Agent's call, PROVISIONAL. RUN on an otherwise idle 4-core cloud
machine, both databases; report `benchmarks/results/tk335-report.txt`, raw files `benchmarks/results/tk335-sqlite/` and `tk335-pg/`.

- **A live bitmap is already fast.** Median person, no cache: 0.008 s (open-1000) and 0.013 s (scoped-2000, 7.2 million closure rows) on
  SQLite; 0.016 s and 0.019 s on PostgreSQL. DEC-42 asks for 0.5 s.
- **The pre-set rule said "DELETE" (hit rate 95% to 99% at a 10% writer share).** That rule chose HOW to build a cache, not WHETHER. A cache would
  save 10 to 20 ms per lookup and add a second place where a stale ALLOW could live, so it is not worth its risk or its upkeep.
- **What would reopen it:** a live bitmap over 0.1 s for the median person on a graph index somebody really runs.
- **The graph's limit is its writes, not its reads:** one issue 8 to 16 s, one team change up to 719 s (SQLite) and 1,188 s (PostgreSQL), both on open-1000.
  The roaring engine is the answer to that, so the effort goes there. M-H falls with the cache.
- **Left on the index track:** D1's records only.

**Update 2026-12-24: E2, E3, X1 and G2 are built, checked by another agent (PASS) and merged.** G2 failed its first check and passed the recheck.

- E2 `96329b1` (its checker: 536,640 facts against the oracle, 0 wrong), E3 `c009000` (its checker: about 170,000 writes on SQLite plus a
  PostgreSQL run against `SetEngine`, 0 disagreements by exception type and message), X1 `9ae654a`, G2 `1d54ac7`.
- E-plan D4 is corrected by E3: `SetEngine` refuses on type restrictions before the object-wildcard gate, and admission follows it. The two-ended
  cycle walk ships; its statement count is flat for ordinary writes and grows by about one per 500 nodes when both ends are wide.
- **E4 also owes:** the snapshot for every engine read (`expand` and `result_keys` included); `subject_type` / `subject_predicate` on
  `lookup_reverse`; `check_agreement()` called by `verify()`; admission wired in under the write locks; admission and engine built from one text.
- **Order:** M-G runs next, alone on this machine, while GitHub runs the gate and the fuzz sweep on the merge. E4 starts after it.

**Update 2026-12-24 (owner): what is built here ships in 0.1.4.** Owner: "everything we build will just ride along on 0.1.4 for free, let's
just keep going". So § 1's first rule and the `a44417f` line below no longer hold. The tag goes on a later commit, which needs its own gate,
fuzz sweep, dry run and independent release check, and release notes that cover the new tables. The owner pushes the tag from the laptop.

**Update 2026-12-23 (night): S2, E1 and G1 are built, checked by another agent (PASS each) and merged.** Agent's calls, PROVISIONAL.

- S2 `dc94fa8` + `ffbd44a` (first check FAIL: an interrupt left a pooled connection at the snapshot level; fixed, recheck PASS). E1 `416f773`.
  G1 `8f1c8b5`. Checkers' own oracle runs: E1 385,151 facts read beside a writer, 0 wrong; G1 about 445,000 SQL-filtered rows, 0 wrong.
- **§ 1's first rule is narrowed.** The roaring track goes to the work branch, so that GitHub runs the gate and holds a copy. `master` stays
  on `a44417f` until the tag `v0.1.4` exists, and the tag names that commit, so nothing here can enter 0.1.4.
- **New stage X1 (S), before G2:** the checkers' minor points on S2 and G1 (docstrings, one refusal's wording, a test that would hang).
- **E4 also owes:** `result_keys` / `excluded_keys` inside one snapshot (a rebuild committed between their statements gives a wrong name, seen
  on both databases); the view's format checked on every write, through `header()`; no silent rebuild on a fingerprint mismatch; the note
  that an ordinal from a rolled-back transaction can go to another name.
- **D1 also owes:** an existing database runs `create_all` once for the two new tables; a caller that ignores `unmapped` loses rows; a
  `formal/CORRESPONDENCE.md` § 7 entry for the id map, which has no Lean model.

**Correction 2026-12-23 (owner's answers, DEC-43 amendment of the same day: keys are strings, no extension, SQLite too).** This wins over
the two designs where they differ. Agent's calls, PROVISIONAL.

- **The id map is the library's own, on both tracks.** The engine has one (`BmEntity`, never reused). The graph index gets the same kind in
  G1: a `(store, type, name) -> ordinal` table, never reused within a generation, maintained in the write's own transaction. The I-plan's
  required caller resolver becomes optional. Reusing graph node ids instead is allowed only if G1 shows that they are never recycled.
- **`join_allowed(name_column, result)` is the main SQL form**, for both tracks; `allowed_ids_clause` on an integer column is the extra.
  It keeps the generation check and the `covers_all` / `excluded` rules of E-plan D12.
- **Dropped:** `BitmapIds.from_names()` for integer names, and every `pg_roaringbitmap` leg (S1, E-plan D12, I-plan 3.6).
- **SQLite is a full target:** each exit check that names PostgreSQL also runs on SQLite, file database in WAL mode and default journal mode.
  M-P, M-E and M-G record the SQLite filter query too.
- **First look at the SQLite filter (RUN once, on a shared machine: a hint, not evidence).** SQLite 3.55, in memory, 1,000,000 string keys, ids
  through `json_each` joined to the map, "newest 50 allowed": 0.006 s for 1,000 ids, 0.09 s for 24,000, 0.92 s for 240,000. A Python callback
  that tests the bitmap while walking the rows: 0.22, 0.25 and 0.44 s. So S1 builds the join and S1's agent measures whether very large
  answers need the callback form (it works only in the process that registered it).

**Update 2026-12-23, S1 and C1 done, each passed by another agent.** `TK-345` is a NO-GO by the thresholds set beforehand
(`docs/tk345-closure-blobs-2026-12-23.md`): nothing more is built for it. Three rules from S1 for every later stage:

- **The map contract.** Within one generation a name's map row is never deleted and never changes its ordinal, an ordinal never goes to a second
  name, and a generation number is never used twice; dropping rows needs a new generation in the same transaction. A query cannot notice
  a breach, so each owner of a map table tests it itself (E1 for `BmEntity`, G1 for the graph index's table).
- **ANALYZE after a bulk build** of a map table on PostgreSQL: without statistics "newest 50" through the join ran past 20 s (RUN, busy machine).
- Id arrays go out in the column's declared type (`bitmap_sql.py::_array`); anything else is not hashed under `OR`.

Nothing is built yet. All choices are the agent's, PROVISIONAL. Labels as in the designs: READ, RUN, REASONED.

## 1. Rules for every stage

- **Nothing here ships in 0.1.4.** No stage merges into the release branch before the tag `v0.1.4` exists. READ: `pyproject.toml` leaves
  `zanzibar.bitmapengine` out of the wheel, but the new modules outside that package would be packed.
- One agent per stage, one stage per file at a time. Side-by-side stages work in separate worktrees; the coordinator merges.
- **The coordinator alone edits** `formal/verify.sh` (floors), `CHANGELOG.md`, `HANDOFF.md`, `tasks/`. A stage reports its test count.
- `CLAUDE.md` is edited by no stage. S2 brings back REPEATABLE READ for read-only transactions, which its isolation line does not allow for:
  the coordinator shows the owner that exception and the new wording (E-plan D5).
- Sabotages are listed in the design step named in the table. Each is seen red, and its output goes in the test's docstring.
- **Exit of every stage:** its modules green, its sabotages red, `python scripts/handoff_lint.py` clean, and another agent (not the
  builder) confirms both. At each merge: the branch's GitHub `gate` run, the `postgres` job included (DEC-44).

## 2. Stages, in order

| stage | what (size) | owns | needs | exit check besides § 1 |
|---|---|---|---|---|
| **S1** shared output | `BitmapIds`, `BitmapLookup`, refusals, `allowed_ids_clause` (M) | `src/zanzibar/bitmap_lookup.py`, `bitmap_sql.py`, `tests/test_bitmap_output_types.py` | - | hand-made results give the right SQL rows on SQLite and PostgreSQL |
| **S2** shared seams | `try_row_write_lock`; short side session; snapshot read; source lock as a function (M) | `graphindex/core.py`, `store/source.py`, `tests/test_roaring_seams.py` | `TK-347` merged | P7's schedule: True without the snapshot, False with it, both databases |
| **E1** view format 2 | E-plan step 1 (M) | `bitmapengine/{models,storage,evaluator,engine}.py`, `tests/test_bitmap_storage.py`, `test_bitmap_read_isolation.py`, `docs/evidence/tk332-finish-probes-2026-12-23/` | S2 | probe scripts are tracked; old views refused |
| **E2** object side | E-plan step 2 (L) | `bitmapengine/{objects,engine,evaluator}.py`, `tests/test_bitmap_objects.py`, `test_bitmap_engine_parity.py` | E1 | at least 100,000 generated facts, 0 wrong against the oracle |
| **E3** admission | E-plan step 3 (M-L) | `bitmapengine/admission.py`, `tests/test_bitmap_admission.py`, `test_tk320_acceptance_parity.py` | E1 | 0 disagreements with `SetEngine`, by exception type and message |
| **E4** front door | E-plan step 4 (L) | `store/bitmap.py`, `bitmapengine/{engine,storage}.py`, `tests/test_bitmap_store.py`, `test_bitmap_storage.py` | E2, E3 | no in-memory `SetEngine` left; open reads no tuple row |
| **E5** nets | E-plan step 5 (M) | `tests/parity.py`, `test_matrix.py`, `test_lookup_oracle.py`, `test_hypothesis.py` | E4 | a dispatched `fuzz.yml` run is green |
| **E6** many instances | E-plan step 6 (M) | `tests/test_bitmap_ha.py`, `tests/dbengine.py` | E4 | `verify.sh pg` green with the server really used |
| **E7** output | E-plan step 7 (M-L) | `store/bitmap.py`, `tests/test_bitmap_output.py` | S1, E4 | per-row SQL equals `check`, both databases, both directions |
| **E8** grouped rebuild | E-plan step 8 (S) | `store/bitmap.py`, `bitmapengine/storage.py`, `tests/test_bitmap_grouping.py` | E7 | answers equal under every `group_by` |
| **E9** bench code | E-plan step 9, code and controls only (M) | `benchmarks/atlassian_scale_bench.py`, its test | E8 | answer check against the set engine at f=0.1 |
| **G1** output, no cache | I-plan step 1, and step 6's tests (M) | `store/_store.py`, `graphindex/wildcard.py`, `setengine/engine.py`, `src/zanzibar/__init__.py`, `tests/test_tk318_lookup_bitmap.py`, `test_tk318_bitmap_sql.py` | S1, S2 | equals the oracle grid on both backends; closes `TK-318` |
| **G2** M1/M2 script | I-plan step 8, code and controls only (S-M) | `benchmarks/tk335_cache_probe.py`, its test | G1 | a hand-worked world gives the drop counts written out by hand |
| **G3** tables and hooks | I-plan step 2 (L) | `graphindex/{models,core,processor,bitmap_cache}.py`, `store/build.py`, `formal/correspondence_anchor_pin.txt`, `tests/test_tk335_bitmap_cache.py`, `test_tk122_table_namespace.py` | S2, **M-G** | 0 wrong surviving rows, judged by the oracle, object wildcards included |
| **G4** fill and read | I-plan step 3 (L) | `graphindex/bitmap_cache.py`, `store/{_store,apply}.py`, the anchor pin, `tests/test_tk335_bitmap_cache.py` | G1, G3 | no miss waits on a writer over 1 s, both databases |
| **G5** nets | I-plan step 4 (M) | `tests/parity.py`, `test_matrix.py`, `test_hypothesis.py` | G4, E5 | tests tiles grow by at most 25%; `fuzz.yml` green |
| **G6** races | I-plan step 5 (M) | `tests/test_tk335_bitmap_races.py` | G4 | S9 and S10 red on the server |
| **C1** closure count script | I-plan § 4.2 (M) | `benchmarks/tk345_closure_blobs.py`, its test | - | every control in § 4.2 seen red |
| **D1** records | E-plan step 10, I-plan step 7 (S) | `README.md`, `userdocs/`, `docs/architecture/overview.md`, `formal/CORRESPONDENCE.md`, `pyproject.toml` and `MANIFEST.in` (the wheel exclusion), `tests/test_tk344_release_contents.py` | all built | release-contents and docs gates green |

**What runs side by side.** S1 and C1 can start now, in new files. After S2, the E and G tracks share no file, except the suites that
E5 owns first and G5 after it. Inside a track, E2 and E3 run together, and so do E6 and E7. The I-plan's step 9 is C1.

**Built once:** the id map, result type and SQL form (S1); locks, side session and snapshot (S2); the bitmap encoding, which already
exists as `setengine/setops.py::SetOps.serialize` and is reused by both tracks.

## 3. Measurements, and what each decides

All on this machine (15 GB RAM, 4 cores, 48 GB disk): one world at a time, every other agent stopped, 1-minute load under 1.5 before the
start, databases deleted between worlds. `paranoia` is recorded with every time.

| run | after | size that fits | result that flips a choice |
|---|---|---|---|
| **M-P** `TK-333` probe at f=1.0, Jira then Confluence | now (the script exists) | about 9.9 and 11.1 GB (READ, an estimate). Controls c1 and c2 need 18 to 23 GB, so they stay at f=0.1 | typical or heavy lookup over 0.25 s predicted: start the pin design (E-plan § 6) beside E5, build nothing yet. Range cost against row cost sets `_SCAN_FRACTION` |
| **M-G** M1 and M2 | G2; **G3 waits for it** | open to 1,000 issues, scoped to 2,000 (READ, `tk314`: 3.2 GB peak; larger worlds passed its 900 s cap) | hit rate under 50% at a 10% writer share AND cold fill over 0.1 s: G3 and G4 build "keep the bitmap, recheck changed objects" instead of delete; the I-plan is corrected and attacked again first |
| **M-C** `TK-345` counts | C1 | I-plan § 4.2's worlds; memory to itself | counts only, so load does not matter. GO needs rows/blobs >= 10, bytes no larger, at most 20% of statements outside the closure, on every routine write. Expected NO-GO: close `TK-345` with the table. GO: a new design and a new plan |
| **M-H** M3 | G4 | as M-G | hooks over 10% of a write: one batched delete at the end of the cascade |
| **M-E** `TK-334` at f=1.0 | E9 | one world per run; the set engine is compared at f=0.1 (at f=1.0 it peaked at 9.6 to 10.2 GB and takes minutes per lookup) | lookup with its bitmap over 0.5 s: build the pin for that relation. The other rows of E-plan § 6 are read off the same run |

**If the machine is never idle,** S1, S2, E1 to E9, G1, G2 and C1 still finish, and M-C still gives its verdict. G3 to G6 and any claim about DEC-42
stay open. The E track alone delivers the required output (a bitmap per subject) at tenant size; the graph index builds only small
tenants, so the G track is for those.

## 4. Order for one team of agents

1. S1 and C1 now; M-P whenever the machine is free; S2 as soon as `TK-347` is merged.
2. E1 and G1 side by side. Then E2 with E3, and G2.
3. Idle window: M-G, and M-C if it has not run. E4.
4. E5, E6 and E7, beside G3 then G4.
5. E8, E9, G5, G6. Idle window: M-E and M-H.
6. D1. Merging to `master` and any release after 0.1.4 need the owner's word.

## 5. Open, and who settles it

- `pg_roaringbitmap`: its cast, its operator, and ids above 2^31 are UNVERIFIED (S1's opt-in leg decides; nothing depends on it).
- The fill race on PostgreSQL is argued, not run (G6 decides; a red there sends the I-plan § 3.4 back to design).
- The two-ended cycle walk has not been run; only the forward walk has (E3 decides; the fallback is the forward walk).
- A snapshot read on a real hot standby is REASONED (E6 tests a read-only session, not a standby).
