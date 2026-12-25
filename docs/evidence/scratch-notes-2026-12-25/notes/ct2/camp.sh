cd $(dirname $0)
for i in 2 3 4 5 6 7 8 9; do for m in own graph src own2; do
 ./run.sh t2.py pg:c $i 9 $m; 
 [ $((i%2)) = 0 ] && ./run.sh t2.py $PWD/r1.db $i 9 $m
 [ $((i%4)) = 1 ] && ./run.sh t2.py $PWD/r1.db $i 9 $m nowal
done; done
echo CAMPDONE
