cd /tmp/claude-0/s/625499367457/scratchpad/wtscale/../notes/scale-proto; D=/var/tmp/scale-proto; export CAP=4500
run() { [ -s $2-build.log ] && grep -q '"sizes"' $2-build.log && return
 [ -s $D/$2.db.meta ] || bash py.sh -m benchmarks.closure_sets_scale facts $1 $D/$2.db > $2-facts.log 2>&1
 bash py.sh -m benchmarks.closure_sets_scale build $D/$2.db $D/$2-g.db > $2-build.log 2>&1
 bash py.sh -m benchmarks.closure_sets_scale ask $D/$2.db $D/$2-g.db 2500 20 > $2-ask.log 2>&1; }
run "$1" $2; echo finished >> $2-ask.log
