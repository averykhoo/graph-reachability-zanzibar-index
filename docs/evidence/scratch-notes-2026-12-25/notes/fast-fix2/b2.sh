. ./bench.sh true
export MODE=same
for w in conf:RpMAGZN 300i:RpMAG; do x=${w%:*}; b step3 ${w#*:} $x sqlite 1; b after fast $x sqlite 1; SEAM_BOUND=2000 b after-bound2000 fast $x sqlite 1; b step3 ${w#*:} $x x$x 1; b after fast $x x$x 1; SEAM_RAW=1 b after-raw fast $x x$x 1;  SEAM_RAW=1 SEAM_BOUND=2000 b after-raw-bound2000 fast $x x$x 1; done
