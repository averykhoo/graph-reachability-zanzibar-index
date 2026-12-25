cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-fix; D=/var/tmp/scale-fix; U=postgresql+psycopg2://postgres@127.0.0.1:56211/
B="nice bash py.sh -m benchmarks.closure_sets_scale"; W="nice bash py.sh -m benchmarks.closure_sets_writes"; N="nice bash py.sh -m benchmarks.closure_sets_check"; export CAP=4500
P="psql -h $(cat pg.dir) -p 56211"; fresh() { su postgres -c "$P -c 'drop database if exists b' -c 'drop database if exists a' -c 'create database a' -c 'create database b'" >/dev/null; }
step() { [ -e $1.ok ] && return; o=$1; shift; "$@" > $o.log 2>&1; echo "$? $(date +%T)" > $o.ok; }
while [ ! -e small.done ]; do sleep 3; done
step sab $N sabotage $U
for a in "reads corpora" "writes corpora" "reads rand 0 60" "reads bsb 0 60" "reads rec 0 25" "reads sb 0 25" "writes rand 0 40" "writes bsb 0 30" "writes rec 0 25" "writes sb 0 15" "reads atlassian" "writes atlassian" "reads rand 100 130 --sizes" "writes rand 100 115 --sizes"; do step "camp-$(echo $a | tr ' ' -)" $N $a; done
for a in "reads rand 200 225" "reads rec 200 215" "writes rand 200 215" "writes bsb 200 210" "writes rec 200 215"; do step "pg-$(echo $a | tr ' ' -)" $N $a $U; done
step pg-numbers $N numbers $U; step pg-race $N race $U
fresh; step j1-pg-build $B build $D/j1.db ${U}b; step j1-pg-ask $B ask $D/j1.db ${U}b 1000 20; step j1-pg-issue $W issue $D/j1.db ${U}b 3; step j1-pg-growth $W issue $D/j1.db ${U}b 200 growth
rm -f $D/j1-g.db $D/j02*; fresh
step J-facts $B facts jira open 1.0 $D/J.db; step J-build $B build $D/J.db $D/J-g.db; step J-ask $B ask $D/J.db $D/J-g.db 2500 20; step J-issue $W issue $D/J.db $D/J-g.db 3; rm -f $D/J-g.db
step J-pg-build $B build $D/J.db ${U}b; step J-pg-ask $B ask $D/J.db ${U}b 2000 10; step J-pg-issue $W issue $D/J.db ${U}b 3; step J-pg-growth $W issue $D/J.db ${U}b 200 growth; step J-pg-join $W join $D/J.db ${U}b; fresh; rm -f $D/J.db
step C-facts $B facts confluence open 1.0 $D/C.db; step C-build $B build $D/C.db $D/C-g.db; step C-ask $B ask $D/C.db $D/C-g.db 2500 20; rm -f $D/C-g.db
step C-pg-build $B build $D/C.db ${U}b; step C-pg-ask $B ask $D/C.db ${U}b 200 10; fresh; rm -f $D/C.db
step real $W real 0.0002 $U; fresh
for a in "jira open 0.001" "jira open 0.01" "confluence open 0.01"; do step "rebuild-$(echo $a | tr ' ' -)" $W rebuild $a $D; done
step checks-j $W checks jira 0.003 $U 1000; fresh; step checks-c $W checks confluence 0.05 $U 1000; fresh
echo done > q.done
