C=$TK350_WORLDS; W=$TK350_WORK;     # as run on 2026-12-24 with a server that is gone (its process id is in the ch: names)
 M="$P -m benchmarks.columnar_db_probe"
B3=$C/scoped-1000u-300i/base.sqlite; B1=$C/scoped-1000u-1000i/base.sqlite; X="pg:host=127.0.0.1 port=55931 user=postgres dbname"; T=postgresql+psycopg2://postgres@127.0.0.1:55931
r(){ echo "-- $1 $2 $3 $(date +%T) $(cut -c1-5 /proc/loadavg)"; timeout ${5:-400} $M $1 $([ $2 = 300i ] && echo $B3 || echo $B1) $W/$2 "$3" $4 2>&1 | tail -8; }
r reads 300i ch:55941:10353:w300
r writes 300i "$X=seta"
r writes 1000i sqlite; r writes 1000i "$X=setb"; r writes 1000i duckdb; r writes 1000i ch:55941:10353:w1000
r reads 1000i sqlite; r reads 1000i "$X=setb"; r reads 1000i duckdb; r reads 1000i ch:55941:10353:w1000; r today-reads 1000i sqlite; 
r today-writes 300i sqlite 1 600
r today-writes 300i $T/todaya 1 600
r today-reads 1000i $T/todayb
echo ALLDONE
