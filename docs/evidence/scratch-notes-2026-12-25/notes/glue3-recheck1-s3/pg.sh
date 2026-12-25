B=/usr/lib/postgresql/16/bin; N=/tmp/claude-0/s/625499367457/scratchpad/notes/glue3-recheck1-s3
if [ "$1" = start ]; then D=$(mktemp -d /var/tmp/rc1s3-pg-XXXXXX); chown postgres $D; echo $D > $N/pgdir
 su postgres -c "$B/initdb -D $D/d -A trust -U postgres >/dev/null && $B/pg_ctl -D $D/d -o '-p 55936 -c listen_addresses=127.0.0.1 -k $D -c fsync=off' -l $D/log -w start >/dev/null && $B/createdb -h 127.0.0.1 -p 55936 -U postgres zanzibar_test && $B/createdb -h 127.0.0.1 -p 55936 -U postgres tri"
else D=$(cat $N/pgdir); case $D in /var/tmp/rc1s3-pg-*) su postgres -c "$B/pg_ctl -D $D/d -m fast -w stop"; rm -rf $D;; esac; fi
