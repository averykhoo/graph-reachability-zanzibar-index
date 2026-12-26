S=/tmp/claude-0/s/625499367457/scratchpad
bash $S/notes/seam/bench_s.sh ${T:-$S/wtseam} "$@" 2>&1 | sed 's/"world.*"kind"/"kind"/;s/"client.*raw/"raw/'
