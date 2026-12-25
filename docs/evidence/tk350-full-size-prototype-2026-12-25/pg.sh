# pg.sh start|stop : own PostgreSQL on 56211
B=/usr/lib/postgresql/16/bin; F=/tmp/claude-0/s/625499367457/scratchpad/notes/scale-proto/pg.dir
if [ "$1" = start ]; then D=$(mktemp -d /var/tmp/sppg-XXXX); chown postgres $D; echo $D > $F
su postgres -c "$B/initdb -D $D/d -A trust >/dev/null && $B/pg_ctl -D $D/d -o '-p 56211 -k $D -c shared_buffers=512MB -c max_wal_size=1GB -c maintenance_work_mem=256MB' -l $D/log -w start" >/dev/null
su postgres -c "psql -h $D -p 56211 -c 'create database a' -c 'create database b'"; else D=$(cat $F); su postgres -c "$B/pg_ctl -D $D/d -m fast -w stop"; rm -rf $D $F; fi
