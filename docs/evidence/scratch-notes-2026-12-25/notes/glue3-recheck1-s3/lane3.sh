. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-recheck1-s3/env.sh; Q=$N/lane3.txt
j(){ l=$1; shift; "$@" > $N/$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/$l.log)" >> $Q; }
while pgrep -f lane2.sh >/dev/null; do sleep 3; done
j h1 $PY $N/h.py 5 45
j hpg env DSN=$PGD/h $PY $N/h.py 100 118
j sab $PY $N/sab.py
echo done >> $Q
