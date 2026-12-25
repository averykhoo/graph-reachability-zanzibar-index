D=/tmp/claude-0/s/625499367457/scratchpad/notes/verify-E5
for mut in $MUTS; do for mod in $MODS; do $D/run.sh $mut $mod -x -k "not reads_the_stored_bitmaps and not tamper"; done; done
