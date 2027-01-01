#!/bin/bash
# usage: [W=3] scan4.sh TREE MODULE-PATTERNS... : the package-scanning tests plus the named modules.
# One pytest process per module, W at a time, from one queue, slowest first (times of earlier runs).
# Verdict: "SCAN rc=0 modules=N of N" only if every module exited 0.
S=/tmp/claude-0/s/568974596689/scratchpad; T=$S/scan-times.tsv; touch $T
cd "$1" || exit 2; shift; export PYTHONPATH=$PWD:$PWD/src O=$(mktemp -d $S/scan-XXXX)
L=$( (grep -l "_entry_points\|iter_modules\|walk_packages\|rglob\|inspect.getmembers" tests/test_*.py | grep -v test_tasktool; for x in "$@"; do ls $x; done) | sort -u)
N=$(echo "$L" | wc -l); echo "modules $N logs $O tree $(git log -1 --format=%h)"
one(){ m=$1; l=$O/$(basename $m .py).log; s=$(date +%s)
  /root/.venvs/zanzibar/bin/python -m pytest $m -q > $l 2>&1; rc=$?
  printf '%s\t%s\t%s\n' $m $(( $(date +%s)-s )) $rc >> $O/res.tsv
  [ $rc -eq 0 ] || { echo "RED rc=$rc $m"; grep -E "^(FAILED|ERROR)" $l | head -5; tail -1 $l; }; }
export -f one
echo "$L" | awk -F'\t' 'FILENAME!="-"{t[$1]=$2;next}{print (($1 in t)?t[$1]:9999)"\t"$1}' $T - | sort -rn | cut -f2 \
 | xargs -P ${W:-3} -I{} bash -c 'one {}'
G=$(awk -F'\t' '$3==0' $O/res.tsv | wc -l)
awk -F'\t' '$3==0{print $1"\t"$2}' $O/res.tsv | cat $T - | awk -F'\t' '{t[$1]=$2}END{for(k in t)print k"\t"t[k]}' > $T.n && mv $T.n $T
grep -hE "[0-9]+ passed" $O/*.log | awk '{for(i=2;i<=NF;i++){if($i~/^passed/)p+=$(i-1);if($i~/^skipped/)s+=$(i-1)}}END{print p+0" passed, "s+0" skipped"}'
[ "$G" = "$N" ] && { echo "SCAN rc=0 modules=$G of $N"; exit 0; } || { echo "SCAN RED modules=$G of $N"; exit 1; }
