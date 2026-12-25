. ./bench.sh true
export SEAM_RAW=1
for i in 1 2; do for w in conf 300i; do for t in before after; do b $t fast $w x$w 3; done; done; done
