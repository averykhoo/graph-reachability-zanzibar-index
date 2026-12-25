# fast-fix running note (2026-12-25)
- READ: plan, seam.py, glue.py, the check's scripts
- WROTE fixes for findings 1,2,4,5 in seam.py/glue.py (sizes/page/held/mentioned/wide/cut/step), limits.py; RUN: all four fixed, limits.log; fuzz 100..139 at bound none/1/30 0 wrong
- doing: forget nodes+flips too so memory is bounded; next: by-ref lookup batch (readcost, lp.py), bench both DBs, plan text
- RUN finding 3: cause is NOT _untainted_reverse_userset_keys but every candidate check rereading stored parents; opening the two cascade memos for one lookup: by-ref 235 vs shipped 940 (conf), 286 vs 590 (300i)
- RUN bench.jsonl DONE both DBs (before = 4a2e106 vs after): fixes cost +1..9 statements, ~5-10% CPU. PG in pgdir, port 56041, delete at the end. q2.sh running: same digests, limits, fuzz, tests
- DONE: committed, PG stopped and deleted, wtff-* removed
