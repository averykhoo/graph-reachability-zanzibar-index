cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-proto; D=/var/tmp/scale-proto; U=postgresql+psycopg2://postgres@127.0.0.1:56211/
B="bash py.sh -m benchmarks.closure_sets_scale"; W="bash py.sh -m benchmarks.closure_sets_writes"; export CAP=4000
P="psql -h $(cat pg.dir) -p 56211"
while kill -0 15007 2>/dev/null; do sleep 2; done
$B ask $D/j1.db ${U}b 1000 20 > j1-pg-ask.log 2>&1; $W issue $D/j1.db ${U}b 3 > j1-pg-issue.log 2>&1; $W issue $D/j1.db ${U}b 200 growth > j1-pg-growth.log 2>&1
$W real 0.0002 $U > real.log 2>&1
$B build $D/c1.db ${U}b > c1-pg-build.log 2>&1; $B ask $D/c1.db ${U}b 1000 20 > c1-pg-ask.log 2>&1
bash camp.sh
N="nice bash py.sh -m benchmarks.closure_sets_check"
su postgres -c "$P -c 'drop database if exists b' -c 'drop database if exists a' -c 'create database a' -c 'create database b'"
$N sabotage $U > sabotage.log 2>&1; $N race $U > race.log 2>&1; $N edge > edge.log 2>&1
for a in "reads rand 0 25" "writes rand 0 15" "writes bsb 0 10" "writes rec 0 15" "reads rec 0 15"; do $N $a $U; done > camp-pg.log 2>&1
for a in "jira open 0.001" "jira open 0.01" "confluence open 0.01"; do $W rebuild $a $D/rb; done > rebuild.log 2>&1
su postgres -c "$P -c 'drop database if exists b' -c 'drop database if exists a' -c 'create database a' -c 'create database b'"
$B build $D/C.db ${U}b > C-pg-build.log 2>&1; $B ask $D/C.db ${U}b 200 10 > C-pg-ask.log 2>&1
su postgres -c "$P -c 'drop database b' -c 'create database b'"; rm -f $D/C.db
$B build $D/J.db ${U}b > J-pg-build.log 2>&1; $B ask $D/J.db ${U}b 2000 10 > J-pg-ask.log 2>&1
$W issue $D/J.db ${U}b 3 > J-pg-issue.log 2>&1
echo done > q7.done
