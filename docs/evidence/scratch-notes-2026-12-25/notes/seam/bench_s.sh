#!/bin/bash
# bench.sh TREE WORLD DB REPS [KINDS]
S=/tmp/claude-0/s/625499367457/scratchpad; mkdir -p $S/notes/seam/work/w; cd $1; export WORK=$S/notes/seam/work PYTHONPATH=$1:$1/src PYTHONHASHSEED=0
exec $S/v313/bin/python $S/notes/seam/bench_store.py now "${@:2}"
