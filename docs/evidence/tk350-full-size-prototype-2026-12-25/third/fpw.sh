D=/var/tmp/scale-fix2-lite; mkdir -p $D; H=$(cat pg.dir); U=postgresql+psycopg2://postgres@127.0.0.1:56231/b
S="bash py.sh -m benchmarks.closure_sets_scale"; W="bash py.sh -m benchmarks.closure_sets_writes"; Q="su postgres -c"
go() { echo "\$ ${@:4}" | sed "s#$U#PG#; s#$D/##g"; "$@" 2>&1 | grep -v '^  '; }
{ go $S facts jira open 0.1 $D/j1.db; go $S build $D/j1.db $U
for m in on off; do psql="psql -q -h $H -p 56231"; su postgres -c "$psql -c 'alter system set full_page_writes=$m' -c 'select pg_reload_conf()'" >/dev/null; sleep 1; echo "full_page_writes=$(su postgres -c "$psql -Atc 'show full_page_writes'"), then a checkpoint before each"
su postgres -c "$psql -c checkpoint"; go $W issue $D/j1.db $U 200 growth; su postgres -c "$psql -c checkpoint"; go $W join $D/j1.db $U; done; } > fpw.log 2>&1
rm -r $D; echo done > fpw.done
