#!/bin/bash
cd /tmp/claude-0/s/625499367457/scratchpad/wtstream
export PYTHONPATH=$PWD:$PWD/src PYTHONDONTWRITEBYTECODE=1
exec /tmp/claude-0/s/625499367457/scratchpad/v313/bin/python "$@"
