E9 started: design = bitmap phases inside atlassian_scale_bench.py + tests/test_tk334_bitmap_bench.py
E9: bench code in, controls green at .001 sqlite+pg; f=.01 running; writing tests/test_tk334_bitmap_bench.py, then module doc (@@DOC@@), sabotage, commit
E9: tests green sqlite (39); f=.1 pg cells + f=.1 controls chain running (/tmp/claude-0/s/625499367457/scratchpad/notes/build-E9/chain.sh); sabotage via /tmp/claude-0/s/625499367457/scratchpad/notes/build-E9/sab.py; then doc estimates (@@DOC@@/@@EST@@, @@SAB@@), PG tests, neighbours, commit
E9 FINDING to report: SQLAlchemy's statement cache keeps the first id list of every distinct query shape with join_allowed (PG ~190 bytes/id); bench made a new Table per call -> 17MB/subject; fixed by functools.cache on app_table
E9 committed 384de8ebd586e23ae646525f69da21203b8ffe8d; PG stopped
