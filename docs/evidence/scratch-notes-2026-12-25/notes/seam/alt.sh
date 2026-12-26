#!/bin/bash
# alt.sh OUT ROUNDS: both trees in alternating order, each world, SQLite and PostgreSQL
cd /tmp/claude-0/s/625499367457/scratchpad/notes/seam; export PGPORT=$(cat pgport); B=$PWD/base; N=$(realpath ../../wtseam)
for r in $(seq $2); do for w in 300i conf 1000i; do for db in sqlite pg; do
 for t in b n n b; do [ $t = b ] && T=$B || T=$N; [ $t = b ] && D=w${w}_a || D=w${w}_b; [ $db = sqlite ] && D=sqlite
  bash bench_s.sh $T $w $D 2 2>/dev/null | grep '^{' | sed "s/^{/{\"tree\": \"$t\", \"round\": $r, /" >> $1; done; done; done; done; echo done >> $1.end
