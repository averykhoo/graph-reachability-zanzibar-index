. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue2/env.sh
t(){ l=$1; shift; $PY -m pytest -c pytest.ini "$@" -q -p no:cacheprovider > $N/q_$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/q_$l.log)" >> $N/queue.txt; }
for k in 1 2 3; do t zconf$k $(ls formal/conformance/test_*.py | sed -n "$k~3p"); done; echo done4 >> $N/queue.txt
