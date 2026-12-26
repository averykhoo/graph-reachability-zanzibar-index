#!/bin/bash
# pgside.sh FIRST N TAG : eq.py on both trees on PostgreSQL, two databases
export PYTHONHASHSEED=0; S=/tmp/claude-0/s/625499367457/scratchpad; PY=$S/v313/bin/python; P=$(cat $S/notes/seam/pgport)
(cd $S/notes/seam/base && DSN=postgresql+psycopg2://postgres@127.0.0.1:$P/eqa timeout 900 $PY ../eq.py $1 $2 ../eq/a$3.jsonl 2>../eq/a$3.err) & (cd $S/wtseam && DSN=postgresql+psycopg2://postgres@127.0.0.1:$P/eqb timeout 900 $PY $S/notes/seam/eq.py $1 $2 $S/notes/seam/eq/b$3.jsonl 2>$S/notes/seam/eq/b$3.err) & wait
$PY $S/notes/seam/cmp.py $S/notes/seam/eq/a$3.jsonl $S/notes/seam/eq/b$3.jsonl
