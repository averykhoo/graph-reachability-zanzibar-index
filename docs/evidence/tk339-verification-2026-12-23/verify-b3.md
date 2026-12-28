FROZEN 2026-12-28: a copy of an agent report of 2026-12-23; see README.md.
# TK-339 part B, third verification (R1-R3 only)
Checked: invariants bdeb54b7e80c, CHANGELOG 6d5f58f6dc21, tests 4670c31f1f38.
- Code (vb3_ast.py, docstrings masked, vb2/invariants.keep = 42a3e454293e vs now): only `Any` import and `table: Any`. Text diff: the rest is the ParanoiaGuard docstring and the wm comment.
- Sabotage (vb3_sab.out, logs5): verify_all_dropped_on_rollback 1 failed/44 passed, new test alone; touched_kept_past_rollback 3/42; s5 8/37. Restored, bdeb54b7e80c.
- Clean run (vb3_clean.log): 45 passed, rc=0.
- Probe (vb3_probe.py): bulk_insert_mappings, bulk_update_mappings, bulk_save_objects all unseen, as documented. Core delete + ORM re-add: 0 rows above wm, touched {(1,2): False}, commit refused. p6_head.py: residue raise after rebuild_index refused, as documented.
- CHANGELOG sentence true (b2 p5 case 6: 1 new row ok, 2 new rows refused; not re-run here).
- Sabotage list: 17 entries, all counts and names equal sab4.out. sab4.out has an 18th run, touched_cleared_by_savepoint_end (26 failed, 19 passed), that the docstring omits.
- git diff before = after (vb3_start.diff, vb3_end.diff).

# Verdict
FAIL, wording only: R2, R3 and the code pass. R1 has one false clause.
REQUIRED
F1 ParanoiaGuard docstring: "because the outbox range is not then this transaction's flips" is false for the third use (Core delete + raw ORM re-add). There the range is right (empty, net flip nil); the wrong part is `touched`, which missed the Core delete and says was_present=False. Replace the opening
  "Known uses that can fail a HEALTHY commit, because the outbox range is not then this transaction's flips:"
with
  "Known uses that can fail a HEALTHY commit, because the outbox range or ``touched`` is not then this transaction's flips:"
Docstring only; no re-verification needed beyond an AST-equal check.
SUGGESTIONS
S1 add to the sabotage list: ``touched`` emptied by a savepoint end too: ``26 failed, 19 passed in 8.36s``.
S2 (REASONED, not probed) the wm comment's "are this transaction's flips" also omits rows another session committed since this session's last commit; the old text had the same gap.
