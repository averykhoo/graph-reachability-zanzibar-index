fix1-E9 started: landed() check per write, held-writes control, freshness probe, instrument tests, Stmts without BEGIN/SET TRANSACTION
tests green on sqlite (49); running mut.py, then sab.py matrix, PG, controls .001, f=.01, docs of sabotage in test docstring, commit
ctl.sh running (controls .001/.01 both dbs); then final tests lite+pg, neighbours, lint, commit, pg.sh stop
committed, PG stopped
