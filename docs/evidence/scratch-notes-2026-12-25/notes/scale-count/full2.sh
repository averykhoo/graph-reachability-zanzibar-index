cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-count
for s in 0.05 0.2 0.8; do ./run.sh count.py confluence open 1.0 1000 cfs-$s.pkl restricted_share=$s > cfs-$s.c.log 2>&1; ./run.sh stats.py cfs-$s.pkl cfs-$s.json blocks=60 people=5 > cfs-$s.s.log 2>&1; ./run.sh shape.py cfs-$s.pkl cfs-$s.json > /dev/null 2>&1; done
for x in jo js cf jt; do ./run.sh shape.py $x-1.0.pkl $x-1.0.json > $x.h.log 2>&1; done
for x in jo js cf jt; do ./run.sh stats.py $x-1.0.pkl $x-1.0b.json blocks=800 people=16 roar=0 > $x-1.0b.s.log 2>&1; done
echo ALLDONE2
