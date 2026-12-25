. /tmp/claude-0/s/625499367457/scratchpad/notes/recheck1-glue2/env.sh
while ! grep -q "^sab" $N/queue.txt; do sleep 3; done
t(){ l=$1; shift; $PY -m pytest -c pytest.ini "$@" -q -p no:cacheprovider --tb=short > $N/q_$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/q_$l.log)" >> $N/queue.txt; }
T(){ (cd tests; ls "$@") | sed 's#^#tests/#'; }
t A $(T test_tk349*.py test_processor.py test_cascade*.py test_tk312*.py test_outbox*.py test_matrix.py test_parity_engine.py test_residue_ref_index.py test_stored_cache_scope.py test_reg*.py test_tk118*.py test_tk139*.py test_tk154*.py test_tk155*.py test_tk79*.py test_tk347*.py test_tk342*.py test_backfill_enumeration.py test_invariants*.py test_i14*.py test_tk3_*.py)
H=tests/test_hypothesis.py; t H0 $H; t H1 $H --hypothesis-seed=31337; t H2 $H --hypothesis-seed=271828
t C $(T test_connectedstore*.py test_tk321*.py test_tk311*.py test_tk345*.py test_tk341*.py test_tk339*.py test_blind*.py test_claim_rot_gate.py test_tk169*.py test_refused_shape_comments.py)
t B $(T test_lookup*.py test_bulk_build.py test_wildcard*.py test_boolean_compile.py test_scenarios.py test_irrelevant*.py)
for k in 1 2 3; do t conf$k $(ls formal/conformance/test_*.py | sed -n "$k~3p"); done
echo done >> $N/queue.txt
B=/usr/lib/postgresql/16/bin; D=$(mktemp -d /var/tmp/rglue2-pg-XXXXXX); chown postgres $D; echo $D > $N/pgdir
su postgres -c "$B/initdb -D $D/d -A trust -U postgres >/dev/null && $B/pg_ctl -D $D/d -o '-p 55856 -c listen_addresses=127.0.0.1 -k $D -c fsync=off' -l $D/log -w start && $B/createdb -h 127.0.0.1 -p 55856 -U postgres zanzibar_test && $B/createdb -h 127.0.0.1 -p 55856 -U postgres tri" > $N/pgstart.log 2>&1
U=postgresql+psycopg2://postgres@127.0.0.1:55856
ZANZIBAR_TEST_DSN=$U/tri $PY $N/big.py 1000 310 > $N/bigpg.log 2>&1; echo bigpg rc=$? >> $N/queue.txt
ZANZIBAR_TEST_DSN=$U/tri $PY $N/tri.py 5200 5220 > $N/tripg.log 2>&1; echo tripg rc=$? >> $N/queue.txt
ZANZIBAR_PG_REQUIRED=1 ZANZIBAR_TEST_DSN=$U/zanzibar_test $PY -m pytest -c pytest.ini $($PY scripts/pg_leg.py --modules) -q -p no:cacheprovider > $N/pgleg.log 2>&1; echo "pgleg rc=$? $(tail -1 $N/pgleg.log)" >> $N/queue.txt
su postgres -c "$B/pg_ctl -D $D/d -m fast -w stop" >> $N/pgstart.log; case $D in /var/tmp/rglue2-pg-*) rm -rf $D;; esac; echo pgstopped >> $N/queue.txt
