scale-fix note: fixes in wtscale/benchmarks/closure_*.py (Ids class, reach_where table, _of_family); scripts here (py.sh, pg.sh 56211, small.sh->j02,j1,c1 logs). Checker findings 1,2 fixed in code, campaigns next, then full.sh
code committed; q.sh runs campaigns, then full size J, C, both dbs -> *.log/*.ok; then plan text (sections 2-4,6,7,10,13, new 14), evidence copy, commit, pg.sh stop, rm /var/tmp/scale-fix
11:22 J sqlite done & good; J-pg-build running; C next; then real/rebuild/checks; doc1.py applied to plan (uncommitted)
12:30 dense-name rule fixed (scan bounded by 3x answers); q2.sh reruns C2/J2 lookups after q.done
13:00 waiting: q2 (C2,J2), q3 (sab, real2), q4 (pg writes again, checks j2 c2). then fill plan sec 13/14 (doc1.py done), evidence copy, commit, cleanup
DONE, committed, PG and data removed
