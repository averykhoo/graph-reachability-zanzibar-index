. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue1/env.sh
$PY $N/harness2.py txn 1000 1050 > $N/h_txn2.log 2>&1
$PY $N/harness2.py txn 2000 2040 limit=2 > $N/h_txn_lim.log 2>&1
$PY $N/harness2.py async 3000 3040 > $N/h_async.log 2>&1
for s in fan_out_the_first_row_only drop_one_name_of_a_residue_difference ignore_the_residue_bumps treat_a_star_as_a_person hand_on_the_userset_instead_of_its_member; do $PY $N/harness2.py txn 1000 1030 sab=$s maxbad=1 2>&1 | cut -c1-260 | grep -E "FAIL|BAD" > $N/h_sab_$s.log; done
echo done > $N/hq.done
