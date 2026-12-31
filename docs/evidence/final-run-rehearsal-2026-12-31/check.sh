#!/bin/bash
# Is the final run complete and right? Exit 0 only if every line below says ok. Same arguments as start.sh.
#   check.sh PYTHON DIR [more full_scale_run options]
set -u
py=$1 dir=$(cd "$2" && pwd) || exit 2; shift 2
cd "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)" || exit 2
export PYTHONPATH=$PWD:$PWD/src
bad=0
say() { if [ "$1" -eq 0 ]; then echo "ok   $2"; else echo "BAD  $2"; bad=1; fi; }
none() {     # none WHAT PATTERN FILE: the file is there and no line of it matches
    grep -nE "$2" "$3" > "$dir/found.txt"; local rc=$?
    [ $rc -eq 1 ]; say $? "$1"; [ $rc -ne 0 ] || cut -c1-300 "$dir/found.txt" | head -5
}
"$py" -m benchmarks.full_scale_run --out "$dir/R.jsonl" --dbdir "$dir/db" --wide-call-cap 7200 --busy-wait 3600 --list "$@" > "$dir/list.log" 2>&1
say $? 'every cell finished (list.log)'
"$py" -m benchmarks.atlassian_scale_bench --mode report-full --out "$dir/R.jsonl" > "$dir/report.md" 2> "$dir/report.err"
say $? 'the report was written'
"$py" -m benchmarks.oracle_referee "$dir/R.jsonl" --out "$dir/V.jsonl" > "$dir/referee.log" 2>&1
say $? 'the referee found nothing wrong and nothing missing (referee.log)'
sed -n '/^## Summary/,/^## Detail/p' "$dir/report.md" > "$dir/summary.md"
[ -s "$dir/summary.md" ]; say $? 'the report has a summary'
none 'no gap in the summary' 'no record|no figure|not measured|not run|not built|at least|cut at' "$dir/summary.md"
none 'no timed call was cut' '"cut": *(true|")' "$dir/R.jsonl"
none 'no stage was stopped' '"phase": *"stopped"' "$dir/R.jsonl"
none 'no cell ended on a time limit' 'exit [^0]' "$dir/list.log"
exit $bad
