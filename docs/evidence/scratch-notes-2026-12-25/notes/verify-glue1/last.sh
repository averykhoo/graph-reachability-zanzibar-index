. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue1/env.sh
( for f in confluence:10:35 jira:0:25 userset_over_derived:0:15 heterogeneous_tupleset:0:15 github:0:10; do IFS=: read a b c <<< $f; $PY $N/real.py tests/fga_schemas/$a.fga $b $c; done ) > $N/real.log 2>&1
cd $S/vglue1sab; export PYTHONPATH=$PWD:$PWD/src ANYTREE=1
$PY - <<'P'
p='src/zanzibar/graphindex/processor.py'; s=open(p).read(); a="            if len(nodes) == len(changed):\n"; assert s.count(a)==1; open(p,'w').write(s.replace(a,"            if True:\n"))
P
$PY $N/harness2.py txn 1000 1050 > $N/h_sab12.log 2>&1; git checkout -q -- src
echo done >> $N/last.done
