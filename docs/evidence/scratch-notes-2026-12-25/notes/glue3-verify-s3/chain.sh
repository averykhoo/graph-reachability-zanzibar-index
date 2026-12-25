N=/tmp/claude-0/s/625499367457/scratchpad/notes/glue3-verify-s3
while ! grep -q q1done $N/queue.txt; do sleep 5; done; bash $N/q3.sh; bash $N/q2.sh
