FROZEN 2026-12-28: a copy of an agent report of 2026-12-23; see README.md.
# TK-339 part B, second verification
start hash invariants 42a3e454293e, tests 0e1e4ae8cb2b, CHANGELOG 910e59252e46; HEAD 6b3d2f1; probes/logs in vb2/
AST diff vs HEAD: only verify_outbox_deltas, ParanoiaGuard, install_paranoia changed (check_invariants, _check_outbox_sanity identical).
p2: A, A2, B alarm; B2, C (x3 + write), C2, D ok. p4: control / rolled-back Core / other-store all caught; Store/rebuild/build 4x ok.
p1 fuzz 20 seeds x3: 1361 writes, 269 commits, 148 root rollbacks, 42 savepoint rollbacks, 0 ALARM.
p5 (new): Core delete + raw ORM reinsert of the SAME pair = healthy store, commit REFUSED ("not in the outbox"); first version skipped the clause there, so NEW and undocumented.
p5: raise mid-transaction (with/without Core, removes across the raise, rollback) ok. after_transaction_end parent=None only at the real root end; flush/savepoint/failed flush all parent!=None; refused commit retried 3x refuses 3x with touched kept.
p6: residue guard, rebuild_index, raise to full, any write: REFUSED "outbox claims ADDED ... BFS False", every later commit too. Same output on main (HEAD): PRE-EXISTING (a residue guard never advances wm), not from this change.
p5 case 6: prune_outbox inside the writing txn with ONE unreported-new row commits ok (the head row is kept); two rows: refused.
sab2 sweep (logs3): all 17 counts and names identical to sab2.out and the docstring; restored.
Mine (sab3.out): verify_all_dropped_on_rollback 44 passed SURVIVES (p7: product catches a residue ghost after raise+rollback, mutant COMMITS it); new_before_deleted 44 passed; touched_kept_under_verify_all 44 passed.
Clean run, 9 modules one process: 114 passed in 102.29s, rc=0.
Restored: invariants 42a3e454293e, tests 0e1e4ae8cb2b, CHANGELOG 910e59252e46; git diff identical to the start.

# Verdict
FAIL, small: no code defect found in the guard; two false claims and one unpinned rule.
REQUIRED
R1 ParanoiaGuard docstring, "Two uses make the outbox comparison meaningless and can fail a healthy commit": there are at least two more. (a) a pair deleted by a Core statement and re-inserted by a raw ORM add in one transaction (new in this revision, boolean schema); (b) raising a residue guard to full after rebuild_index ran under it (pre-existing, public API only, sticky). List them, or stop giving a count. The __init__ comment "rows above it in before_commit are exactly this transaction's flips" is likewise false for a guard raised from residue, whose wm stays at install time.
R2 CHANGELOG, "calling prune_outbox inside the transaction that wrote the rows therefore fails the commit": false when only the head row is new (it is kept). Say "can fail the commit" / "when it deletes a row that transaction wrote".
R3 Add a test that verify_all survives a rollback (residue ghost committed, raise to full, a flushed write so a transaction is open, rollback, write, commit must fail with "closure row disagrees"); the weakening "verify_all = False in after_transaction_end" passes all 44 tests today and commits the ghost. Record it in the sabotage list.
SUGGESTIONS
S1 separate task for R1(b): the residue-to-full raise with a stale wm is a real false alarm.
S2 the "deleted first" order in _record_edge_flips and "touched cleared on rollback also when verify_all is set" are unpinned.
S3 add bulk_update_mappings to the NOT seen list (unverified).
