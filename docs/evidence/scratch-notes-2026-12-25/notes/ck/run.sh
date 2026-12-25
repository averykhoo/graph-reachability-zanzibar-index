#!/bin/bash
# run.sh <tree> args...
T=$1; shift
cd $T; PYTHONPATH=$T:$T/src exec /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python "$@"
