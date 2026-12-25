E4 time/failure RECHECK of fed0d07. worktree /tmp/claude-0/s/625499367457/scratchpad/chkT; PG port 55617; harness here (ct2/). read all code; plan: faults(t1) races multi-process(t2) build races(t3) creation(t4) snapshots(t5)
t1 lite: 1.47M facts 1696 faults ok. t2 camp running (camp.log). FOUND: verify() false InvariantViolation when a TupleSource/graph Store writes between its catch-up and 2nd snapshot (v1.py repro)
t2 campaign: 1.14M facts pg+lite, 0 wrong reads, only verify false alarm
t3 pg 360 rounds 0 stale; deadlock (minor, new lock-order inversion) build/adopt vs first Store open: t5
t4 t6 h6 race2 fine. doing h2 rerun, sabotage, suites
t1 pg 819k facts 1502 faults ok (+seed0). sabs M2,M4,M5 red
suites green (2441 lite, 504 pg); cleaned; verdict PASS with minors
