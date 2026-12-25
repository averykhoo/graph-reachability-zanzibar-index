cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-fix; D=/var/tmp/scale-fix; X="nice bash py.sh -m benchmarks.closure_sets_scale"; export CAP=2800
for a in "jira open 0.02 j02" "jira open 0.1 j1" "confluence open 0.1 c1"; do set -- $a
 [ -s $D/$4.db.meta ] || $X facts $1 $2 $3 $D/$4.db > $4-facts.log 2>&1; $X build $D/$4.db $D/$4-g.db > $4-build.log 2>&1; $X ask $D/$4.db $D/$4-g.db 1000 10 > $4-ask.log 2>&1; done
echo done > small.done
