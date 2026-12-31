# from the worktree root, PYTHONPATH=$PWD:$PWD/src
for spec in "jira0.05|a big group" "confluence0.05-r0.05|a big group" "confluence0.05-r0.05|a page is"; do
  db=${spec%|*}; k=${spec#*|}
  for h in 1 2; do
    /root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/tk404m/scripts/run.py $db "$k" --halves $h --keep base >/dev/null
    /root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/tk404m/scripts/run.py $db "$k" --halves $h --keep work --proto | grep "proto:"
    echo "$spec halves=$h"; /root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/tk404m/scripts/dump.py /var/tmp/bulkspike_data/base-$db.sqlite /var/tmp/bulkspike_data/work-$db.sqlite
  done
done
echo "PLANTED"
/root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/tk404m/scripts/run.py jira0.01 "a big group" --halves 1 --keep base >/dev/null
/root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/tk404m/scripts/plant.py /tmp/claude-0/s/568974596689/scratchpad/tk404m/scripts/run.py jira0.01 "a big group" --halves 1 --proto | grep -E "PLANTED|proto:"
/root/.venvs/zanzibar/bin/python /tmp/claude-0/s/568974596689/scratchpad/tk404m/scripts/dump.py /var/tmp/bulkspike_data/base-jira0.01.sqlite /var/tmp/bulkspike_data/work-jira0.01.sqlite | cut -c1-300
