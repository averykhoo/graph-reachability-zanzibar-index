# usage: pg.sh <sqlite file>   loads it, sizes it, runs wr.py, stops and deletes the server
cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide
D=$(mktemp -d /var/tmp/sdpg-XXXX); chown postgres $D; B=/usr/lib/postgresql/16/bin; PORT=5633; echo $D > pg.dir
su postgres -c "$B/initdb -D $D/d -A trust >/dev/null && $B/pg_ctl -D $D/d -o '-p $PORT -k $D -c maintenance_work_mem=256MB -c max_wal_size=4GB -c shared_buffers=512MB' -l $D/log -w start" >/dev/null
U=postgresql://postgres@127.0.0.1:$PORT/postgres
bash py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/pgload.py $1 $U
cat /proc/$(head -1 $D/d/postmaster.pid)/stat | awk '{print "server cpu s (waited children)",($16+$17)/100}'
du -sh $D/d
bash py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/wr.py $U
su postgres -c "psql -h $D -p $PORT -Atc \"alter system set full_page_writes=off\" -c \"select pg_reload_conf()\"" >/dev/null
echo "--- full_page_writes off"
bash py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-decide/wr.py $U
su postgres -c "$B/pg_ctl -D $D/d -m fast -w stop" >/dev/null
rm -rf $D; rm -f pg.dir
