Checker E4 time/failure part. worktree scratchpad/chkE4time (detached b110c436). PG port 55617. Read all code; writing harness in notes/ck_*.py
h1 (faults at statements/lines on own writes, 6 seeds): pg green 55610 facts
h2 (writer let in at every statement of each read, rebuilds, graph follower): pg 0-18, lite 0-8 green, ~230k facts. h1 lite green 56k
h3 races (own writers / graph writers + readers + rebuild + catch_up threads): pg and lite green. next h4 targeted, h5 follower faults, sabotage, suite
h4: PG build_index racing BitmapStore revoke -> graph Store stale ALLOW lag 1 (build_index takes no source lock); first-open race IntegrityError on SQLite; h5 ok
h6: natural race repro stale ALLOW (27 of ~100); fix lock_source in _build_index tried in chkE4fix
suites green (lite 708, pg 248). mutants surviving builder tests on sqlite: m1 m2 (races) m7 m8 m9 ; pg pending in sab.pg
DONE
