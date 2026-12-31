S=/tmp/claude-0/s/568974596689/scratchpad
for r in 1 2 3 4 5 6 7 8; do
  if [ $((r%2)) = 1 ]; then o="tk403base tk403fast"; else o="tk403fast tk403base"; fi
  for n in $o; do t=$S/wt/$n; (cd $t; PYTHONPATH=$t:$t/src /root/.venvs/zanzibar/bin/python $S/tk403fast/scripts/run.py confluence0.05-r0.05 "a big group" --keep k-$n | grep -E "^RUN|^PHASES" | sed "s/^/$n r$r /"); done
done
