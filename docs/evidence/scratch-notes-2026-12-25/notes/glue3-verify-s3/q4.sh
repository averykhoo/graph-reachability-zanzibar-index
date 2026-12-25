. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-verify-s3/env.sh
for k in 0 12 24; do $PY $N/bound.py $k $((k+12)) > $N/bound$k.log 2>&1; echo "bound$k rc=$? $(tail -1 $N/bound$k.log)" >> $N/queue4.txt; done
bash $N/diff.sh 100 145 m > $N/diff.log 2>&1; echo "diff rc=$?" >> $N/queue4.txt; cat $N/diff.log >> $N/queue4.txt; echo q4done >> $N/queue4.txt
