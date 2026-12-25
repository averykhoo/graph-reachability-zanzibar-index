# check of graph-columnar-2026-12-24.md (script chkcol/st.py; logs chkcol/open.log, scoped.log)
FAIL. RUN open 200 issues, add_team_member 2: 616,081 statements, 613,518 outside; 608,220 of the outside ones are SELECTs on zanzibar_edge = closure reads.
RUN scoped, target 0: 117,636 / 116,815 outside / 114,854 closure SELECTs. So 'a closure that cost nothing removes only 0.4%' and 'whatever the storage' are false.
RUN sizes reproduce: 62.3 B/row; columnar ids 0.0585 (open), 0.0861 (scoped).
Side table 'still takes all 3,999 rows': every measured write has <= 22 distinct keys on its narrow side; one delta record per object would do.
Web claims checked (DuckDB, pg_duckdb, Citus, Hydra, Timescale guc.c): hold.
