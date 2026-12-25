. /tmp/claude-0/s/625499367457/scratchpad/notes/recheck1-glue2/env.sh
$PY $N/nest.py 6220 6460 > $N/nest2.log 2>&1; echo nest2 rc=$? >> $N/queue4.txt
export TESTS="test_tk349_set_evaluation.py test_reg14_residue_gc_elision.py test_tk349_dead_node_barrier.py test_tk349_named_scopes.py"
$PY $N/sab.py > $N/sab.log 2>&1; echo sab rc=$? >> $N/queue4.txt
