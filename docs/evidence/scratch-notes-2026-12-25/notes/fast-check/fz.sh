cd /tmp/claude-0/s/625499367457/scratchpad/wtfastchk-base; F=../notes/fast-check/myfuzz.py
PAR=off /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python $F 1000 150
PAR=full /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python $F 2000 25
PAR=off OWC=1 /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python $F 3000 50
PAR=off MAXP=2 /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python $F 4000 40
PAR=residue FAN=4 /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python $F 5000 30
PAR=off SEAM_BOUND=2 /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python $F 6000 30
echo FZDONE
