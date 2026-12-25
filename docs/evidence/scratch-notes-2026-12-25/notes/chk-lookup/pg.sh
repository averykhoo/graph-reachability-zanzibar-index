# start|stop : own PG on 56377, data in /var/tmp/chk-lookup-pg-* (postgres cannot enter /tmp/claude-0, mode 700)
B=/usr/lib/postgresql/16/bin; F=/tmp/claude-0/s/625499367457/scratchpad/notes/chk-lookup/pgdir
if [ "$1" = start ]; then D=$(mktemp -d /var/tmp/chk-lookup-pg-XXXXXX); chown postgres $D; echo $D > $F
 su postgres -c "$B/initdb -E UTF8 --locale=C.UTF-8 -D $D/d -A trust -U postgres >/dev/null && $B/pg_ctl -D $D/d -o '-p 56377 -k $D -c listen_addresses=127.0.0.1' -l $D/log -w start" && psql -h 127.0.0.1 -p 56377 -U postgres -c 'create database chk'
else D=$(cat $F); su postgres -c "$B/pg_ctl -D $D/d -m fast stop"; case $D in /var/tmp/chk-lookup-pg-*) rm -rf "$D";; esac; fi
