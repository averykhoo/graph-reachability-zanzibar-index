. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue2/env.sh
B=/usr/lib/postgresql/16/bin; D=$(mktemp -d /var/tmp/vglue2-pg-XXXXXX); chown postgres $D; echo $D > $N/pgdir
su postgres -c "$B/initdb -D $D/d -A trust -U postgres >/dev/null && $B/pg_ctl -D $D/d -o '-p 55856 -c listen_addresses=127.0.0.1 -k $D -c fsync=off' -l $D/log -w start && $B/createdb -h 127.0.0.1 -p 55856 -U postgres zanzibar_test && $B/createdb -h 127.0.0.1 -p 55856 -U postgres tri" > $N/pgstart.log 2>&1
U=postgresql+psycopg2://postgres@127.0.0.1:55856
ZANZIBAR_TEST_DSN=$U/tri $PY $N/big.py 1000 310 > $N/bigpg.log 2>&1; echo bigpg rc=$? >> $N/queue3.txt
ZANZIBAR_TEST_DSN=$U/tri $PY $N/tri.py 200 222 > $N/tripg.log 2>&1; echo tripg rc=$? >> $N/queue3.txt
$PY scripts/pg_leg.py --modules > $N/pgmods 2>&1
ZANZIBAR_PG_REQUIRED=1 ZANZIBAR_TEST_DSN=$U/zanzibar_test $PY -m pytest -c pytest.ini $(tr ' ' '\n' < $N/pgmods | grep '^tests/') -q -p no:cacheprovider > $N/pgleg.log 2>&1; echo "pgleg rc=$? $(tail -1 $N/pgleg.log)" >> $N/queue3.txt
su postgres -c "$B/pg_ctl -D $D/d -m fast -w stop" >> $N/pgstart.log; case $D in /var/tmp/vglue2-pg-*) rm -rf $D;; esac; echo pgstopped >> $N/queue3.txt
