# from the worktree root with PYTHONPATH=$PWD:$PWD/src; one process at a time
P=/root/.venvs/zanzibar/bin/python; R=$(dirname $0)/run.py
for rep in 1 2; do
  for spec in "jira0.05|a big group" "confluence0.05-r0.05|a big group" "confluence0.05-r0.05|a page is"; do
    db=${spec%|*}; k=${spec#*|}
    echo "REP $rep"; $P $R $db "$k"; $P $R $db "$k" --proto
  done
done
for spec in "jira0.2|a big group" "confluence0.2-r0.05|a big group" "confluence0.2-r0.05|a page is"; do
  db=${spec%|*}; k=${spec#*|}
  echo "REP 1"; $P $R $db "$k"; $P $R $db "$k" --proto
done
echo ALLDONE
