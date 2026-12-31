#!/bin/bash
# Both releases on both databases, at most three at once.
#   run_all.sh REPO VENV013_PYTHON VENV014_PYTHON NEW_PYTHON WORK LOGDIR PG_URL_WITHOUT_DATABASE
set -u
repo=$1 py013=$2 py014=$3 new=$4 work=$5 logs=$6 pg=$7
here=$(cd "$(dirname "$0")" && pwd)
base=plain,nested,boolean,wildcards,jira,confluence-shaped
mkdir -p "$work" "$logs"
one() {      # one RELEASE DATABASE OLD_PYTHON STORES
    local args=(--repo "$repo" --old "$3" --new "$new" --work "$work/$1-$2" --stores "$4")
    if [ "$2" = sqlite ]; then args+=(--sqlite); else args+=(--pg "$pg" --prefix "s11_r${1//./}"); fi
    "$new" -I "$here/run.py" "${args[@]}" > "$logs/$1-$2.out" 2>&1
    local rc=$?
    echo "$1 on $2: exit $rc: $(grep '^== done' "$logs/$1-$2.out" || echo 'did not finish')"
    return $rc
}
failed=0
one 0.1.3 sqlite "$py013" "$base" & a=$!
one 0.1.4 sqlite "$py014" "$base,confluence" & b=$!
one 0.1.3 postgres "$py013" "$base" & c=$!
wait $a || failed=1
wait $b || failed=1
one 0.1.4 postgres "$py014" "$base,confluence" || failed=1
wait $c || failed=1
[ $failed -eq 0 ] || echo RED
exit $failed
