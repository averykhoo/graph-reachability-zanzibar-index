S=/tmp/claude-0/s/625499367457/scratchpad; N=$S/notes/glue3-verify-s3; W=$S/glue3v; PY="nice $S/v313/bin/python"; cd $W; export PYTHONPATH=$W:$W/src:$N
t(){ l=$1; shift; $PY -m pytest -c pytest.ini "$@" -q -p no:cacheprovider --tb=short > $N/q_$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/q_$l.log)" >> $N/queue.txt; }
