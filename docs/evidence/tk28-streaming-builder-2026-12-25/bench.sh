# bench.sh new|base db world f prof
# As run: the paths are this session's. NEW is the branch, BASE a checkout of a0832ad in $N/base; the server is a throwaway one.
N=/tmp/claude-0/s/625499367457/scratchpad/notes/stream-build; W=/tmp/claude-0/s/625499367457/scratchpad/wtstream
[ $1 = new ] && R=$W || R=$N/base
if [ $2 = pg ]; then
 [ "$(/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 57913 -U postgres -tAc 'show data_directory')" = /var/tmp/stream-build/d ] || { echo NOT MY SERVER; exit 9; }
 DB=postgresql+psycopg2://postgres@127.0.0.1:57913/bench
else mkdir -p /var/tmp/stream-build-lite; F=/var/tmp/stream-build-lite/b.db; rm -f $F*; DB=sqlite:///$F; fi
PY=/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python; cd $R; export PYTHONPATH=$R:$R/src
$PY $N/meas.py seed $3 $4 $DB $5 >/dev/null || exit 1
$PY $N/meas.py build $3 $4 $DB $5
[ $2 = pg ] && /usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 57913 -U postgres bench -tAc "select 'edge table '||pg_total_relation_size('zanzibar_edge')/1048576||' MB'"  || { ls -la /var/tmp/stream-build-lite/b.db | awk '{print "file",$5/1048576,"MB"}'; rm -f /var/tmp/stream-build-lite/b.db*; }
