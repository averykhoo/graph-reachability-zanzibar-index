started verify-E5; plugin v5plug.py, run.sh, sweep.sh
matrix sweep done: all red but star-parent (corpus never has a mentioned folder with star parent: probe 0 of 20832 differ; pre-existing) and rebuild-last (matrix never rebuilds). control green.
lookup_oracle sweep: all red (11/11)
hypothesis sweep: all red but rebuild-last (green seed 1!)
rebuild: machines rebuild non-empty bitmap 0-4 times/seed; rebuild-last green 7 seeds, rebuild-noobj red 4/7; test_bitmap_store/storage catch rebuild-last. next: guard run, base-vs-new counts
guard: BAD empty on 4 modules, all green. now base-vs-new trace compare (vE5base worktree)
traces identical base/new on 103 tests
PASS; worktrees and PG removed
