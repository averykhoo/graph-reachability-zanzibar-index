# Every safety run, output recorded in safety.txt. Needs P (python with duckdb), TK350_WORLDS, TK350_WORK, TK350_CH, TK350_CHBIN, PGDSN (without dbname),
# ClickHouse replicas on 55961 and 55971 (config in ch_config.xml).
cd "$(dirname "$0")"; r(){ echo "== $* | $(date +%T) load $(cut -c1-5 /proc/loadavg)"; timeout 290 $P "$@" 2>&1 | tail -20; }
db(){ psql -q -h 127.0.0.1 -p 55931 -U postgres -c "drop database if exists $1" -c "create database $1" 2>/dev/null; }
r safety.py lock; r quack.py server
r crash.py run duckdb
db lk_crash; r crash.py run "lake:$PGDSN dbname=lk_crash"
r chsafe.py
r crash.py run ch
r sab.py
for s in 1 2 3; do r -m benchmarks.columnar_db_probe history sqlite $s 20; r -m benchmarks.columnar_db_probe history duckdb $s 20; done
for s in 1 2; do db lk_h; r -m benchmarks.columnar_db_probe history "lake:$PGDSN dbname=lk_h" $s 20; db lk_p; r -m benchmarks.columnar_db_probe history "pg:$PGDSN dbname=lk_p" $s 20; done
CHPID=$(pgrep -f "config-file=$TK350_CH/r1/config" | tail -1)
for s in 1 2; do r -m benchmarks.columnar_db_probe history ch:55961:$CHPID:default $s 20; done
