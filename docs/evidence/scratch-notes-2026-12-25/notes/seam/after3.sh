cd /tmp/claude-0/s/625499367457/scratchpad/notes/seam
while ! grep -q ALLDONE runs/f4.sum 2>/dev/null; do sleep 5; done
echo "== 7000 80 bound 50000" >> eq/pgall.txt; bash pgside.sh 7000 80 pf1 >> eq/pgall.txt 2>&1
echo "== 7100 60 BOUND=1" >> eq/pgall.txt; BOUND=1 bash pgside.sh 7100 60 pf2 >> eq/pgall.txt 2>&1
echo "== 7200 60 BOUND=3 CAP=6 PATHS=3" >> eq/pgall.txt; BOUND=3 CAP=6 PATHS=3 bash pgside.sh 7200 60 pf3 >> eq/pgall.txt 2>&1
echo ALLDONE >> eq/pgall.txt
