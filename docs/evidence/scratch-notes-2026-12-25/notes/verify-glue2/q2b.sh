. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue2/env.sh
t(){ l=$1; shift; $PY -m pytest -c pytest.ini "$@" -q -p no:cacheprovider > $N/q_$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/q_$l.log)" >> $N/queue.txt; }
cd tests
A=$(ls test_tk349*.py test_processor.py test_cascade*.py test_tk312*.py test_outbox*.py test_matrix.py test_parity_engine.py test_residue_ref_index.py test_stored_cache_scope.py test_reg*.py test_tk118*.py test_tk139*.py test_tk154*.py test_tk155*.py test_tk79*.py test_tk347*.py test_tk342*.py test_backfill_enumeration.py test_invariants*.py test_i14*.py test_tk3_*.py | sed 's#^#tests/#')
C=$(ls test_connectedstore*.py test_tk321*.py test_tk311*.py test_tk345*.py test_tk341*.py test_tk339*.py test_blind*.py test_claim_rot_gate.py test_tk169*.py | sed 's#^#tests/#')
B=$(ls test_lookup*.py test_bulk_build.py test_wildcard*.py test_boolean_compile.py test_scenarios.py test_irrelevant*.py | sed 's#^#tests/#')
cd ..
t A2 $A; t C2 $C
t conf1 $(ls formal/conformance/test_*.py | sed -n '1~3p'); t conf2 $(ls formal/conformance/test_*.py | sed -n '2~3p'); t conf3 $(ls formal/conformance/test_*.py | sed -n '3~3p')
t B2 $B
echo done >> $N/queue.txt
