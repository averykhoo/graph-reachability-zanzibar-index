. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-glue2/env.sh
while ! grep -q done4 $N/queue.txt; do sleep 5; done
cd $S/vglue2sab; export PYTHONPATH=$PWD:$PWD/src; $PY - <<'P'
f='src/zanzibar/graphindex/processor.py'; s=open(f).read(); a="            shape in stars and s_id not in neg for stars, neg in ops.starred)"; assert s.count(a)==1
open(f,'w').write(s.replace(a,"            shape in stars for stars, neg in ops.starred) and not any(s_id in neg for stars, neg in ops.starred)"))
P
$PY -m pytest -c pytest.ini formal/conformance -q -p no:cacheprovider --tb=line > $N/m3conf.log 2>&1; echo m3conf rc=$? $(tail -1 $N/m3conf.log) >> $N/queue.txt
