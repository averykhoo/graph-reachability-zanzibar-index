W=/tmp/claude-0/s/625499367457/scratchpad/wtstorage; cd "$(dirname "$0")"
export PYTHONPATH=$W:$W/src:/tmp/claude-0/s/625499367457/scratchpad/notes/scale-count/lib OPENBLAS_NUM_THREADS=1; ulimit -v 3600000
/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python count.py $2 $3 $4 1000 $1.pkl $5 >$1.log 2>&1; /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python stats.py $1.pkl $1.json codec=1 >>$1.log 2>&1
