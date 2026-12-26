cd /tmp/claude-0/s/625499367457/scratchpad/notes/seam
while ! grep -q ALLDONE runs/f2.sum; do sleep 5; done
bash tiles.sh f3 tests-tile:1/4 tests-tile:2/4
