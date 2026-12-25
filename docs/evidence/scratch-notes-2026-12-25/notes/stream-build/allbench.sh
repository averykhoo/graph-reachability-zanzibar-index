cd /tmp/claude-0/s/625499367457/scratchpad/notes/stream-build
r(){ echo "## $*"; timeout 1500 bash bench.sh "$@" || echo "stopped rc=$?"; }
r new lite jira 0.001 open; r base lite jira 0.001 open
for f in 0.001 0.003 0.01; do r new lite confluence $f open; done
r base lite confluence 0.001 open
r new pg jira 0.0003 open; r base pg jira 0.0003 open; r new pg jira 0.001 open
for f in 0.001 0.003 0.01; do r new pg confluence $f open; done
r base pg confluence 0.001 open
r new lite jira 0.003 open; r new pg jira 0.003 open
r new lite jira 0.01 open
r new lite jira 0.001 scoped
echo END
