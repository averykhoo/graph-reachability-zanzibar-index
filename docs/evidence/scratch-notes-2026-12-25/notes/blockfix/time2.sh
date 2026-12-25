N=/tmp/claude-0/s/625499367457/scratchpad/notes/blockfix; . $N/env.sh; export F OLD
while ! grep -q S $N/time.done; do sleep 3; done
on base; for w in 300i conf 1000i; do $PY $N/load.py $w ""; done
export RAW=1 OUT=nine; t() { bash $N/t.sh "$@"; }
for i in 1 2 3; do for w in 300i conf 1000i; do if [ $i = 2 ]; then t new $F $w pg 3; t old $OLD $w pg 3; else t old $OLD $w pg 3; t new $F $w pg 3; fi; done; done; echo P >> $N/time.done
