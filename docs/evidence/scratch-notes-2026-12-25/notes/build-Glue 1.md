# build-Glue 1 (TK-349 step 1), worktree wtglue
- plan: commit A = dead-node barrier + test; commit B = scopes. Own-leaf names not capped (shipped never capped them), joint scopes capped at 64. Seam `_joint_scope`.
- commit A done (barrier). Step 1 coded in processor.py; tests test_tk349_named_scopes/_scope_fuzz/_scope_counts + tests/cascade_world.py. RUN counts after: open widest 6,003/302 (was 616,081/185,117); logs in "build-Glue 1"/reads.log, suite.sh -> suite.log.
- todo: suite, PG 55831, conformance, CORRESPONDENCE 7.1/7.7 + claim_rot --generate, evidence json, plan header, commit B.
- RUN count.py: 12 open-world row digests equal the shipped ones in build-Design/count-open.txt level 0
- commit B done; all green
