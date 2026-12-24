# After turns.sh, on its databases: bytes to disk of one new issue, counted the same way everywhere, then 200 small writes (bytes.txt).
cd "$(dirname "$0")"; W=$TK350_WORK; M="$P -m benchmarks.columnar_db_probe"; B=$TK350_WORLDS/scoped-1000u-1000i/base.sqlite; B3=$TK350_WORLDS/scoped-1000u-300i/base.sqlite
CHPID=$(pgrep -f "config-file=$TK350_CH/r1/config" | tail -1); T=postgresql+psycopg2://postgres@127.0.0.1:55931
r(){ echo "== $* | $(date +%T) load $(cut -c1-5 /proc/loadavg)"; "$@" 2>&1 | tail -4; }
for d in sqlite "pg:$PGDSN dbname=setb" duckdb ch:55961:$CHPID:w1000 "lake:$PGDSN dbname=lake"; do r $M writes $B $W/1000i "$d" 3 add_ordinary_issue; done
psql -q -h 127.0.0.1 -p 55931 -U postgres -c "drop database if exists lake" -c "create database lake"; rm -rf $W/1000i/lake
for d in duckdb "lake:$PGDSN dbname=lake"; do r $M load $B $W/1000i "$d"; r $M churn $B $W/1000i "$d"; done
psql -q -h 127.0.0.1 -p 55931 -U postgres -c "drop database if exists today" -c "create database today"
$P -c "from benchmarks.columnar_db_probe import pg_copy; from pathlib import Path; pg_copy(Path('$B3'),'$T/today')"
mkdir -p $W/300i; for d in sqlite $T/today; do r $M today-writes $B3 $W/300i $d 1 add_ordinary_issue; done
r $P dsize.py; echo ALLDONE
