# t.sh LABEL DIR WORLD DB REPS [KINDS]
. /tmp/claude-0/s/625499367457/scratchpad/notes/blockfix/env.sh; on ${FORMD:-base}; Q="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 56713 -U postgres -q"
if [ $4 = pg ]; then n=y_$$; $Q -c "create database $n template x$3"; $Q -d $n -c checkpoint; else n=sqlite; fi
SEAM_RAW=$RAW timeout 550 $PY $2/bench.py fast $3 $n $5 $6 2>>$N/t.err | sed "s/^{/{\"run\": \"$1\", \"raw_text\": \"$RAW\", \"load\": \"$(cut -d' ' -f1 /proc/loadavg)\", /" >> $N/${OUT:-times}.jsonl
[ $4 = pg ] && $Q -c "drop database $n"; exit 0
