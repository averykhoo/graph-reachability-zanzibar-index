#!/bin/bash
W=/tmp/claude-0/s/625499367457/scratchpad/wtsc; D=/tmp/claude-0/s/625499367457/scratchpad/notes/scale-count
cd $D; export PYTHONPATH=$W:$W/src:$D/lib PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1; ulimit -v 3600000
exec nice -n 5 /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python "$@"
