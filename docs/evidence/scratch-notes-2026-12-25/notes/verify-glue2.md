# verify-Glue 2 started; worktree vglue2 at 37303b1; PG port 55856; harness tri.py
DONE. Code: 0 differences (513,570 oracle facts, 1,245 batches, 146 schemas). 24 counts match. Suites, PG leg, conformance green.
Verdict FAIL on one major: mutant "neg pooled over parents" (sab.py 3) gives a stale ALLOW (w3.py m) but 138+97+602 tests and all 1291 conformance tests stay green.
Fix: one witness: two folders under doc:d, both user:* but not blocked, a blocked in one only.
