# The open owner questions, ruled on 2026-12-28 (under DEC-46)

**FROZEN 2026-12-28** (the report as written by the deciding agent; the decision record is DEC-47).

Decider: a fable reading agent. Nothing run but greps, reads and a byte count; no suite, no benchmark.
Labels: READ (first-hand in the file named), REASONED (argued, not run), UNVERIFIED (taken from a doc's own claim).
All nine are decided. **None needs the owner now.** Three things stay the owner's as before: pushing the 0.1.4
tag, any push to `master`, and money for a second environment if it is ever asked for.

One finding outside the questions, to file: see "Found while reading" at the end.

## Q1. Rolling back to an old release: instruction or enforcement

- **DECISION: written instruction, plus one enforcement that already exists: TK-390 in 0.1.4. Reject option (b)**
  (the new writer marking the OLD cursor row as stalled).
- **Reason:** with TK-390 in 0.1.4 a rolled-back 0.1.4 asks the database whether the log is ahead of its cursor
  and falls back or refuses by itself, so the code enforces the only target worth rolling back to. Writing into
  an old table to protect 0.1.3 breaks the owner's "nothing old is touched" for a release that also carries
  three known wrong-ALLOW bugs.
- **Evidence:** READ `docs/tk372-cut-over-plan-2026-12-27.md` §2.1 (stale ALLOW both ways, RUN there), §2.3,
  open calls 1 and 2; READ `tasks/TK-390-*.md` acceptance. REASONED: that a caught-up 0.1.4 is then safe; not run
  (S11 runs it).
- **Do:** the upgrade note names **0.1.4 as the rollback target**; rolling back to 0.1.3 or older is "rebuild
  with the old library before any old process serves", in bold, with the outbox-copy and node-id lines of §2.3.
  S11 gets two cases: 0.1.3 without `catch_up` must DIFFER (the planted fault already listed), and 0.1.4
  without `catch_up` must answer RIGHT (by fallback) or refuse. File RISK entries as §7 says.
- **NEEDS OWNER: no.**

## Q2. TK-390 and TK-391 into 0.1.4

- **DECISION: yes, both.**
- **Reason:** both can ALLOW a banned user in published 0.1.3 and 0.1.4 is the security release; Q1 depends on
  TK-390 being in it.
- **Evidence:** READ `tasks/TK-344-*.md` last log line (both RUN on the PyPI wheel, UNVERIFIED by me), `CHANGELOG.md`
  Unreleased "Fixed", `tasks/TK-390-*.md` log (first independent check said FIX), `wt/syncfresh` at `bbc75da`.
- **Do, in this order:** (1) TK-390 merges only after a verifier other than its builder passes the FINAL source
  (the first check found a false ALLOW in the fix itself). (2) **0.1.4 is cut from a commit BEFORE S1 (the
  rename)**: 0.1.4 keeps the old table names and the rows form as default; the cut-over is the next, breaking
  version. (3) Fold the Unreleased section into `[0.1.4]`, with a new date; `tests/test_tk122_release_metadata.py`
  holds heading and `__version__` equal. (4) The gate green on that exact commit. The tag is the owner's.
- **NEEDS OWNER: no for the content; yes, as always, for the tag.**

## Q3. Backtest may pause writes

- **DECISION: yes.** Stop writers, `catch_up` both, compare the grid.
- **Reason:** each index is a function of the log up to its cursor, so the comparison only means something at
  one log position; a live cursor-aligned reader is a new design that buys the goal nothing.
- **Evidence:** READ plan §2.3 step 3, open call 3. REASONED otherwise.
- **Do:** say in the procedure that a comparison on a COPY of the database (dump or file copy) needs no pause of
  the live one; that is the form to recommend to anyone who has traffic.
- **NEEDS OWNER: no.**

## Q4. REPEATABLE READ exception in CLAUDE.md

- **Checked, and it is so, in TWO places, not one** (READ):
  - `src/zanzibar/store/source.py::snapshot_read`: a second connection, `SET TRANSACTION ISOLATION LEVEL
    REPEATABLE READ, READ ONLY` on PostgreSQL, explicit `BEGIN` on SQLite. Callers:
    `src/zanzibar/store/bitmap.py` (the open, line 293, and `BitmapStore._snapshot`, line 614, on 2026-12-28).
    The CALLER's session is still held to READ COMMITTED (`assert_read_isolation(session)` just before).
  - `src/zanzibar/graphindex/invariants.py::_read_one_state`: the `full`-tier post-commit check opens a fresh
    session at REPEATABLE READ. Not declared read-only on the server; it only reads.
- **DECISION: state it.** The rule is about a caller's session; the library's own side sessions that only read
  are the exception, both named.
- **Exact words** (replaces the sentence from "**`READ" to "SERIALIZABLE included."):

  ```
  **`READ
    COMMITTED` is the only isolation level a caller's session may have** —
    `TupleSource`/`Store` raise `UnsafeIsolationLevel` at construction for anything else,
    SERIALIZABLE included. Only the library's own side sessions, which only read, pin a snapshot
    (REPEATABLE READ): `store/source.py::snapshot_read`, `invariants.py::_read_one_state`. The
  ```
  ("The" is the first word of the unchanged next sentence.) +180 bytes.
- **Do:** this edit can land now, alone (33,218 + 180 = 33,398). The owner had asked to see the wording
  (handoff doc); DEC-46 passes the call here, so show the diff in the close digest rather than ask.
- **NEEDS OWNER: no.**

## Q5. `ZANZIBAR_PARANOIA=residue` scoped to the write

- **DECISION 1: the trade is accepted; `residue` stays the recommended production setting.**
- **Reason:** a check of about 170 s per commit is one nobody can leave on at full size, so the old tier
  protected small stores only; the scoped one still refuses the `ZT-P0-1` fault on the write that causes it.
  What it gives up (damage already stored, rows a faulty write changes without naming them) is a whole-store
  audit's job, and tests still run the full tier.
- **Evidence:** READ `wt/refsets` `docs/tk389-scoped-residue-check-2026-12-27.md` (the "no longer catches" list,
  the 49-fault table, the Jira timings; all RUN there, UNVERIFIED by me); symbols exist:
  `graphindex/invariants.py::check_residue_hygiene`, `graphindex/residuecheck.py::check_residue_touched`,
  `store/build.py::_whole_check_due`.
- **DECISION 2, exact words** (replaces the three lines of the bullet). I shortened the proposal: with Q4 it
  did not fit (33,661 against 33,500). Measured in a scratch copy: Q4 + Q5 = 33,492 bytes, 8 under the cap.

  ```
    * `ZANZIBAR_PARANOIA=residue` — recommended in production: aborts a write that leaves a
      residue naming a deleted node (`ZT-P0-1`) or an I14 regression, judged only on what that
      write touched (`TK-389`; a build is checked whole). Damage already stored, or in rows a
      write did not name: `check_residue_hygiene` or `full`/`fixpoint`, on a copy.
  ```
  +94 bytes. Dropped for room: "made past the library" (it is "damage already stored") and "one misread kind
  only `fixpoint`" (kept as `full`/`fixpoint`; the detail lives in the TK-389 doc).
- **Do:** (1) this text lands WITH the TK-389 merge, not before: `158e56c` is not an ancestor of the work branch
  (`git merge-base --is-ancestor`, exit 1), and until then the old sentence is the true one. (2) The userdocs
  page on paranoia says the same and recommends a periodic `check_residue_hygiene` on a copy. (3) S11 and the
  full-size benchmark run one whole check on each built store. (4) Do not raise `MAX_BYTES` to fit; 8 bytes of
  room means the next CLAUDE.md rule must prune something first.
- **NEEDS OWNER: no.**

## Q6. PostgreSQL WAL of a small write in the set form

- **DECISION: accept and document. The block layout does not change before the sets become the default.**
- **Reason:** the 24 times is 153 KB against 6 KB, the worst case (first touch of each page after a forced
  checkpoint); the ten writes together log 0.88 times today's with full page writes on and 1.05 off, and a new
  issue at full size averages 474 KB with no checkpoint forced. Today's rows cannot be built at full size at
  all, and no layout that spreads a write over several tables avoids a page image per page.
- **Evidence:** READ `docs/tk350-full-size-plan-2026-12-25.md` write table and kill rule 2 (RUN there, small
  Jira with 1,000 people; UNVERIFIED by me). REASONED: the PostgreSQL advice below.
- **Do:** (1) `userdocs/how-to/postgresql.md`: say why (whole pages after a checkpoint), then advise
  `wal_compression` on (lz4 or zstd from PostgreSQL 15), a longer `checkpoint_timeout` and a larger
  `max_wal_size` (fewer first touches, at the price of a longer crash recovery). **Say never to turn
  `full_page_writes` off**: that trades WAL for torn pages. (2) A RISK entry. (3) The final PostgreSQL cells
  record WAL bytes per write under steady writes, no checkpoint forced, so the documented figure is the
  ordinary one and the 24 times is named as the worst case. (4) Reopen only if that steady figure for all
  writes together is over 3 times today's.
- **NEEDS OWNER: no.**

## Q7. The PROVISIONAL calls, one line each

Handoff doc, "Calls made by the agent":
1. Release stays 0.1.4 and takes everything built since; roaring engine outside its promise until measured:
   **ACCEPT**, with the order of Q2 (cut before S1).
2. Plan choices (no busy node cut out, rounds kept, blocks go on, the glue plan's order): **ACCEPT**, on the
   handoff's one line only; I did not re-derive them, and nothing since contradicts them.
3. Compressed store, the form, going on with kill rules 2 and 4 red: **ACCEPT**. Rule 2 is Q6. Rule 4 (a check
   at 1.4 to 2.3 ms on PostgreSQL) is not slower than today's rows on the same store and its statement count
   does not grow with size (DEC-45); **measure it again after TK-380 merges**, since a check is one statement
   there.
4. Bulk builder replaced `bulk_build` / `bulk_backfill` whole, tuple-by-tuple load as the reference: **ACCEPT**.
5. Golden `derived_arm_multiplicity.json` regenerated; TK-237, TK-273 closed; TK-352 not built: **ACCEPT**. READ
   commit `8b2c104`: all 21 differences are Lean values, every Python value unchanged, an independent checker
   regenerated the same bytes. That is the rule kept, not broken.
6. REPEATABLE READ for the roaring reads: **ACCEPT**, wording in Q4.

Cut-over plan, open calls:
- 4, TK-384 after S10: **ACCEPT, with a condition**: it must be in before M3 and before the breaking version is
  tagged, and its row's brief ("before the cut-over") gets a comment saying so.
- 5, node ids across versions documented, not seeded: **ACCEPT**. REASONED: a rebuild already renumbers every node
  within one version (READ `wt/rebuildspan` `docs/tk380-rebuild-span-2026-12-27.md` "The fault"), so a stored
  node id was never stable; seeding would protect one direction only. The upgrade note says to throw stored node
  ids away.
- 6, S2 as a second statement first, measured: **ACCEPT** (it is TK-390 as built, count pinned).
- 7, `_v2` suffix: **ACCEPT**. `zanzibar_graph_*` buys nothing.
- Small PostgreSQL benchmark cells optional (READ `docs/tk334-full-scale-benchmark-2026-12-25.md` line 14, 89):
  **ACCEPT for speed cells only**. Not optional: the `pg` gate leg, S11's PostgreSQL run, and the WAL figure of
  Q6 (3).

## Q8. TK-380: FOR SHARE on the store row after 3 discarded tries

- **DECISION: accept as the default; do not bound it now. File a follow-up for a lock-free form.**
- **Reason:** it delays writers, it never gives a wrong answer, and it is taken only when writers are already
  tearing the read three times running; the other choice is to refuse the read (59% refused at the highest
  write rate before the fix). A writer held for seconds is inside what a write already costs at that size (one
  group member on full Jira: 34 to 40 s).
- **Evidence:** READ `wt/rebuildspan` `docs/tk380-rebuild-span-2026-12-27.md` "The fix round" and its table
  (RUN there), `src/zanzibar/store/_store.py::Store.lookup` docstring;
  `wt/refsets` TK-389 doc for the 34 to 40 s. REASONED: the rest, the starvation point included (the doc itself
  says not run).
- **Do:** (1) userdocs: a userset lookup under steady writes can hold index writers for as long as it runs; an
  operator who wants a bound sets `lock_timeout` / `statement_timeout` on the reader's connection and gets
  `StaleLookupIds`. (2) A LATER task: where a second connection exists and the session holds no index write,
  make that read on a pinned snapshot (`store/source.py::snapshot_read`), which holds nobody off; the caller that
  wrote already holds the lock, so only that case needs it. Measure before choosing. (3) The same task runs the
  starvation case (many readers, one writer), which is only argued today. (4) A RISK entry until then.
- **NEEDS OWNER: no.**

## Q9. A second cloud environment and session

- **DECISION: leave as is.**
- **Reason:** what limits the work is order, not hands: S9 and S10 run alone, TK-384 and TK-388 share files with
  S1, and a second session would add merges and record contention. The one real cost of a single machine is
  noisy timings (every run above says "machine loaded").
- **Evidence:** READ plan §5 (the parallel line). REASONED otherwise.
- **Do:** nothing now. If M3's final figures need a quiet machine, that is one benchmark environment for some
  hours, not a second session, and since it costs money it goes to the owner THEN.
- **NEEDS OWNER: no (yes only if that request is ever made).**

## Found while reading (not asked; REASONED, not run)

`src/zanzibar/graphindex/invariants.py::_read_one_state` sets the level with
`session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})`. The comment inside
`store/source.py::snapshot_read` says why that form was avoided there: it sets the pooled driver connection, and
an interrupt before SQLAlchemy notes the undo would leave the next user of that connection at REPEATABLE READ,
"a stale ALLOW". If that argument is right it applies to `_read_one_state` too (the `full` tier only). File a
task: check it with an interrupt planted between, and if it holds, give `_read_one_state` the
`SET TRANSACTION` form. Not a blocker for 0.1.4: `full` is not the recommended production tier.

