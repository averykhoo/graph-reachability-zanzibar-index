. /tmp/claude-0/s/625499367457/scratchpad/notes/recheck1-glue2/env.sh
while ! grep -q "^big" $N/queue.txt; do sleep 3; done
$PY $N/nest.py 6100 6240 > $N/nest.log 2>&1; echo nest rc=$? >> $N/queue.txt
$PY $N/sab.py > $N/sab.log 2>&1; echo sab rc=$? >> $N/queue.txt
