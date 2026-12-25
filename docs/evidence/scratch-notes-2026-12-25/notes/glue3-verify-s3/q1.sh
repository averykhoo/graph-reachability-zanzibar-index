. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-verify-s3/env.sh
t batches tests/test_tk349_edge_batches.py
for k in 0 1 2 3 4 5; do t tests$k $(ls tests/test_*.py | awk "NR%6==$k"); done
for s in 31337 90210; do t hyp$s tests/test_hypothesis.py tests/test_lookup_hypothesis.py tests/test_wildcard_property.py --hypothesis-seed=$s; done
$PY -m formal.conformance.claim_rot --check > $N/claimrot.log 2>&1; echo "claimrot rc=$? $(tail -1 $N/claimrot.log)" >> $N/queue.txt
echo q1done >> $N/queue.txt
