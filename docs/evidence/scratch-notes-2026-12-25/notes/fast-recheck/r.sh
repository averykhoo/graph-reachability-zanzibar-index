S=/tmp/claude-0/s/625499367457/scratchpad; cd $S/$1; shift; D=$S/wtfr2-ev/docs/evidence/tk349-fastest-glue-2026-12-25; export WORK=$S/notes/fast-recheck PGPORT=56051
f=$1; shift; [ -f $D/$f ] && f=$D/$f || f=$S/notes/fast-recheck/$f
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD:$PWD/src:$D exec nice $S/v313/bin/python $f "$@"
