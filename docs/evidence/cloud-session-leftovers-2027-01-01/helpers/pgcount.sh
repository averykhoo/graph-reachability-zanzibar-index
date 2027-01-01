# run in tree $1; prints on-server count for the changed modules
cd $1; export PYTHONPATH=$1:$1/src; S=/tmp/claude-0/s/568974596689/scratchpad
M=""; for m in tests/test_tk349_lookup_once.py tests/test_tk356_group_reads.py tests/test_tk384_self_sets.py; do [ -f $m ] && M="$M $m"; done
export ZANZIBAR_PG_EVIDENCE=$(mktemp $S/ev-XXXXXX) ZANZIBAR_PG_REQUIRED=1; rm $ZANZIBAR_PG_EVIDENCE
log=$(mktemp $S/pg-XXXXXX); /root/.venvs/zanzibar/bin/python -m pytest -p no:cacheprovider -p scripts.pg_leg $M -q > $log 2>&1; echo "rc=$? $log $(tail -1 $log)"
/root/.venvs/zanzibar/bin/python scripts/pg_leg.py --check-evidence $ZANZIBAR_PG_EVIDENCE --min-tests 1
