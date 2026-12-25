V=/var/tmp/scale-recheck; U=postgresql+psycopg2://postgres@127.0.0.1:56221/; X="bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh -m benchmarks.closure_sets_scale"; export CAP=2800
OUTB=3 INB=2 WH=2 bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/h.py 10500 10600 > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/c32.log 2>&1
for a in "jira j1" "confluence c1"; do set -- $a
 $X facts $1 open 0.1 $V/$2.db > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/$2-facts.log 2>&1; $X build $V/$2.db $V/$2-g.db > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/$2-build.log 2>&1; $X ask $V/$2.db $V/$2-g.db 1000 10 30 > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/$2-ask.log 2>&1
done
bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/star.py $V/j1.db $V/j1-g.db ticket can_view browse level_blocked can_edit > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/j1-star.log 2>&1
bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/star.py $V/c1.db $V/c1-g.db page can_view can_add_restrictions restricted_editor can_edit> /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/c1-star.log 2>&1
rm -f $V/*-g.db
$X build $V/j1.db ${U}c > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/j1pg-build.log 2>&1; $X ask $V/j1.db ${U}c 1000 10 0 > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/j1pg-ask.log 2>&1
bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/star.py $V/j1.db ${U}c ticket can_view level_blocked can_edit > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/j1pg-star.log 2>&1
OUTB=3 INB=4 WH=3 bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/h.py 13000 13012 $U > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/hpg.log 2>&1
bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh -m benchmarks.closure_sets_check numbers $U > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/numbers.log 2>&1
bash /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/py.sh -m benchmarks.closure_sets_check race $U > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/race.log 2>&1
echo d > /tmp/claude-0/s/625499367457/scratchpad/notes/scale-recheck/size.done
