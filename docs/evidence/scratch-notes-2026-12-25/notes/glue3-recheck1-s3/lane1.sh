. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-recheck1-s3/env.sh; Q=$N/lane1.txt
t(){ l=$1; shift; $PY -m pytest -c pytest.ini "$@" -q -p no:cacheprovider --tb=short > $N/q_$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/q_$l.log)" >> $Q; }
t new tests/test_tk349_savepoints.py tests/test_tk349_edge_batch_guards.py tests/test_tk349_edge_batches.py
for k in 0 1 2 3 4 5; do t tests$k $(ls tests/test_*.py | awk "NR%6==$k"); done
for s in 5150 271828; do t hyp$s tests/test_hypothesis.py tests/test_lookup_hypothesis.py tests/test_wildcard_property.py --hypothesis-seed=$s; done
$PY -m formal.conformance.claim_rot --check > $N/claimrot.log 2>&1; echo "claimrot rc=$? $(tail -1 $N/claimrot.log)" >> $Q
for k in 0 1 2; do t conf$k $(ls formal/conformance/test_*.py | awk "NR%3==$k"); done
echo done >> $Q
