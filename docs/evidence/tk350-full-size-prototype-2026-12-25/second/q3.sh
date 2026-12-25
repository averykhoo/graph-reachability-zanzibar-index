cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-fix; D=/var/tmp/scale-fix; U=postgresql+psycopg2://postgres@127.0.0.1:56211/
W="nice bash py.sh -m benchmarks.closure_sets_writes"; N="nice bash py.sh -m benchmarks.closure_sets_check"
step() { [ -e $1.ok ] && return; o=$1; shift; "$@" > $o.log 2>&1; echo "$? $(date +%T)" > $o.ok; }
step n-w1 $N writes rand 300 320; step n-w2 $N writes rec 300 312; step n-w3 $N writes bsb 300 310; step n-pg1 $N writes rand 320 330 $U; step n-pg2 $N writes rec 320 328 $U
while [ ! -e q2.done ]; do sleep 3; done
step n-sab $N sabotage $U; step n-numbers $N numbers $U; step real2 $W real 0.0002 $U
echo done > q3.done
