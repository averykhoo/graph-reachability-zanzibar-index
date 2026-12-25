. /tmp/claude-0/s/625499367457/scratchpad/notes/blockfix/env.sh; L=$N/camp3.log; on base
r() { echo "\$ $*" | sed "s#$F/##; s#$PY##" >> $L; (timeout 580 env "$@") >> $L 2>&1 || echo "RC $? : $*" >> $L; }
r SECS=200 $PY $F/fuzz3.py 83000 9999

r DSN=postgresql+psycopg2://postgres@127.0.0.1:56713/fz SECS=100 $PY $F/fuzz3.py 84000 9999
r SEAM_SAB=midway SECS=60 $PY $F/fuzz3.py 80030 20
on ref; export ZFS=ref; r SHIP=0 SECS=80 $PY $F/fuzz3.py 85000 9999
echo DONE >> $L
