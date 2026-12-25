S=/tmp/claude-0/s/625499367457/scratchpad; N=/tmp/claude-0/s/625499367457/scratchpad/notes/chk-lookup; T=/tmp/claude-0/s/625499367457/scratchpad/chk-lookup; B=/tmp/claude-0/s/625499367457/scratchpad/chk-lookup-base; PY=/tmp/claude-0/s/625499367457/scratchpad/v313/bin/python
py() { local d=$1; shift; (cd $d && PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$d:$d/src $PY "$@"); }
