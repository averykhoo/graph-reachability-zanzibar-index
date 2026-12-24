C=$TK350_WORLDS; W=$TK350_WORK;     # as run on 2026-12-24 with a server that is gone (its process id is in the ch: names)
 M="$P -m benchmarks.columnar_db_probe"
B3=$C/scoped-1000u-300i/base.sqlite; B1=$C/scoped-1000u-1000i/base.sqlite; X="pg:host=127.0.0.1 port=55931 user=postgres dbname"; T=postgresql+psycopg2://postgres@127.0.0.1:55931
r(){ echo "-- $1 $2 $3 $(date +%T) $(cut -c1-5 /proc/loadavg)"; timeout ${5:-400} $M $1 $([ $2 = 300i ] && echo $B3 || echo $B1) $W/$2 "$3" $4 2>&1 | tail -8; }
r today-writes 300i sqlite 1 900 &
for w in 300i 1000i; do [ $w = 300i ] && { q=seta; k=w300; } || { q=setb; k=w1000; }
 for d in sqlite "$X=$q" duckdb ch:55941:10353:$k; do r load $w "$d"; r writes $w "$d"; done
 for d in sqlite "$X=$q" duckdb ch:55941:10353:$k; do r churn $w "$d"; done
done
wait; pg(){ $P -c "from benchmarks.columnar_db_probe import pg_copy; from pathlib import Path; pg_copy(Path('$1'),'$T/$2')"; }
pg $B3 todaya; r today-writes 300i $T/todaya 1 900;
echo ALLDONE
