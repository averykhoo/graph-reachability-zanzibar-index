. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-verify-s3/env.sh; export PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
L=$1; H=$2; T=${3:-s}
$PY $N/dump.py new $L $H $N/d${T}_new.jsonl; $PY $N/dump.py one $L $H $N/d${T}_one.jsonl; PYTHONPATH=$S/glue3v-base/src:$W:$N $PY $N/dump.py base $L $H $N/d${T}_base.jsonl
echo new-one; $PY $N/cmp.py $N/d${T}_new.jsonl $N/d${T}_one.jsonl; echo new-base; $PY $N/cmp.py $N/d${T}_new.jsonl $N/d${T}_base.jsonl
