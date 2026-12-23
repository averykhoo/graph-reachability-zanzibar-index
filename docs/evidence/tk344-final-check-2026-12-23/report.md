> **FROZEN.** The independent checker's report on three states of the 0.1.4 candidate, copied 2026-12-23; the last section is `b829472`.

# TK-344 independent check of fb561d1
## 1 build: OK
wheel/sdist from fb561d1; wheel-from-sdist byte-identical to wheel; vs 0.1.3 only +_autoflush.py +setengine/write_journal.py; no bitmapengine; twine --strict PASSED; LICENSE, py.typed, METADATA right. (sdist's pyproject.toml/MANIFEST.in comments name the prototype: trivia.)
## 2 stranger: README quickstart verbatim OK; first hour OK; warning readable, silencing works
## 3 upgrade (own seeds, 360 SQLite + 240 PG stores): before 149 bad stores (ALLOW and DENY), after the literal code block 0; rows always right.
- FINDING: "a store only ever written with it on is fine" is FALSE as a reader takes it: tuples written on default session, only the worker's catch_up() session has autoflush off -> 0.1.3 index wrong (51/100 'workeroff' stores, 67 ALLOW). Also build_index(bulk=False) alone. reports/tk344-verify-repros/worker.py
- FINDING: "A Store handles this itself and is not affected" FALSE on 0.1.3. PG restarted during the commit of a block: add_tuple raises, its refresh_evaluator() raises too, retry returns a token but stores nothing, reopened bob=ALLOW (0.1.4: denied). Same with KeyboardInterrupt/SystemExit in the write + session.rollback() + retry. reports/tk344-verify-repros/failover.py, ac.py
- FINDING: "changes nothing if it fails" FALSE on an AUTOCOMMIT engine (0.1.3 Store accepts one on PG; note says "as your application opens it"): rebuild_index deletes everything, then ProgrammingError named cursor; index left EMPTY, everyone denied. rebuild_index lacks the WriteLockUnsafe check. Recoverable by a rerun on a normal engine.
- rollback on failure, commits by itself, live refresh(), correct index unharmed: OK SQLite+PG
## 5 test: red without pyproject exclude (2 failed); GREEN without MANIFEST prune alone (redundant lock, declared in docstring; artifacts stay clean)
- lost-write recovery followed literally (120 stores x SQLite, PG): 152 wrong ALLOW/370 DENY -> 0. Both bugs reproduced on 0.1.0, 0.1.1, 0.1.2 too.
## 4 changelog claims run: all as written (refusals, cyclic tuple, autocommit, STRICT_SCOPE, check_many, own-row flush, retry after rollback/savepoint/close, 342 identical SQL statements). Differential pending.
Differential 0.1.3 vs 0.1.4, 3,448 cases (47 fixtures x4, 3,260 generated): no schema a 0.1.3 Store accepted is refused; 0 differences in writes, check, lookup, lookup_reverse, expand. SetEngine: every newly refused schema was refused by the 0.1.3 Store (UnsupportedByGraphIndex, a few CyclicDerivedDependency); answer differences only after the documented plain-cycle refusal.
Not checked: full/fixpoint paranoia + prune claim, differential on PG, 0.0.x, docs site build, full test suite.
VERDICT: FAIL on the upgrade note text (3 false reassurances); code, artifacts, answers fine.

# Re-check of 4f67f1d
- 5 build/contents/twine/quickstart: OK (wheel == wheel-from-sdist by content)
- 2 autocommit: 8 ways on SQLite, 7 on PG x rebuild/build/adopt x bulk T/F: WriteLockUnsafe x6 each, row counts unchanged. 13 SQLite / 11 PG legitimate session kinds: same outcome as 0.1.3.
- BLOCKING: Ctrl-C (or SystemExit/timeout) inside a sync Store write or worker catch_up, caller does NOT roll back, next Store call succeeds and COMMITS the half-updated index. 0.1.3 AND 0.1.4: tuple stored, lag 0, set engine denies, index ALLOWS the blocked user, after reopening too. Happens with the retry, any other write, or the next catch_up. 150 real signals on 0.1.4: 11 silent. Note tells this reader he is unaffected ("and you then rolled the session back") and that 0.1.4 is fixed. rebuild_index repairs. norollback.py nr2.py sigint.py ctrlc.py
- Note gap: 0.1.3 Store recovery can fail for other reasons than an unreachable db: exhausted pool (sqlalchemy TimeoutError) after an ordinary failed commit -> retry lost. pooltmo.py
- Group-1 list accurate (9 histories x40, both dbs), alt index id repaired by the note. Sabotage: refusal removed 12 red, adopt 6 red, both dbs.
- 3 outer-transaction limit: text true, remedy works (refresh / new object; TupleSource needs refresh_evaluator, not named). Incomplete: such a retry was lost on 0.1.x Stores too, contradicting "a Store, in two cases only that we know of".
- 4 paranoia full/fixpoint: lost closure row, bad bulk build and own-row prune caught on 0.1.4; off/residue unchanged. SQL: same statement sequence as 0.1.3, both dbs (only IN-list order varies, as 0.1.3 vs itself).
Not checked: 0.0.x, docs site build, full suite, async libs, psycopg3.
VERDICT 4f67f1d: FAIL (interrupted write without rollback).

# Re-check of b829472 (TK-347)

Scripts: `tk344-verify-repros/` (hs, inj, hc, sg, edge, ordf, tsnorb, tsup, stuck, diff, tm, gaps, sab).

## Verdict: FAIL for release (upgrade note only; the code fix holds)

**B1, blocking: false all-clear in Upgrading group 3.** It names only "a `Store` write, a `catch_up()` worker, or a build",
and the section opens "If you are in none, you only need to upgrade". On 0.1.3 a `TupleSource.add` cut off by an interrupt,
NOT rolled back, same session then committed: the `RelationTuple` row lands without its `TupleLog` row. Blocked bob stays
ALLOWED by the index, lag 0, set engine denies. 33 of 312 cut points (`tsnorb.py`: 12/93 commit only, 9/93 retry, 12/93 other
write). `tsup.py old|new`: after upgrading to 0.1.4 bob is still allowed; writing the block again changes nothing (already
stored); only `rebuild_index` repairs. Group 2 covers `TupleSource` only for a rollback. Fix: name `TupleSource` (and
hand-driven `DeltaProcessor`/graph classes) in group 3 with "rebuild". Same text in userdocs/reference/changelog.md.

**N1, not blocking: a mark `rollback()` does not clear.** `_interrupt.py::run_owned`, an interrupt between
`_put(session, mark)` and `try:` (or on entry to `_end` after success) leaves the mark `owned`, not `broken`, so `standing()`
keeps it and it moves to every new transaction. The caller's own commits on that session are refused for good, although nothing
is half done and the message says "Call session.rollback()"; only a later Store write/`settle` on that session or a new session
clears it (`stuck.py`, 4 of 4). `run_marked` has the same gap, but refuses one commit only. Loud; a window of a few bytecodes;
0 of 810 real interrupts hit it. Fix: put the mark inside the `try`, and end it in a `finally`-safe way.

**N2, not blocking:** after an interrupt in `rebuild_index`/`build_index` that makes `abandon` fall back to `close()`, ANOTHER
Store on that session raises InvalidRequestError/DetachedInstanceError on every call, `refresh()` does not help; a new Store does.
SQLAlchemy can also refuse `close()` (IllegalStateChangeError), so "close() works from every state" is not true. Both loud.

## Checked
- hs.py (own harness, sys.monitoring, interrupt at a random line of zanzibar + SQLAlchemy; 5 exception types, second and third
  interrupt, shared session, autoflush/expire_on_commit off, paranoia full): 1,191 SQLite + 1,538 PostgreSQL trials: 0 silent
  wrong answers, 0 partial writes; 14 stayed loud (N1, N2). Same harness on 0.1.3: 21 bad of 295.
- Caller-owned transactions, own rows, savepoints (hc.py): 1,053 PostgreSQL trials, 1 bad (N1). SQLite run stopped early on a
  lock error of the harness, no result.
- Real interrupts: 330 SIGALRM and 330 PyThreadState_SetAsyncExc on PostgreSQL plus 150 SIGALRM in catch_up: 0 wrong
  (first run: 2 flagged, one a NameError of mine, one a loud SetEngineStateLost on direct `st.source.check`).
- Just before / after COMMIT: 168 cases on each database, 0 bad. Interrupt from a generator given to check_many: fine.
- Ordinary failures (refusal, busy, IntegrityError, failed commit, lost connection, fan-out cap): no mark left, same outcome as
  0.1.3, 32 paths on each database.
- Differential with 0.1.3: 400 random stores SQLite, 60 PostgreSQL: identical. SQL text identical with 02489e0 on both.
- Time against 02489e0: within noise on a busy machine (add -2%, check 0%, catch_up +3% CPU on PostgreSQL).
- Declared gap Connection commit: true and stated. SQLite lock: stated.
- Wheel/sdist: same bytes from tree and sdist, no bitmapengine, py.typed, licence, twine strict, quickstart: OK.
- test_tk347 on b829472: 47 passed.

# bfe502e: Upgrading group 3 wording. PASS for release

- src, pyproject.toml, MANIFEST.in unchanged since b829472. B1 closed in both files: every reader checked is told a step that
  repairs. "Only repair" true: write again changes nothing; remove + add raises InvariantViolation (`rd.py`). An interrupted
  TupleSource REMOVAL also needs the rebuild (stated), though "the tuple is stored" describes an add only.
- Nits: userdocs has no "load your tuples into a new one" for a hand-driven index (CHANGELOG has). A SetEngine-only user who
  follows "rebuild" gets a clear ValueError (no index); nothing is wrong there (0 of 142 cuts).
- **N3, new, not blocking, should be stated:** SQLite with the default driver, a savepoint as the FIRST statement of the
  transaction, interrupt caught inside it: releasing the savepoint commits. `session.commit()` then raises InterruptedWrite,
  the user rolls back as told, but the half is already stored: tuple without log row, blocked bob ALLOWED, lag 0, writing again
  changes nothing; rebuild repairs (`spsrc.py`, `sp.py`). Same on 0.1.3 (no regression). PostgreSQL fine. So
  "never committed half done", "Nothing of it is stored" and `_before_commit`'s "a savepoint release commits nothing" are not true there.
  hc.py SQLite: 8,388 trials; a rerun of the same seeds flagged 48: 36 the SQLite "database is locked" lock, 4 N1, 8 this one.
- Sabotage, 47 tests: red for abandon off, before_commit off, no _reread, _check_whole off, missed_the_end off, hidden interrupt
  off, close fallback off, tail flag off, own-pending check off. Green (not covered): another object's mark not settled in
  Store._settle; `complete` starting True for an owned mark. Last one: gc.collect removed | 2 failed in 486.35s (0:08:06) | ['test_every_boundary_with_every_follow_up']
- N1, N2 (TK-348) need not block: loud, nothing wrong stored, a new session/Store clears them.
