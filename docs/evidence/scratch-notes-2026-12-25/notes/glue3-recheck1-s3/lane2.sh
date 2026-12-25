. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-recheck1-s3/env.sh; Q=$N/lane2.txt
j(){ l=$1; shift; "$@" > $N/$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/$l.log)" >> $Q; }
/usr/lib/postgresql/16/bin/createdb -h 127.0.0.1 -p 55936 -U postgres h
/usr/lib/postgresql/16/bin/createdb -h 127.0.0.1 -p 55936 -U postgres c
export DSN=; j conc env DSN=$PGD/c $PY $N/conc.py 0 24
j hpg env DSN=$PGD/h $PY $N/h.py 100 118
unset DSN
j h1 $PY $N/h.py 5 45
j astore env PYTHONHASHSEED=0 $PY $N/astore.py new 0 25 $N/tmp/a.jsonl
j bound $PY $N/bound.py 0 14
j sab $PY $N/sab.py
echo done >> $Q
