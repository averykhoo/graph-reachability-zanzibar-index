cd C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/wt-tk332
export PYTHONPATH="C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/wt-tk332;C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/wt-tk332/src"
PY=C:/Users/user/anaconda3/envs/graph-reachability-zanzibar-index/python.exe; H=.scratch/probe-recheck
$PY $H/brute.py 400 > $H/brute.log 2>&1; echo brute=$?
$PY $H/extra.py confluence 0 > $H/extra-conf.log 2>&1; echo extra-conf=$?
$PY $H/extra.py jira 6 > $H/extra-jira.log 2>&1; echo extra-jira=$?
$PY -m benchmarks.bitmap_lookup_probe --world confluence --scale 0.001 --run m7,m1,m3,m5,m6 --reps 5 --min-free-gb 1 --m5-users 150 --m5-reeval-sample 200 --dbdir $H/db --out $H/cmd-conf.jsonl > $H/cmd-conf.log 2>&1; echo cmd-conf=$?
$PY -m benchmarks.bitmap_lookup_probe --world confluence --scale 0.001 --run c4 --min-free-gb 9999 --dbdir $H/db --out $H/memstop.jsonl > $H/memstop.log 2>&1; echo memstop=$?
