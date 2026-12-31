# equal2.sh <new tree>: stored state of <new tree> against e308927 on the reduced sites
S=/tmp/claude-0/s/568974596689/scratchpad; R=$S/tk403fast/scripts/run.py; P=/root/.venvs/zanzibar/bin/python; D=/var/tmp/bulkspike_data
run() { t=$1; shift; (cd $t; PYTHONPATH=$t:$t/src $P "$@"); }
for spec in "jira0.05|a big group" "confluence0.05-r0.05|a big group" "confluence0.05-r0.05|a page is" "jira0.05|one person joins"; do
  db=${spec%|*}; k=${spec#*|}
  for h in 1 2; do
    run $S/wt/tk403base $R $db "$k" --halves $h --keep base | grep -c ^RUN >/dev/null
    run $1 $R $db "$k" --halves $h --keep work >/dev/null
    echo "$spec halves=$h"; PYTHONPATH=$1/src $P $S/tk403fast/scripts/dump.py $D/base-$db.sqlite $D/work-$db.sqlite | cut -c1-200
  done
done
for plant in counts ids; do
  [ $plant = ids ] && ! grep -q "def find_ids" $1/src/zanzibar/graphindex/overlay.py && continue
  run $S/wt/tk403base $R jira0.01 "a big group" --halves 1 --keep base >/dev/null
  echo "PLANT $plant"; (cd $1; PLANT=$plant PYTHONPATH=$1:$1/src $P $S/tk403fast/scripts/plant2.py $R jira0.01 "a big group" --halves 1 --keep work 2>&1 | grep -E "PLANTED|^RUN|Error|Violation" | tail -3 | cut -c1-200)
  PYTHONPATH=$1/src $P $S/tk403fast/scripts/dump.py $D/base-jira0.01.sqlite $D/work-jira0.01.sqlite | cut -c1-200
done
