S=/tmp/claude-0/s/625499367457/scratchpad; N=$S/notes/fast-fix2; D=${EV:-$S/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25}; cd $N/${TREE:-base}; export WORK=$N PGPORT=56131
f=$1; shift; [ -f $D/$f ] && f=$D/$f || f=$N/$f
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD:$PWD/src:$D exec nice $S/v313/bin/python $f "$@"
