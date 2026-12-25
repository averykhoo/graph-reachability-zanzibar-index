B=/usr/lib/postgresql/16/bin; F=/tmp/claude-0/s/625499367457/scratchpad/notes/fast-fix2/pgdir
if [ "$1" = start ]; then
 D=$(mktemp -d /var/tmp/fast-fix2-XXXXXX); echo $D > $F; chown postgres $D
 su postgres -c "$B/initdb -D $D/data -A trust -E UTF8 --locale=C.UTF-8 -U postgres >/dev/null && $B/pg_ctl -D $D/data -o '-p 56131 -k $D -c fsync=off -c shared_buffers=512MB -c max_wal_size=4GB -c max_connections=40' -l $D/log -w start && $B/createdb -h 127.0.0.1 -p 56131 -U postgres fuzz"
else D=$(cat $F); su postgres -c "$B/pg_ctl -D $D/data -m fast -w stop"; rm -rf "$D"; fi
