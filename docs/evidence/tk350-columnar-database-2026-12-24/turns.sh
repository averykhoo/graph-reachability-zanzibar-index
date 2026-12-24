# Sizes after loading, then every database in turn in the same minutes (turns.txt). Same variables as safety.sh.
cd "$(dirname "$0")"; W=$TK350_WORK; M="$P -m benchmarks.columnar_db_probe"; w=scoped-1000u-1000i; B=$TK350_WORLDS/$w/base.sqlite; T=postgresql+psycopg2://postgres@127.0.0.1:55931
CHPID=$(pgrep -f "config-file=$TK350_CH/r1/config" | tail -1); curl --noproxy '*' -s 127.0.0.1:55961 -d 'create database if not exists w1000'
for x in setb lake lake3 today; do psql -q -h 127.0.0.1 -p 55931 -U postgres -c "drop database if exists $x" -c "create database $x" 2>/dev/null; done
rm -rf $W/team/lake $W/1000i/lake      # files of a dropped catalog stay on disk
$M load $TK350_WORLDS/team-1000u-m0.01/base.sqlite $W/team "lake:$PGDSN dbname=lake3" | sed 's/^/team world /'
S=(sqlite "pg:$PGDSN dbname=setb" duckdb ch:55961:$CHPID:w1000 "lake:$PGDSN dbname=lake")
for d in "${S[@]}"; do $M load $B $W/1000i "$d"; done
$P -c "from benchmarks.columnar_db_probe import pg_copy; from pathlib import Path; pg_copy(Path('$B'),'$T/today')"
echo "== turns $(date +%T) load $(cat /proc/loadavg)"
$M turns $B $W/1000i today "today:$T/today" "${S[@]}"
echo "== done $(date +%T) load $(cat /proc/loadavg)"
