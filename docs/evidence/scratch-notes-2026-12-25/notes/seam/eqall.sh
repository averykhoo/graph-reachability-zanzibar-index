cd /tmp/claude-0/s/625499367457/scratchpad/notes/seam
r() { echo "== $*" >> eq/all.txt; env ${@:4} bash sidebyside.sh $1 $2 $3 >> eq/all.txt 2>&1; }
r 5100 150 f1 BOUND=1
r 5300 150 f2 BOUND=2
r 6000 300 f3
r 5500 150 f4 BOUND=3 CAP=6 PATHS=3
r 5700 100 f5 BOUND=5 PARANOIA=full
r 5900 100 f6 BOUND=1 PARANOIA=off STEPS=20
echo ALLDONE >> eq/all.txt
