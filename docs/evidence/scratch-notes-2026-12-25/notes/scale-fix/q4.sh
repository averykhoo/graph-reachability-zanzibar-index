while [ ! -e /tmp/claude-0/s/625499367457/scratchpad/notes/scale-fix/q3.done ]; do sleep 3; done
cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-fix; D=/var/tmp/scale-fix; U=postgresql+psycopg2://postgres@127.0.0.1:56211/
W="nice bash py.sh -m benchmarks.closure_sets_writes"; N="nice bash py.sh -m benchmarks.closure_sets_check"
step() { [ -e $1.ok ] && return; o=$1; shift; "$@" > $o.log 2>&1; echo "$? $(date +%T)" > $o.ok; }
step n-pg1b $N writes rand 320 330 $U; step n-pg2b $N writes rec 320 328 $U
step checks-j2 $W checks jira 0.003 $U 1000; step checks-c2 $W checks confluence 0.05 $U 1000
echo done > q4.done
