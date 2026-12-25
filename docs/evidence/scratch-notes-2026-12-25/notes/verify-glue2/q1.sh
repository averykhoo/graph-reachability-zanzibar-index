. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue2/env.sh
$PY $N/recount.py > $N/recount.log 2>&1; echo recount rc=$? >> $N/queue.txt
$PY $N/tri.py 10 110 > $N/tri1.log 2>&1; echo tri1 rc=$? >> $N/queue.txt
