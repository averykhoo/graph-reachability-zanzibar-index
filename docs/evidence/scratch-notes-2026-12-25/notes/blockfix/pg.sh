# pg.sh start|stop : my own server (label blk), port 56713
PB=/usr/lib/postgresql/16/bin; N=/tmp/claude-0/s/625499367457/scratchpad/notes/blockfix/pgdir
if [ "$1" = start ]; then D=$(mktemp -d /var/tmp/blockfix-pg-XXXXXX); chown postgres $D; echo $D > $N
 su postgres -c "$PB/initdb -D $D/d -A trust -U postgres -E UTF8 --locale=C >/dev/null && $PB/pg_ctl -D $D/d -o '-p 56713 -k $D -c listen_addresses=127.0.0.1 -c shared_buffers=256MB -c max_wal_size=1GB' -l $D/log -w start"
else D=$(cat $N); case $D in /var/tmp/blockfix-pg-*) su postgres -c "$PB/pg_ctl -D $D/d -m fast stop"; rm -rf "$D"; rm $N;; esac; fi
