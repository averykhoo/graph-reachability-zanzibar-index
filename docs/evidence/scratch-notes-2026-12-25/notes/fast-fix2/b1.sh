. ./bench.sh true
for i in 1 2; do for w in conf 300i; do for t in before after; do b $t fast $w sqlite 3; done; done; done
for t in before after; do b $t fast 1000i sqlite 3; done
