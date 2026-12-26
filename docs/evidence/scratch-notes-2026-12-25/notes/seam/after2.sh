cd /tmp/claude-0/s/625499367457/scratchpad/notes/seam
while ! grep -q ALLDONE runs/f3.sum 2>/dev/null; do sleep 5; done
bash tiles.sh f4 tests-tile:3/4 tests-tile:4/4
