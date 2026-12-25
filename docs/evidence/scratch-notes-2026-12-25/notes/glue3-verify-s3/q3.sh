. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-verify-s3/env.sh
U=postgresql+psycopg2://postgres@127.0.0.1:55936
DSN=$U/tri $PY $N/conc.py 10 40 > $N/conc.log 2>&1; echo "conc rc=$? $(tail -1 $N/conc.log)" >> $N/queue3.txt
/usr/lib/postgresql/16/bin/createdb -h 127.0.0.1 -p 55936 -U postgres d3 
for c in new one; do DSN=$U/d3 PYTHONHASHSEED=0 $PY $N/dump.py $c 200 222 $N/dp_$c.jsonl >> $N/diffpg.log 2>&1; done; $PY $N/cmp.py $N/dp_new.jsonl $N/dp_one.jsonl >> $N/diffpg.log 2>&1; echo "diffpg $(tail -4 $N/diffpg.log)" >> $N/queue3.txt
ZANZIBAR_TEST_DSN=$U/tri $PY $N/big.py 1300 330 > $N/bigpg.log 2>&1; echo "bigpg rc=$? $(tail -1 $N/bigpg.log)" >> $N/queue3.txt
$PY $N/big.py 2000 330 > $N/big.log 2>&1; echo "big rc=$? $(tail -1 $N/big.log)" >> $N/queue3.txt
export ZANZIBAR_PG_REQUIRED=1 ZANZIBAR_TEST_DSN=$U/zanzibar_test; $PY -m pytest -c pytest.ini $($PY scripts/pg_leg.py --modules) -q -p no:cacheprovider --tb=short > $N/pgleg.log 2>&1; echo "pgleg rc=$? $(tail -1 $N/pgleg.log)" >> $N/queue3.txt
unset ZANZIBAR_PG_REQUIRED ZANZIBAR_TEST_DSN
for k in 0 1 2; do t conf$k $(ls formal/conformance/test_*.py | awk "NR%3==$k"); done
echo q3done >> $N/queue3.txt
