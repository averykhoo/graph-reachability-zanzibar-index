. /tmp/claude-0/s/625499367457/scratchpad/notes/recheck1-glue2/env.sh
$PY $N/tri_c.py 5010 5090 > $N/tri1.log 2>&1; echo tri rc=$? >> $N/queue.txt
$PY $N/recount.py > $N/recount.log 2>&1; echo recount rc=$? >> $N/queue.txt
$PY $N/big.py 1300 330 > $N/big.log 2>&1; echo big rc=$? >> $N/queue.txt
