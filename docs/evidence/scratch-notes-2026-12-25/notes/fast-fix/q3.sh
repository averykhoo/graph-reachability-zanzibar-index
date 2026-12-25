cd /tmp/claude-0/s/625499367457/scratchpad/notes/fast-fix; while ! grep -q Q2DONE fuzz.log; do sleep 5; done
export GLUE_WHOLE=1 TMO=2400
rt() { sed "s#nice timeout#nice timeout#" ../fast-proto/rt.sh > rt.sh; bash rt.sh "$@"; }
rt wtff-base tests/test_tk349_scope_fuzz.py tests/test_tk349_named_scopes.py tests/test_processor.py tests/test_matrix.py tests/test_tk312_scc_cascade.py tests/test_tk312_scc_solve.py tests/test_lookup_oracle.py tests/test_reg17_closure_fanout_cap.py tests/test_tk111_path_count_bound.py --tb=line > t1.log 2>&1
SEAM_BOUND=5 rt wtff-base tests/test_tk349_scope_fuzz.py tests/test_hypothesis.py tests/test_tk311_atlassian_fixtures.py --tb=line > t2.log 2>&1
rt wtff-base tests/test_hypothesis.py tests/test_tk311_atlassian_fixtures.py --tb=line > t3.log 2>&1
ZFS=ref rt wtff-ref tests/test_lookup_oracle.py tests/test_matrix.py --tb=line > t4.log 2>&1
ZFS= rt wtff-ref tests/test_lookup_oracle.py --tb=line > t5.log 2>&1
echo Q3DONE >> t5.log
