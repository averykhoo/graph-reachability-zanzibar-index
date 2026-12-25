# r.sh TREE script args: run python on copy TREE with the prototype on the path
S=/tmp/claude-0/s/625499367457/scratchpad; T=$S/$1; shift; cd $T; D=$S/wtfastglue/docs/evidence/tk349-fastest-glue-2026-12-25; export WORK=$S/notes/fast-fix PGPORT=56041
case $1 in *.py) case $1 in /*) f=$1;; *) if [ -f $D/$1 ]; then f=$D/$1; else f=$S/notes/fast-fix/$1; fi;; esac; shift; set -- $f "$@";; esac
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD:$PWD/src:$D exec nice ../v313/bin/python "$@"
