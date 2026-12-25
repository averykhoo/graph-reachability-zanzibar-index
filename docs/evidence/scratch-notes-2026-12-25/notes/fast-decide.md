# fast-decide (2026-12-25) running note
- worktree wtfastglue, branch wt/fastglue from wt/glue3 13ac403. Deliverable: docs/tk349-fastest-glue-plan-2026-12-25.md
- READ all: tk349 plan (489 lines), full-size plan (190), three reports, redesign corrections, mem.py (flush, prefetch, hooks), patch1.py head.
- READ code 13ac403: processor.py::_solve_scc counts ALL nodes of the store per solve (site-sized statement); core.py::_closure_rows already two id lists;
  _keys_referencing is batched by ids but still fetches every recording object. RUN: grep -c 'Edge\.' = core 54, wildcard 16, invariants 10, processor 10 (90 lines; the full-size plan counted 67 at b15243b).
- Settled: write buffer (profile yes, algorithm no) -> yes, but as the seam's overlay, sent at the end of each write CALL (not at commit), row cap, no SQL on pairs outside the seam.
- Settled: ordered solve before step 4; 3b not built separately; by reference replaces TK-351; fused / compiled read / fold / new-object path / INSERT..SELECT rejected.
- Nothing run beyond greps; no PostgreSQL started.
- committed 113f955 on wt/fastglue; lint clean, 38 doc tests passed
