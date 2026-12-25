cd /tmp/claude-0/s/625499367457/scratchpad/wtstream
/usr/lib/postgresql/16/bin/dropdb -h /var/tmp/stream-build -p 57913 -U postgres bench
export ZANZIBAR_PG_REQUIRED=1 ZANZIBAR_PG_EVIDENCE=/tmp/claude-0/s/625499367457/scratchpad/notes/stream-build/pg.evidence
M=$(../notes/stream-build/py.sh scripts/pg_leg.py --modules)
bash ../notes/stream-build/pg.sh -p scripts.pg_leg $M > ../notes/stream-build/pgleg.log 2>&1; echo "rc=$?" >> ../notes/stream-build/pgleg.log
