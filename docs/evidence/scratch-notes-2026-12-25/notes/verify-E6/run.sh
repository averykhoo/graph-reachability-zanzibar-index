#!/bin/bash
R=/tmp/claude-0/s/625499367457/scratchpad; W=${W:-$R/wtVE6}
cd $W; PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$W:$W/src:/tmp/claude-0/s/625499367457/scratchpad/notes/verify-E6 exec taskset -c 2 $R/v313/bin/python "$@"
