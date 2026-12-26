chk-stream2: recheck 1 of 47ff131, started Fri Dec 25 21:36:55 UTC 2026
RUN: order bug closed on both DBs; own generator m.py: 1173+ SQLite / 338 PG worlds equal (old code: 15 of 64 differ); lookups and checks right; lifecycle 59 SQLite, 36 PG ok; breakages A-J all red.
Older fault: check() of a USERSET subject over a dense data cycle is exponential in the read path (slow.py: full cycle of 8 pages, 12 s), same with the incremental index.
Verdict PASS.
