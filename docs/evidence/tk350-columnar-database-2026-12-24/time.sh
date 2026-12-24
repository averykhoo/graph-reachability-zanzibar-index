C=$TK350_WORLDS; W=$TK350_WORK;     # as run on 2026-12-24 with a server that is gone (its process id is in the ch: names)
 M="$P -m benchmarks.columnar_db_probe"
w=$1; q=$2; t=$3; k=$4; B=$C/scoped-1000u-$w/base.sqlite; PGS="pg:host=127.0.0.1 port=55931 user=postgres dbname=$q"; PGT=postgresql+psycopg2://postgres@127.0.0.1:55931/$t
echo "== reads $w $(date +%T) $(cat /proc/loadavg)"
for d in "today-reads sqlite" "today-reads $PGT" "reads sqlite" "reads $PGS" "reads duckdb" "reads ch:55941:10353:$k"; do echo "-- $d"; $M ${d%% *} $B $W/$w "${d#* }"; done
echo "== writes $w $(date +%T) $(cat /proc/loadavg)"
for d in "writes sqlite" "writes $PGS" "writes duckdb" "writes ch:55941:10353:$k"; do echo "-- $d"; $M ${d%% *} $B $W/$w "${d#* }"; done
echo "== done $(date +%T) $(cat /proc/loadavg)"
