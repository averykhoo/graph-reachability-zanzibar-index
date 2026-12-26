Fri Dec 25 19:48:43 UTC 2026 start fix1-stream: order inside one object
reproduced: 8 red with new 'helpers' family + 6-name test (sqlite). repairing: static order per type (_reading_order), strict read, _SHARED_SETS constant
fix + tests + 4 new sabotages done, all red/green as wanted. NEXT campaign (g.py worlds + helpers), PG, bench, docs, floors, suites, commit
PG mine: /var/tmp/fix1-stream port 47823; stop: su postgres -c '/usr/lib/postgresql/16/bin/pg_ctl -D /var/tmp/fix1-stream/d -m fast stop'; rm -rf /var/tmp/fix1-stream
campaigns: sqlite 376+361, pg 101+109 worlds, 0 different; speed equal; deep chain RecursionError in both builders (older, read path). Running verify.sh pg -> notes/fix1-stream/pgleg.log; NEXT docs/evidence/floors/records/suite/commit
docs, evidence, pins done; waiting for pg leg
verify.sh pg PASSED 1514+4 skipped, 1254 on server; PG stopped+deleted; NEXT floors, sqlite modules, records, commit
DONE: committed 47ff131, PG deleted
