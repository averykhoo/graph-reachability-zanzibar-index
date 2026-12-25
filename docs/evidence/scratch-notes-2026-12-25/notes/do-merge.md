do-merge note, started 2026-12-24
3 merges committed; next: gaps a-f + HA tests over E7/E8
tests written via notes/do-merge-e1.py; run with do-merge-t.sh; next sabotage
PG 56011 running: do-merge-pg.sh stop AT END
sabotage: do-merge-sab.py -> do-merge-sab-{lite,pg}.out
evidence written; next: commit tests, floors, full runs (lite+pg)
full run: do-merge-full.sh -> do-merge-full.out
waiting for full run, then commit tests + floors, stop PG, rm copy
DONE, PG stopped, all committed
