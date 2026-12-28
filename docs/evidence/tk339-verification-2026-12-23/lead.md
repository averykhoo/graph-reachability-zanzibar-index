FROZEN 2026-12-28: a copy of an agent report of 2026-12-23; see README.md.
# TK-339 lead notes and build brief (2026-12-23)

Work in the worktree `.scratch/wt-tk339` (detached at 32e78e0). NEVER put a mutant in the main tree: other
agents run tests there. The lead copies finished files over and commits.

## Design rulings (they override the plan where they differ)

R1. **Bulk signal: no edit to `bulk_build`.** It is content-pinned, and it uses `session.execute(insert(Edge), ...)`.
    Instead the guard listens to the Session event `do_orm_execute` and sets `verify_all` for any
    insert/update/delete statement whose table is `Edge.__table__`. That needs no self-report from the writer, and
    covers every Core write, not just bulk_build. Installed once per guard and only when the level is `full` or above
    (at install, or in `raise_to`), so the production `residue` tier pays nothing per query. An UPDATE counts.
    There is then no `note_bulk_write` function; that half of S12 becomes "listener removed".
R2. **The plan's completeness rule (3.3) is wrong for rolled-back delete+reinsert or insert+delete.** Pair present, deleted and
    re-inserted inside a rolled-back savepoint: both kinds recorded, row exists, its outbox rows rolled back, so
    "recorded as inserted and exists now" fails a healthy commit. Same for insert+delete then rollback (absent,
    "deleted" recorded). Use a NET rule: `touched: dict[(s, o), bool]` stores whether the row was present at the
    FIRST recorded event since the last root commit (`setdefault`; deleted -> True, new -> False; process
    `sess.deleted` before `sess.new`). A flip is owed a row iff `was_present != present now`.
    Pin both rolled-back shapes in T8, on savepoint and root rollback, and sabotage with the plan's rule.
R3. `verify_all` worklist = every closure row PLUS every pair (a, c) with a direct edge a -> b and a closure row
    b -> c. By induction that also catches a MISSING row; closure rows alone would only find ghosts.
R4. `touched` and `verify_all` are emptied only on a ROOT commit, beside `i14_entities`. The savepoint-release
    `before_commit` still verifies.
R5. Completeness clause: only when `schema_info` has `derived_families` (no new property; TK-238 may add one), and
    not under `verify_all`. BFS/closure comparison comes first, then the clause. Message prefix
    `delta-scoped: closure flip not in the outbox`.
R6. Signature: `verify_outbox_deltas(session, store_id, after_id=0, *, touched=None, verify_all=False,
    require_rows=False)`. Early return only when all worklists are empty. Existing messages unchanged. Keep one BFS
    per pair (TK-234 is out of scope); keep `bfs_reaches` semantics.
R7. Not recorded: an ORM UPDATE of an Edge (`sess.dirty`): not a flip. Say so in the docstring as a limit.

## Coordinator update (mid-run)
TK-330 landed as c0d16e7. In the commit(s) adding tests: raise MIN_TESTS_ALL (was 4837) in formal/verify.sh to the live collected
count, run `python -m formal.conformance.doc_counts --generate`, then `bash formal/verify.sh records`. No other edit to
verify.sh, doc_counts.py, gate-runbook.md. Leave tests/test_tk330_nested_pytest_config.py out of my commits. Lead does this
in the main tree at commit time; the builder does not.
A committed b11c4e1 (records PASSED, 202 passed in 15 modules). B: builder running sabotage sweep.
## Fix round after verify-b (FAIL), .scratch/tk339/fix1.py
F1 touched cleared at ROOT transaction end (commit, rollback, close): fixes sticky alarm C. F2 clause also under verify_all (revises R5).
F3 listener unwraps aliases; other escapes documented. F4 cases A and B documented, not fixed. F5 omitted-row limit documented.
F6 tests kill W5 (store filter), W7/W8 (partial outbox loss).
B committed ca6c8c5; worktrees removed
