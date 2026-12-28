FROZEN 2026-12-28: a copy of an agent report of 2026-12-23; see README.md.
# TK-339 part B, independent verification
Baseline invariants.py sha256 02f1ae43cf6a...; probes and logs in .scratch/tk339/vb/
Fuzz p1_fuzz.py 60 seeds x 3 schemas, two guarded stores, one session: 4167 writes, 730 commits, 411 root rollbacks, 124 savepoint rollbacks, 0 ALARM (p1c.log). Power check: same fuzz on W5 / W1 mutants alarms 13 / 8 times in 6 seeds.
Store sync+catch_up+rebuild_index+build_index, bulk and incremental, pure and boolean: ok (p4.log).
verify_all vs brute force, 40000 random digraphs: 27295 corrupt all caught, 12705 healthy all pass (p3.log).
Listener escapes that COMMIT a ghost/missing row: session.connection(), text(), bulk_save_objects, bulk_insert_mappings, update(aliased(Edge)), delete(table.alias()), ORM UPDATE of an endpoint. None used on Edge in src/ (grep).
Omitted downstream closure (batch writer given []): add and remove COMMIT, touched holds only the direct pair.
verify_all switches require_rows off: Core write rolled back first, or Core write to another store -> an unreported boolean flip COMMITS (control caught).
Sabotage (sab.out): s5 8/29, s7 1/36, s12b 6/31, kind 4/33, cro 1/36, all as quoted, same names. Mine: W1 last-event-wins 4 failed; W5 no store filter, W7 touched only when no rows, W8 clause only when no rows: 37 passed (SURVIVE).
AST diff vs HEAD: only verify_outbox_deltas, ParanoiaGuard, install_paranoia changed. Restored: invariants.py 02f1ae43cf6a, main tree clean.
# Verdict: FAIL pending small fixes (sticky false alarm C; false doc claims; three surviving weakenings). No product bug.
