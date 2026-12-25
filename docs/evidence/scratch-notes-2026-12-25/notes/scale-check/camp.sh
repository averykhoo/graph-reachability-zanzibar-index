D=/tmp/claude-0/s/625499367457/scratchpad/notes/scale-check
OUTB=3 INB=3 bash $D/py.sh $D/h.py 100 500 > $D/c33.log 2>&1
OUTB=4 INB=2 bash $D/py.sh $D/h.py 500 700 > $D/c42.log 2>&1
OUTB=6 INB=5 bash $D/py.sh $D/h.py 700 850 > $D/c65.log 2>&1
