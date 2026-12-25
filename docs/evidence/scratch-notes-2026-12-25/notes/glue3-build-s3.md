# glue3-build-s3 (TK-349 step 3a build), wtglue3, start 229a5d9, PG port 55931
- scope: 3a only (sec 11: 3a, then step 4, then 3b). Fan-out cap: per edge (sec 11 corrects sec 6 and the task text's "total").
- 3a adds committed; next: removals (_remove side, _clear_derived_key, dead rows by IN, _keys_referencing join), then sabotages, benches, CORRESPONDENCE

2026-12-25, later: removals committed c729b8a, evidence and plan 61410c6. Sabotages 37/37 red (sab.py, sab-lite.out, sab2.out).
Suite (SQLite, 6 parts) in glue3s3-run: parts 0-3 done (part 0: claim-rot pin and stored_cache_scope spy, both fixed). late.sh = PG leg, other seeds, conformance.
Found, not fixed: PG node delete scans zanzibar_edge (no index led by subject_id / object_id).
All done: head 13ac403; tests/ all parts, PG leg 1019+4 skipped, seeds 303/404, conformance 658+633 green. PG stopped and deleted, clones deleted.
