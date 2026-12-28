cd C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/wt-tk332
export PYTHONPATH="C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/wt-tk332;C:/Users/user/PycharmProjects/graph-reachability-zanzibar-index/.scratch/wt-tk332/src"
PY=C:/Users/user/anaconda3/envs/graph-reachability-zanzibar-index/python.exe; H=.scratch/probe-recheck
sed -e 's/rnd.choice(\[.25,.5,.7\])/rnd.choice([.08,.15,.85,.93])/' -e "s/^    for b in .*//" -e 's/run(w,\[\],1)/run(w,[],2)/' $H/brute.py > $H/brute2.py
grep -c '.08,.15,.85,.93' $H/brute2.py
$PY $H/brute2.py 1500 > $H/brute2.log 2>&1; echo brute2=$?; cat $H/brute2.log
grep m7_sqlite $H/cmd-conf.jsonl | cut -c1-1200
grep '"m3"' $H/cmd-conf.jsonl | grep typical | head -3 | grep -o '"subject": "[^"]*"\|"fetched_bytes": [0-9]*\|"pred_[a-z_]*": [0-9.-]*'
grep decision_rules $H/cmd-conf.jsonl | cut -c1-3800
sha256sum benchmarks/bitmap_lookup_probe.py; git status --short; cd ../..; echo MAIN; git status --short
