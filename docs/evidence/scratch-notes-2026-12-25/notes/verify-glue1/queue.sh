. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue1/env.sh
t(){ l=$1; shift; $PY -m pytest -c pytest.ini "$@" -q -p no:cacheprovider > $N/q_$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/q_$l.log)" >> $N/queue.txt; }
cd tests; T(){ ls "$@" | sed 's#^#tests/#'; }
A=$(T test_tk312*.py test_outbox*.py test_matrix.py test_parity_engine.py test_residue_ref_index.py test_stored_cache_scope.py test_reg1*.py test_reg_tk*.py test_tk118*.py test_tk139*.py test_tk154*.py test_tk155*.py test_tk156*.py test_tk3_*.py test_tk79*.py test_invariants*.py)
B=$(T test_lookup*.py test_bulk_build.py test_wildcard*.py test_tk228*.py test_tk318*.py test_tk127*.py test_tk157*.py test_bitmap*.py test_boolean_compile.py test_oracle_boolean.py)
C=$(T test_connectedstore*.py test_tk320*.py test_tk321*.py)
H=$(T test_hypothesis.py); cd ..
t A $A; t C $C; t B $B; t H0 $H; t H1 $H --hypothesis-seed=7717; t H2 $H --hypothesis-seed=90210
t conf1 $(ls formal/conformance/test_*.py | sed -n '1~3p'); t conf2 $(ls formal/conformance/test_*.py | sed -n '2~3p'); t conf3 $(ls formal/conformance/test_*.py | sed -n '3~3p')
echo done >> $N/queue.txt
