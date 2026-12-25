. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-verify-s3/env.sh
PYTHONHASHSEED=0 $PY $N/astore.py new 0 45 $N/a_new.jsonl > $N/astore.log 2>&1; echo "astore rc=$? $(tail -1 $N/astore.log)" >> $N/queue2.txt
$PY $N/bound.py 0 60 > $N/bound.log 2>&1; echo "bound rc=$? $(tail -1 $N/bound.log)" >> $N/queue2.txt
bash $N/diff.sh 100 190 m > $N/diff.log 2>&1; echo "diff rc=$?" >> $N/queue2.txt; tail -9 $N/diff.log >> $N/queue2.txt
PYTHONHASHSEED=0 $PY $N/sab.py > $N/sab.log 2>&1; echo "sab rc=$?" >> $N/queue2.txt
echo q2done >> $N/queue2.txt
