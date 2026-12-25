# merge note
- worktree wtmerge on wt/merge from 1200a17
- merge 1 (wt/glue): conflict docs/spec-deviations.md only, both kept, newest first
- merge 2 (wt/glue4): conflicts spec-deviations (both kept), anchor pin (regenerated after reading rows of _map_deltas_to_keys, _remove_edge_locked, _paths_below), core.py import block (union: main's literal_column + glue4's names)
- merge 3 (wt/bench): see log
wit rc=0 37 passed, 7 deselected in 42.87s
lock rc=0 5 passed, 20 deselected in 11.03s
lock-sab rc=1 1 failed, 4 passed, 20 deselected in 9.17s
lite1 rc=0 706 passed in 1554.23s (0:25:54)
wit-sab rc=1 1 failed, 43 passed in 93.52s (0:01:33)
- wt/bench failed ruff (F841, B007, B023 in benchmarks/full_scale.py): fixed, lint rc 0
pg1 rc=0 382 passed in 1963.82s (0:32:43)
bench-lite rc=0 43 passed in 79.03s (0:01:19)
records rc=0
lean rc=0
conf rc=0 132 passed in 50.22s
readers rc=0 987 passed in 762.21s (0:12:42)
- DONE at ad26cc0; OWED: wt/glue3 beyond 13ac403 (8cf84dd savepoint repair) once its check passes; MIN_PG_ON_SERVER from CI (est. 1084)
sv-lite rc=0 9 passed in 34.05s
sv-pg rc=0 9 passed in 45.87s
sab-lite rc=1 1 failed, 8 passed, 19 warnings in 27.93s
sab-pg rc=1 1 failed, 8 passed in 42.07s
sab-lite rc=1 1 failed, 8 passed, 19 warnings in 27.59s
sab-pg rc=1 1 failed, 8 passed in 40.13s
g3-lite rc=0 187 passed in 319.53s (0:05:19)
g3-pg rc=0 212 passed in 546.83s (0:09:06)
- glue3 merged; head a0832ad; push held by coordinator
