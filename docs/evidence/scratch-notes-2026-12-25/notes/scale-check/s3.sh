D=/tmp/claude-0/s/625499367457/scratchpad/notes/scale-check; V=/var/tmp/scale-check; export CAP=2800
X="bash $D/py.sh -m benchmarks.closure_sets_scale"; set -- jira open 0.3 j3
$X facts $1 $2 $3 $V/$4.db > $D/$4-facts.log 2>&1; $X build $V/$4.db $V/$4-g.db > $D/$4-build.log 2>&1; $X ask $V/$4.db $V/$4-g.db 1000 10 0 > $D/$4-ask.log 2>&1; echo d > $D/s3.done
