#!/bin/bash
# The one full-size build of open Jira on each database (TK-367, row G4 of
# docs/tk334-breakdown-2026-12-26.md). The machine must be otherwise idle.
#
#   bash benchmarks/pair_build_full.sh WORKDIR PGURL_BASE PGDATA [OUT]
#
# WORKDIR: for the SQLite files, on a disk with 20 GB free. PGURL_BASE: a SQLAlchemy URL without
# the database, of a server this may create the databases tk367_seed and tk367_sets on.
# PGDATA: the server's data directory (its disk is watched). A build is ended when its process
# passes 11 GB of memory or the disk has under 10 GB free (benchmarks/pair_build.py).
#
# Each build is checked (pair_build.py check) before it is deleted, and the two databases must
# have counted the same pairs and rows: the script exits non-zero on one wrong answer. It
# refuses to start over files or databases that are there, and on any exit removes those it
# made and nothing else. KEEP=1 keeps them, to look into a failure.
set -euo pipefail
work=$1 base=$2 pgdata=$3 out=${4:-$1/pair_build_full.jsonl}
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD:$PWD/src"
export PYTHONHASHSEED=0     # both databases get the same ids
py=${ZANZIBAR_PY:-python}
f=${PAIR_BUILD_F:-1.0}      # smaller only to try the script
limits=(--max-rss-gb 11 --min-free-gb 10)
admin="postgresql://${base#*://}/postgres"

files=("$work/jira.seed" "$work/jira.sets" "$work/counts.sqlite.json" "$work/counts.pg.json")
for x in "${files[@]}"; do
    [ ! -e "$x" ] || { echo "$x is there already: remove it by hand" >&2; exit 2; }
done
for db in tk367_seed tk367_sets; do
    [ -z "$(psql "$admin" -Atc "select 1 from pg_database where datname = '$db'")" ] ||
        { echo "database $db is there already: drop it by hand" >&2; exit 2; }
done

made_dir= made_files=() made_dbs=()
cleanup() {
    status=$?
    trap - EXIT
    if [ -z "${KEEP:-}" ]; then
        for x in "${made_files[@]}"; do rm -f "$x" "$x-journal" "$x-wal" "$x-shm"; done
        for db in "${made_dbs[@]}"; do
            psql "$admin" -qc "drop database if exists $db with (force)" ||
                echo "could not drop $db" >&2
        done
        [ -z "$made_dir" ] || rmdir "$made_dir" 2>/dev/null || true
    fi
    [ "$status" -eq 0 ] || echo "FAILED with status $status" >&2
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

[ -d "$work" ] || { mkdir -p "$work"; made_dir=$work; }
export TMPDIR="$work"      # the builder's waiting file
made_files=("${files[@]}")  # none was there: whatever is there from now on is this run's
run() { "$py" -m benchmarks.pair_build "$@" | tee -a "$out"; }
create() {                  # create NAME [TEMPLATE]
    psql "$admin" -qc "create database $1 ${2:+template $2}"
    made_dbs+=("$1")
}

run seed --world jira --f "$f" --db sqlite --at "$work/jira.seed"
mv "$work/jira.seed" "$work/jira.sets"
run build --form sets --db sqlite --at "$work/jira.sets" --disk "$work" "${limits[@]}"
run check --db sqlite --at "$work/jira.sets" --counts-out "$work/counts.sqlite.json"
rm -f "$work/jira.sets"

create tk367_seed
run seed --world jira --f "$f" --db pg --at "$base/tk367_seed"
create tk367_sets tk367_seed
psql "$admin" -qc 'drop database tk367_seed' -c checkpoint
run build --form sets --db pg --at "$base/tk367_sets" --disk "$pgdata" "${limits[@]}"
run check --db pg --at "$base/tk367_sets" --counts-out "$work/counts.pg.json"
run compare "$work/counts.sqlite.json" "$work/counts.pg.json"
echo "OK: results in $out"
