S=/tmp/claude-0/s/568974596689/scratchpad
one() { # db kind
  for t in $S/wt/tk403base $S/wt/tk403fast $S/tk403fast/c2; do
    cd $t; echo "== $(basename $t) $1 [$2] load $(cut -d' ' -f1 /proc/loadavg)"
    PYTHONPATH=$t:$t/src /root/.venvs/zanzibar/bin/python $S/tk403fast/scripts/run.py $1 "$2" --keep k-$(basename $t) | grep -E "^RUN|PHASES"
  done
}
for r in 1 2 3; do one confluence0.05-r0.05 "a big group"; one confluence0.05-r0.05 "a page is"; done
one jira0.05 "a big group"; one jira0.05 "a big group"
one confluence0.2-r0.05 "a big group"
one jira0.2 "a big group"
echo DONE
