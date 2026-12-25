# glue3-fix1-s3: wtglue3 from 13ac403, PG port 55931. Plan: expire session on savepoint rollback (fixes major + sp4 class), path limit only for count>0, pins, tests
- fix built in core.py, sp3+sp4 clean on both DBs (x.db file for sp4 sqlite); new tests/test_tk349_savepoints.py; next pins in edge_batches, sabotages, suites, docs
- committed 8cf84dd; running a.sh (sqlite chain) in glue3f1-run, results q.txt; then PG leg, then stop PG (pg.sh stop), rm clones
DONE 8cf84dd: tests/ 6424 passed 20 skipped; PG leg 1034+4 skipped; conformance 1291; hyp 777/4242 106 each. PG and clones deleted
