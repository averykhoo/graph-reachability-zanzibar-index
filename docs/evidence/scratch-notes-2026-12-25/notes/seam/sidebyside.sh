#!/bin/bash
# sidebyside.sh FIRST N TAG : run eq.py on both trees and compare
export PYTHONHASHSEED=0
S=/tmp/claude-0/s/625499367457/scratchpad; PY=$S/v313/bin/python
(cd $S/notes/seam/base && timeout 560 $PY ../eq.py $1 $2 ../eq/a$3.jsonl 2>../eq/a$3.err) & (cd $S/wtseam && timeout 560 $PY $S/notes/seam/eq.py $1 $2 $S/notes/seam/eq/b$3.jsonl 2>$S/notes/seam/eq/b$3.err) & wait
[ -n "$NOCMP" ] || $PY $S/notes/seam/cmp.py $S/notes/seam/eq/a$3.jsonl $S/notes/seam/eq/b$3.jsonl
