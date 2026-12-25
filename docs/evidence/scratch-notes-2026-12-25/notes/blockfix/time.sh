N=/tmp/claude-0/s/625499367457/scratchpad/notes/blockfix; . $N/env.sh; export F OLD
t() { bash $N/t.sh "$@"; }
export RAW= OUT=kill
for i in 1 2 3 4 5 6 7 8; do if [ $((i%2)) = 1 ]; then t old $OLD 1000i sqlite 5 widest; t new $F 1000i sqlite 5 widest; else t new $F 1000i sqlite 5 widest; t old $OLD 1000i sqlite 5 widest; fi; done; echo K >> $N/time.done
export OUT=nine
for i in 1 2 3; do for w in 300i conf 1000i; do if [ $i = 2 ]; then t new $F $w sqlite 3; t old $OLD $w sqlite 3; else t old $OLD $w sqlite 3; t new $F $w sqlite 3; fi; done; done; echo S >> $N/time.done
