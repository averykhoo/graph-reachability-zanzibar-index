# recheck1-Design: worktree wt-recheck1 (detached 2aea430). Plan: executable scoped Lean T driver fuzz; own python fuzz incl PG.
- RUN own.py L1+scc+gone seeds 0-44: 418 batches, 432k answers vs oracle + twin rows, 0 fails. pg.py on PostgreSQL 16 L3+scc+gone: 30 batches 0 fails.
- S2.lean = executable scoped T driver (round scope, restrict, residue patch); first "BAD" was my pool (concrete user under star-only restriction), fixed.
- RUN S2.lean sab0 seeds 100-111: S1/S6/S7 in fragment 546 steps 552 scoped jobs 0 wrong vs semR; S4/S5 outside 287 steps 0 differences to unscoped. W.lean/W2.lean: per-key join red (stale ALLOW), no tuplesetRow red.
- own.py L3 seeds 300-329: 307 batches 0 fails. per-key sab stays GREEN in 546 random Lean steps; only the directed witness reddens it. Verdict PASS. worktree + pg removed.
