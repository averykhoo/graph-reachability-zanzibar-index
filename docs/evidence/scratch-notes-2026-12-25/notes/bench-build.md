# bench-build notes (2026-12-25)
- Branch wt/bench, worktree scratchpad/wtbench, base b415167. PG port 56311.
- Design: new module benchmarks/full_scale.py (a supervisor + one process per stage), entered through atlassian_scale_bench --mode full / report-full.
- Why separate processes: clean RSS per stage, a killed build leaves a record, clients are separate anyway.
- done 5847319053874389d031ce1b22ed9871cc215620; sabotage list notes/bench-sab.py, PG stopped and deleted
