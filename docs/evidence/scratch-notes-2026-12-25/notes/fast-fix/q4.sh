cd /tmp/claude-0/s/625499367457/scratchpad/notes/fast-fix; while ! grep -q Q3DONE t5.log 2>/dev/null; do sleep 5; done; U=postgresql+psycopg2://postgres@127.0.0.1:56041/fuzz
for b in 50000 5; do SEAM_BOUND=$b bash r.sh wtff-base two_writers.py $U 60; done > two.log 2>&1
A=7600 N=160; PAR=off OWC=1 bash r.sh wtff-base myfuzz.py $A $N >> fuzz.log 2>&1; echo "rc $? myfuzz $A $N PAR=off OWC=1" >> fuzz.log
bash r.sh wtff-base witness.py > witness.log 2>&1; bash r.sh wtff-ref witness_by_reference.py >> witness.log 2>&1; echo Q4DONE >> two.log
