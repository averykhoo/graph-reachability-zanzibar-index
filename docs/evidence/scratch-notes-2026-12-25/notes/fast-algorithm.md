# fast-algorithm: running note (2026-12-25)
- worktree /tmp/claude-0/s/625499367457/scratchpad/wtfa, detached at 09d40e5 (wt/glue3 head, step 3a built). To remove when done.
- READ: plan doc all sections, redesign corrections, tk350 sections 1-4, processor.py::_run_cascade, ::_solve_scc, ::_record_answers.
- Question chosen for a prototype: is the over-delete of a recursive component needed when the DATA (page tree) has no cycle?
  Prototype = private patch of _solve_scc (topo.py): solve the region by strongly connected parts of the key graph, in order;
  a part of one key without a self-loop is reconciled once, in place, only if scheduled or a predecessor changed; only a
  cyclic part is cleared and iterated.
- scripts: fast-algorithm/topo.py, conf2.py, plugin.py
- RUN conf2.py (SQLite, head 09d40e5): rows identical to the shipped solve in all 10 writes at 100 people / 40 pages;
  move a page 17,552 statements -> 64; outbox rows written = edge rows that differ, in every write, with the prototype.
- RUN tests with the prototype: 113 passed, 1 failed (the one-pass sabotage pin on a chain, to re-aim); recursive hypothesis 4 passed.
- RUN sabotage 'nocycle': 16 failed, 22 passed (38 tests). Sabotages 'reverse' and 'nodirty' and a twin fuzz: running.
- RUN twin fuzz: 38 seeds, 950 batches, 0 differences (twin-60x25.out). Sabotages reverse / nodirty: 6 failed, 32 passed each (sab-*.log).
- RUN conf2 now 100/121 and topo 100/121, 300/40: digests equal; outbox rows = edge rows that differ in all 30 prototype rows.
- Report: fast-algorithm/report.md. Worktree wtfa removed. No commit, no source change.
