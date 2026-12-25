# recheck1-Glue 2: worktree recheck1-glue2 (c1128f0), sabotage copy recheck1-glue2-sab, PG 55856; harness adapted from verify-glue2
tri 5010-5090: 68 schemas 0 diff; recount 24 exact; big sqlite ok. nest.py 6100-6240: 1 "diff" seed 6227: only per-call changed flag differs (old gone-userset fallback did a full reconcile one round earlier); rows/outbox/answers equal -> minor
mutant 1 (union of stars, intersection of neg) survives 86 tests; w4.py m = stale ALLOW; checking wider suites (q5)
DONE: PASS, two minors (mutant stars-union/neg-intersection unpinned; per-call changed flag seed 6227). All suites+PG green.
