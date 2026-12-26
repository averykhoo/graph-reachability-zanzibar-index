#!/bin/bash
# The one full-size build of open Jira on each database (TK-367, row G4 of
# docs/tk334-breakdown-2026-12-26.md). The machine must be otherwise idle.
#
#   bash benchmarks/pair_build_full.sh WORKDIR PGURL_BASE PGDATA [OUT]
#
# WORKDIR: for the SQLite files, on a disk with 20 GB free. PGURL_BASE: a SQLAlchemy URL without
# the database, of a server this may create and DROP the databases tk367_seed and tk367_sets on.
# PGDATA: the server's data directory (its disk is watched). A build is ended when its process
# passes 11 GB of memory or the disk has under 10 GB free (benchmarks/pair_build.py).
set -euo pipefail
work=$1 base=$2 pgdata=$3 out=${4:-$1/pair_build_full.jsonl}
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD:$PWD/src"
py=${ZANZIBAR_PY:-python}
mkdir -p "$work"
export TMPDIR="$work"      # the builder's waiting file
f=${PAIR_BUILD_F:-1.0}      # smaller only to try the script
limits=(--max-rss-gb 11 --min-free-gb 10)
admin="${base#*+psycopg2}"; admin="postgresql${admin}/postgres"
run() { "$py" -m benchmarks.pair_build "$@" | tee -a "$out"; }

rm -f "$work"/jira.seed "$work"/jira.sets
run seed --world jira --f "$f" --db sqlite --at "$work/jira.seed"
mv "$work/jira.seed" "$work/jira.sets"
run build --form sets --db sqlite --at "$work/jira.sets" --disk "$work" "${limits[@]}"
rm -f "$work/jira.sets"

psql "$admin" -qc 'drop database if exists tk367_seed' -c 'create database tk367_seed'
run seed --world jira --f "$f" --db pg --at "$base/tk367_seed"
psql "$admin" -qc 'drop database if exists tk367_sets' \
    -c 'create database tk367_sets template tk367_seed' -c 'drop database tk367_seed' -c checkpoint
run build --form sets --db pg --at "$base/tk367_sets" --disk "$pgdata" "${limits[@]}"
psql "$admin" -qc 'drop database tk367_sets'
