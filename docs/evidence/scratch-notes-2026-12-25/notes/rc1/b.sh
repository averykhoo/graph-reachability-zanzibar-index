# b.sh old|new KINDS REPS [MODE]
S=/tmp/claude-0/s/625499367457/scratchpad; cd $S/wtrc1b; export PYTHONPATH=$PWD:$PWD/src WORK=$S/notes/rc1
[ "$1" = old ] && D=old || D=tk349-fastest-glue-2026-12-25
timeout 900 $S/v313/bin/python docs/evidence/$D/bench.py ${V:-fast} 1000i ${DB:-sqlite} $3 $2 | sed "s/^/$1 /"
