#!/bin/bash
# bench.sh TREE WORLD DB REPS [KINDS]
S=/tmp/claude-0/s/625499367457/scratchpad; mkdir -p $S/notes/seam/work/w; cd $1; export WORK=$S/notes/seam/work PYTHONPATH=$1:$1/src PYTHONHASHSEED=0
exec $S/v313/bin/python $S/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25/bench.py now "${@:2}"
