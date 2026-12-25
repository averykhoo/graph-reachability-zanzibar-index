. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-E9/env.sh
for m in tests/test_tk334_bitmap_bench.py "tests/test_tk325_team_profile.py tests/test_atlassian_scale_gen.py" "tests/test_tk335_cache_probe.py tests/test_tk345_closure_blobs.py tests/test_read_scope_guard.py tests/test_tk343_pg_phase.py"; do
$PY -m pytest -c pytest.ini $m -q -p no:cacheprovider --basetemp=$N/bt1 > $N/t.log 2>&1; echo "sqlite $m rc=$?"; tail -2 $N/t.log; done
export ZANZIBAR_TEST_DSN=postgresql+psycopg2://postgres@127.0.0.1:55796/vt
$PY -m pytest -c pytest.ini tests/test_tk334_bitmap_bench.py -q -p no:cacheprovider --basetemp=$N/bt2 > $N/tpg.log 2>&1; echo "pg rc=$?"; tail -2 $N/tpg.log
