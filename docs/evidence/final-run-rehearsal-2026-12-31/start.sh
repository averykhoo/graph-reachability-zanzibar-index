#!/bin/bash
# Starts (or resumes, with the same arguments) the final run, detached, from the checkout this file is in.
#   start.sh PYTHON DIR [more full_scale_run options]
# The log is appended to and ends in "runner rc=N". To stop it: kill -TERM $(cat DIR/runner.pid)
set -eu
py=$1 dir=$2; shift 2
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
[ -z "$(git status --porcelain)" ] || { echo "the checkout has changes"; exit 1; }
mkdir -p "$dir"; dir=$(cd "$dir" && pwd)
exec 9> "$dir/lock"; flock -n 9 || { echo "a run is already live in $dir"; exit 1; }
export PYTHONPATH=$PWD:$PWD/src
{ echo "== start $(date -u +%FT%TZ) commit $(git rev-parse HEAD) options: $*"; } >> "$dir/run.log"
setsid nohup bash -c '
    dir=$1 py=$2; shift 2
    "$py" -m benchmarks.full_scale_run --out "$dir/R.jsonl" --dbdir "$dir/db" --wide-call-cap 7200 --busy-wait 3600 "$@" &
    p=$!; echo $p > "$dir/runner.pid"; wait $p; echo "runner rc=$?"' _ "$dir" "$py" "$@" >> "$dir/run.log" 2>&1 < /dev/null &
echo "started, log $dir/run.log"
