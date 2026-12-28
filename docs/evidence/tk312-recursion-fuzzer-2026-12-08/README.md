# TK-312: random-operation fuzzer for derived-userset recursion

FROZEN 2026-12-28: copied out of the ignored scratch folder, never edited.

Provenance: `.scratch/2026-12-08b/v1probe/probe_rec.py`, 2026-12-08, written and run by a TK-312 verifier (an
agent). Results and schema shapes are in `docs/tk-312-verify-2026-12-08.md`. Not rerun at copy time (UNVERIFIED
here); only one shape was lifted into `tests/test_tk312_scc_cascade.py`.

Run from the repo root with `src` and the root on `PYTHONPATH`:
`<repo python> docs/evidence/tk312-recursion-fuzzer-2026-12-08/probe_rec.py <grp|grpstar|mixed|inner> <seed> <n-seeds> <n-ops>`.
`PROBE_SAB=noclear` is its red control.

Files are copied as they were, apart from line endings (LF). The scripts were not fixed or rerun;
hard-coded paths (`.scratch/...`, absolute repo paths) may be stale.
