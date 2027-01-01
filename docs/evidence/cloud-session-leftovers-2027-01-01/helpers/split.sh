#!/bin/bash
# usage: split.sh PARTS TREE MODULES... : the modules' tests dealt out over PARTS pytest processes at the same time
K=$1; cd $2 || exit 2; shift 2; unset PYTHONUNBUFFERED; export PYTHONPATH=$PWD:$PWD/src PYTHONUTF8=1
O=$(mktemp -d /tmp/claude-0/s/568974596689/scratchpad/split-XXXX); P=/root/.venvs/zanzibar/bin/python
$P -m pytest "$@" -q --collect-only 2>/dev/null | grep '::' > $O/ids; N=$(wc -l < $O/ids); echo "tests $N logs $O tree $(git log -1 --format=%h)"
for h in $(seq 0 $((K-1))); do ( awk "NR%$K==$h" $O/ids > $O/ids$h; $P -m pytest @$O/ids$h -q > $O/$h.log 2>&1; rc=$?; echo $rc > $O/$h.rc
  echo "part $h rc=$rc $(tail -1 $O/$h.log)"; grep -E '^(FAILED|ERROR)' $O/$h.log | head ) & done; wait
n=$(grep -hoE '[0-9]+ passed' $O/?.log | awk '{s+=$1}END{print s+0}'); grep -qv '^0$' $O/*.rc && v=RED || v=OK; [ "$n" = "$N" ] || v="$v COUNT-DIFFERS"
echo "SPLIT $v passed $n of $N"
