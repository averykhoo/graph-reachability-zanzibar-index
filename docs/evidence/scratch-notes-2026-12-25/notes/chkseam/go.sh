#!/bin/bash
# go.sh ROUTE FIRST N TAG  (env passes)
S=/tmp/claude-0/s/625499367457/scratchpad; K=$S/notes/chkseam
export PYTHONHASHSEED=${HS:-0}
NEW=${NEW:-wtchkseam}
for t in wtchkref $NEW; do cd $S/$t; [ $t = wtchkref ] && [ -n "$DSN2" ] && true
PYTHONPATH=$PWD:$PWD/src $S/v313/bin/python $K/fz.py $1 $2 $3 $K/$4.$t.jsonl 2>$K/$4.$t.err; done
$S/v313/bin/python $K/cmp.py $K/$4.wtchkref.jsonl $K/$4.$NEW.jsonl
