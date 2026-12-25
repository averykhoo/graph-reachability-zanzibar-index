cd /tmp/claude-0/s/625499367457/scratchpad/notes/scale-count
r(){ [ -f $1.json ] && return; [ -f $1.pkl ] || ./run.sh count.py $2 $3 $4 1000 $1.pkl.t $5 > $1.c.log 2>&1 && [ -f $1.pkl ] || mv $1.pkl.t $1.pkl; ./run.sh stats.py $1.pkl $1.json codec=1 > $1.s.log 2>&1; }
for f in 0.001 0.01 0.1 1.0; do r jo-$f jira open $f; r js-$f jira scoped $f; r cf-$f confluence open $f; done
r jt-1.0 jira team 1.0
r jt-0.1m jira team 1.0 issue_mult=0.1
echo ALLDONE
