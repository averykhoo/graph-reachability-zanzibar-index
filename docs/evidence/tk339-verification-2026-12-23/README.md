# TK-339: build and verification reports, and two fuzzers

FROZEN 2026-12-28: copied out of the ignored scratch folder, never edited.

Provenance: `.scratch/tk339/`, 2026-12-23. `lead.md` (brief and rulings), `builder.md`, and four independent
verifier reports `verify-a.md` (part A), `verify-b.md`, `verify-b2.md`, `verify-b3.md` (part B), all written by
agents; their claims are theirs (not rerun at copy time). They describe the tree of that day. In each of the
six reports only the first line (the FROZEN banner) was added. TK-339 is closed.

* `p1_fuzz.py`: false-alarm fuzz over public operations (`vb/` and `vb2/` copies had the same hash; one kept).
* `p3_miss.py`: miss check against brute force, emission stubbed. Imports `tests/test_tk339_paranoia_worklist.py`.

## Two weakenings that survived all 44 tests (`verify-b2.md`, its S2)

* `new_before_deleted`: record `sess.new` before `sess.deleted` in `ParanoiaGuard._record_edge_flips`.
  Still survives that file and `tests/test_outbox.py` on 2026-12-28, tree `ce72a8a` (`46 passed`, as
  unmutated; in-memory mutant).
* `touched_kept_under_verify_all`: do not clear `touched` at a root rollback while `verify_all` is set.
  Pinned since: a test added after that report
  (`test_a_raise_still_owes_its_check_after_a_rollback`) asserts `guard.touched == {} and guard.verify_all`,
  and the same in-memory mutant turns that assert red on 2026-12-28, tree `ce72a8a` (`1 failed, 45 passed`).

A third survivor of that report (`verify_all` dropped on rollback) got a test the same day.

Run a script with the repo interpreter from the repo root, `src` and the root on `PYTHONPATH`; read its head for
arguments.

Files are copied as they were, apart from line endings (LF). The scripts were not fixed or rerun;
hard-coded paths (`.scratch/...`, absolute repo paths) may be stale.
