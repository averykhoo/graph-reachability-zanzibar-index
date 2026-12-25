# glue3-recheck1-s3: worktrees wt-rc1s3 (8cf84dd), wt-rc1s3-old (229a5d9); PG 55936 pg.sh
- sp3/sp4 (RUN) clean on new, old shows stale ALLOW; own harness g.py h.py seeds 0-4 clean; next run chain
- conc (2 writers + undone savepoints) 22 schemas, astore 18 schemas clean; lane3 = h1 hpg sab; lane1 = tests
- h1 (sqlite 33 schemas) hpg (14) clean; edge.py exact limits clean sqlite; FINDING minor: Edge in _ROW_CLASSES needed (h.py DROP=Edge crashes) but unpinned by repo tests; Residue/ResidueRef unneeded seen
- recount matches (sqlite statements+digests equal; PG single person not slower); sab: green = Edge/Residue/ResidueRef classes, removals-before-adds; waiting: lane1 tests4,5 hyp conf, lane5 pgleg
DONE: PASS, minors only. worktrees, clone, PG removed
