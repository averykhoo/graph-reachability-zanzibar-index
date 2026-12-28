# TK-340: reproduction of the refusals after a residue-to-full raise

FROZEN 2026-12-28: copied out of the ignored scratch folder, never edited.

Provenance: `.scratch/tk339/vb2/` and `.scratch/tk339/verify-b2.md`, 2026-12-23, run by the second verifier of
TK-339 (an agent). Its claims below are as it reported them; not rerun at copy time (UNVERIFIED here).

* `p6_head.py`: the short repro. `Store(paranoia='residue')`, writes, `rebuild_index`, raise to `full`, write.
* `p5_new.py`: wider probe; its case 8 (the last loop) is the matrix over `bulk` and paranoia level.
  It imports helpers from `tests/test_tk339_paranoia_worklist.py`.

The `p6` paragraph of the report, verbatim:

> p6: residue guard, rebuild_index, raise to full, any write: REFUSED "outbox claims ADDED ... BFS False", every later commit too. Same output on main (HEAD): PRE-EXISTING (a residue guard never advances wm), not from this change.

The third verifier reran `p6_head.py` and saw it refused too (`../tk339-verification-2026-12-23/verify-b3.md`).

From the run log of `p5_new.py` case 8: with `rebuild ... bulk=True|False` at `residue`, the raise is ok, then
`8 a write after raise -> InvariantViolation store='a' [pre-commit] delta-scoped: outbox claims ADDED for
(1 -> 3) but BFS reachability is False`, and the rebuild and write after it are refused the same way. At `full`
every step is ok.

## On the newer tree (2026-12-28, tree `ce72a8a`, SQLite)

* `p6_head.py` prints `ok`, and so does a copy of it with `rebuild_index(..., bulk=False)`: the refusal it showed
  did not happen.
* READ in `src/zanzibar/graphindex/invariants.py::verify_outbox_deltas`: a build in one step writes a `SNAPSHOT`
  outbox row, the claims below it are void and every pair is checked. `ParanoiaGuard`'s docstring no longer
  lists raising after `rebuild_index` among the uses that fail a healthy commit.
* `p5_new.py` no longer runs: it stubs `ReachabilityIndex._flush_outbox`, which is gone.
* TK-340 is still open; no test was looked for that pins the case.

Run: from the repo root, `<repo python> docs/evidence/tk340-raise-repro-2026-12-23/p6_head.py` with `src` and the
root on `PYTHONPATH`.

Files are copied as they were, apart from line endings (LF). The scripts were not fixed or rerun;
hard-coded paths (`.scratch/...`, absolute repo paths) may be stale.
