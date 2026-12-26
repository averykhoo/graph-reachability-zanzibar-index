cd /tmp/claude-0/s/625499367457/scratchpad/notes/chkseam; export NEW=wtchkint SWALLOW=1 LOOK=1 AGAIN=1
BOUND=2 ./go.sh async 23000 40 k1
BOUND=7 ./go.sh async 23100 40 k2
./go.sh async 23200 40 k3
BOUND=11 ./go.sh sync 23300 25 k4
cd ../../wtchkmut; git checkout -q --force .
export NEW=wtchkmut; F=src/zanzibar/graphindex/overlay.py
sed -i 's/self.out_direct\[i\] + sum(p.d - p.d0 for p in mine)/self.out_direct[i]/' $F; git diff --stat; cd ../notes/chkseam; BOUND=6 ./go.sh async 23100 40 m15a; ./go.sh async 23200 30 m15b
cd ../../wtchkmut; git checkout -q --force .; sed -i 's/self.epoch += 1                   # a stored/pass  # a stored/' $F; git diff --stat;  cd ../notes/chkseam; ./go.sh async 23200 40 m17a
