. /tmp/claude-0/s/625499367457/scratchpad/notes/recheck1-glue2/env.sh
t(){ l=$1; shift; $PY -m pytest -c pytest.ini "$@" -q -p no:cacheprovider --tb=short > $N/q_$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/q_$l.log)" >> $N/queue5.txt; }
cd tests
A=$(ls test_tk349*.py test_processor.py test_cascade*.py test_tk312*.py test_outbox*.py test_matrix.py test_parity_engine.py test_residue_ref_index.py test_stored_cache_scope.py test_reg*.py test_tk118*.py test_tk139*.py test_tk154*.py test_tk155*.py test_tk79*.py test_tk347*.py test_tk342*.py test_backfill_enumeration.py test_invariants*.py test_i14*.py test_tk3_*.py | sed 's#^#tests/#')
C=$(ls test_connectedstore*.py test_tk321*.py test_tk311*.py test_tk345*.py test_tk341*.py test_tk339*.py test_blind*.py test_claim_rot_gate.py test_tk169*.py test_refused_shape_comments.py | sed 's#^#tests/#')
B=$(ls test_lookup*.py test_bulk_build.py test_wildcard*.py test_boolean_compile.py test_scenarios.py test_irrelevant*.py | sed 's#^#tests/#')
cd ..
t A2 $A; t C2 $C; t B2 $B
# survivor on the wider suites
W=$S/recheck1-glue2-sab; . $N/env.sh
while ! grep -q "^sab" $N/queue4.txt; do sleep 3; done
$PY - <<'P'
f='src/zanzibar/graphindex/processor.py'; s=open(f).read(); a="            shape in stars and s_id not in neg for stars, neg in ops.starred)"; assert s.count(a)==1
open(f,'w').write(s.replace(a,"            shape in stars for stars, _ in ops.starred) and any(s_id not in neg for _, neg in ops.starred)"))
P
t mut1 tests/test_tk349_scope_fuzz.py tests/test_tk349_scope_counts.py tests/test_processor.py tests/test_matrix.py tests/test_hypothesis.py tests/test_lookup_oracle.py tests/test_lookup_hypothesis.py tests/test_blind_audit_regressions.py tests/test_wildcard_property.py tests/test_bulk_build.py tests/test_scenarios.py tests/test_tk311_atlassian_fixtures.py tests/test_tk321_openfga_sample_stores.py tests/test_irrelevant_alternatives.py tests/test_star_admitting_intersection.py tests/test_parity_engine.py
$PY $N/tri.py 5010 5060 > $N/tri_mut1.log 2>&1
