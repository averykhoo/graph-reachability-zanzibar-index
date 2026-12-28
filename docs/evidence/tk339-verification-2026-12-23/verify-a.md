FROZEN 2026-12-28: a copy of an agent report of 2026-12-23; see README.md.
## baseline tests/test_outbox.py rc=0: 9 passed in 3.61s
## baseline tests/test_zz_old_outbox.py rc=0: 8 passed in 4.14s
## baseline tests/test_zz_probe.py rc=0: 3 passed in 3.70s
    PROBE old_plant store='test' [pre-commit] I10: outbox row 2 missing denormalized endpoints
    .PROBE new_plant store='test' [pre-commit] delta-scoped: outbox claims ADDED for (2 -> 1) but BFS reachability is False
    .PROBE self_pair store='test' [pre-commit] delta-scoped: closure row disagrees with direct-edge BFS for (2 -> 2): bfs=False row=True
## S1_call_removed tests/test_outbox.py rc=1: 1 failed, 8 passed in 4.44s
    E       Failed: DID NOT RAISE InvariantViolation
    tests\test_outbox.py:266: Failed
    FAILED tests/test_outbox.py::test_paranoia_runs_delta_verifier_per_commit - F...
## S1_call_removed tests/test_zz_old_outbox.py rc=0: 8 passed in 3.55s
## S1_call_removed tests/test_zz_probe.py rc=0: 3 passed in 2.80s
    PROBE old_plant store='test' [pre-commit] I10: outbox row 2 missing denormalized endpoints
    .PROBE new_plant NO RAISE
    .PROBE self_pair NO RAISE
## S2_source_reached tests/test_outbox.py rc=1: 1 failed, 8 passed in 2.46s
    E       Failed: DID NOT RAISE InvariantViolation
    tests\test_outbox.py:225: Failed
    FAILED tests/test_outbox.py::test_self_pair_is_reachable_only_through_a_cycle
## S3_self_never tests/test_outbox.py rc=1: 1 failed, 8 passed in 3.39s
    E       zanzibar.graphindex.invariants.InvariantViolation: delta-scoped: closure row disagrees with direct-edge BFS for (2 -> 2): bfs=False row=True
    FAILED tests/test_outbox.py::test_self_pair_is_reachable_only_through_a_cycle
## W1_watermark_past_rows tests/test_outbox.py rc=1: 1 failed, 8 passed in 3.88s
    E       Failed: DID NOT RAISE InvariantViolation
    tests\test_outbox.py:266: Failed
    FAILED tests/test_outbox.py::test_paranoia_runs_delta_verifier_per_commit - F...
## W2_no_claim_check tests/test_outbox.py rc=1: 2 failed, 7 passed in 3.80s
    E       Failed: DID NOT RAISE InvariantViolation
    tests\test_outbox.py:191: Failed
    E       Failed: DID NOT RAISE InvariantViolation
    tests\test_outbox.py:266: Failed
    FAILED tests/test_outbox.py::test_delta_verifier_catches_false_removal_claim
    FAILED tests/test_outbox.py::test_paranoia_runs_delta_verifier_per_commit - F...
Traceback (most recent call last):
  File "C:\Users\user\PycharmProjects\graph-reachability-zanzibar-index\.scratch\tk339\va\run.py", line 22, in <module>
    assert orig.count(a)==1,(n,orig.count(a)); b=orig.replace(a,c)
           ^^^^^^^^^^^^^^^^
AssertionError: ('W3_adj_uses_closure_rows', 3)
  File "C:\Users\user\PycharmProjects\graph-reachability-zanzibar-index\.scratch\tk339\va\run2.py", line 19
    for t in ['tests/test_outbox.py']+(['tests/test_zz_probe.py'] if n in('baseline',        log=out/f'{n}-{pathlib.Path(t).stem}.log'
                                                                         ^
SyntaxError: '(' was never closed

# second sweep (first aborted on W3 anchor)
## baseline tests/test_outbox.py rc=0: 9 passed in 1.71s
## baseline tests/test_zz_probe.py rc=0: 2 passed in 1.09s
    PROBE self-pair at commit cycle= False store='test' [pre-commit] delta-scoped: closure row disagrees with direct-edge BFS for (2 -> 2): bfs=False row=True
    .PROBE self-pair at commit cycle= True store='test' [pre-commit] I2: direct-edge cycle through node ids 2 <- 1
## W3_adj_uses_closure_rows tests/test_outbox.py rc=1: 1 failed, 8 passed in 1.63s
    E       Failed: DID NOT RAISE InvariantViolation
    tests\test_outbox.py:225: Failed
    FAILED tests/test_outbox.py::test_self_pair_is_reachable_only_through_a_cycle
## W4_no_row_check tests/test_outbox.py rc=1: 1 failed, 8 passed in 2.09s
    E       Failed: DID NOT RAISE InvariantViolation
    tests\test_outbox.py:173: Failed
    FAILED tests/test_outbox.py::test_delta_verifier_catches_seeded_closure_bug
## W5_seen_before_dst tests/test_outbox.py rc=1: 1 failed, 8 passed in 2.93s
    E       zanzibar.graphindex.invariants.InvariantViolation: delta-scoped: closure row disagrees with direct-edge BFS for (2 -> 2): bfs=False row=True
    FAILED tests/test_outbox.py::test_self_pair_is_reachable_only_through_a_cycle
## baseline_after tests/test_outbox.py rc=0: 9 passed in 1.48s

# Verdict
1 CONFIRMED. 2 CONFIRMED. 3 REFUTED on one docstring clause: "at commit I2 fires first" is true only
for the real-cycle plant; the no-cycle plant at commit raises the delta-scoped error (probe above).
No assertion weakened. invariants.py restored; git status shows only tests/test_outbox.py.
