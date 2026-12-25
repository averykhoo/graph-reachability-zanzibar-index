cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-fix; D=/var/tmp/scale-fix; U=postgresql+psycopg2://postgres@127.0.0.1:56211/
B="nice bash py.sh -m benchmarks.closure_sets_scale"; export CAP=4500
P="psql -h $(cat pg.dir) -p 56211"; fresh() { su postgres -c "$P -c 'drop database if exists b' -c 'drop database if exists a' -c 'create database a' -c 'create database b'" >/dev/null; }
step() { [ -e $1.ok ] && return; o=$1; shift; "$@" > $o.log 2>&1; echo "$? $(date +%T)" > $o.ok; }
while [ ! -e q.done ]; do sleep 3; done; mkdir -p $D
step C2-facts $B facts confluence open 1.0 $D/C2.db; step C2-build $B build $D/C2.db $D/C2-g.db; step C2-ask $B ask $D/C2.db $D/C2-g.db 100 20; rm -f $D/C2-g.db
step C2-pg-build $B build $D/C2.db ${U}b; step C2-pg-ask $B ask $D/C2.db ${U}b 100 20; fresh; rm -f $D/C2.db
step J2-facts $B facts jira open 1.0 $D/J2.db; step J2-pg-build $B build $D/J2.db ${U}b; step J2-pg-ask $B ask $D/J2.db ${U}b 2000 20; fresh
step J2-build $B build $D/J2.db $D/J2-g.db; step J2-ask $B ask $D/J2.db $D/J2-g.db 2500 20; rm -f $D/J2*
echo done > q2.done
