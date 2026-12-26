cd /tmp/claude-0/s/625499367457/scratchpad/notes/seam; E=../../wtseam/docs/evidence/tk349-seam-in-src-2026-12-25
for f in eq.py cmp.py bench_store.py load.py mut.py lim.py lockleft.py alt.sh table.py; do sed "s#/tmp/claude-0/s/625499367457/scratchpad#\$S#g; s#notes/seam/##g" $f > $E/$f; done; cp res.jsonl $E/results.jsonl
