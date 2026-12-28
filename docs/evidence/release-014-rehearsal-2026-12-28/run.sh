#!/bin/bash
# The rehearsal. OLD and NEW are the python of a blank environment with zanzibar-index 0.1.3
# (from PyPI) and with the 0.1.4 wheel; REPO is the checkout (for the oracle only); WORK is a
# scratch directory; PG is a PostgreSQL admin URL without a database (its databases are made
# and dropped here). Run from anywhere outside the checkout.
set -u
here=$(cd "$(dirname "$0")" && pwd)
: "${OLD:?}" "${NEW:?}" "${REPO:?}" "${WORK:?}" "${PG:?}"
mkdir -p "$WORK"; cp "$here/stranger.py" "$here/compare.py" "$here/bitmap_back.py" "$WORK/"; cd "$WORK"
# An uncaught error shows as its last line, the exception itself.
last() { awk '/^Traceback/{t=1} t{l=$0; if ($0 ~ /^[A-Za-z_.]+(Error|Violation|Created|Dependency|Ids)[:(]/) print substr($0,1,330); next} {print}' | grep -v -e Warning -e 'warnings.warn'; }
old() { "$OLD" -I stranger.py "$@" 2>&1 | last; }
new() { "$NEW" -I stranger.py "$@" 2>&1 | last; }
cmp() { "$NEW" -I compare.py "$REPO/tests/oracle.py" "$@"; }
sql() {     # sql BACKEND NAME STATEMENT
    if [ "$1" = sqlite ]; then "$NEW" -I -c 'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute(sys.argv[2]); c.commit()' "$WORK/$2.db" "$3"
    else psql -q "${PG}/$2" -c "$3" >/dev/null; fi
}
psqlq() { psql -q "${PG}/postgres" -c "$1" >/dev/null; }
dsn() {     # dsn BACKEND NAME: a new, empty database
    if [ "$1" = sqlite ]; then rm -f "$WORK/$2.db"; echo "sqlite:///$WORK/$2.db"
    else psqlq "DROP DATABASE IF EXISTS $2 WITH (FORCE)"; psqlq "CREATE DATABASE $2"
         echo "${PG/postgresql:/postgresql+psycopg2:}/$2"; fi
}
for b in sqlite postgres; do
  echo "================ $b"
  for seed in 1 2 3; do
    echo "---- A. upgrade (seed $seed)"
    D=$(dsn $b a$seed); F=$(dsn $b f$seed)
    old "$D" write $seed 250 --create
    old "$D" dump A0.json
    new "$D" dump A-missing.json | tail -n 1
    new "$D" tables
    new "$D" dump A1.json
    new "$D" write $((seed+100)) 150
    new "$D" dump A2.json
    new "$F" load A2.json
    new "$F" dump A3.json
    cmp "0.1.3 before=A0.json" "upgraded, create_all only=A1.json" "upgraded, then written=A2.json" "fresh 0.1.4 build=A3.json"
    echo "---- C. back to 0.1.3 on the same database"
    old "$D" dump C1.json
    old "$D" write $((seed+200)) 150
    old "$D" dump C2.json
    new "$D" write $((seed+300)) 100
    new "$D" dump C3.json
    cmp "0.1.3 reads what 0.1.4 wrote=C1.json" "0.1.3 then writes=C2.json" "0.1.4 again, writes=C3.json"
    echo "---- C2. 0.1.4 rebuilds the index, then back to 0.1.3"
    new "$D" rebuild
    old "$D" dump C4.json
    old "$D" write $((seed+400)) 100
    old "$D" dump C5.json
    cmp "0.1.3 after a 0.1.4 rebuild=C4.json" "0.1.3 then writes=C5.json"
    echo "---- C3. the same with 0.1.3 at paranoia full"
    new "$D" rebuild
    old "$D" write $((seed+500)) 40 --paranoia full
    old "$D" dump C6.json
    cmp "0.1.3, paranoia full=C6.json"
    echo "---- B. an index written with autoflush off by 0.1.3"
    D=$(dsn $b b$seed)
    old "$D" write $seed 250 --create --autoflush-off
    old "$D" dump B0.json
    new "$D" tables
    new "$D" dump B1.json
    new "$D" rebuild
    new "$D" dump B2.json
    cmp "0.1.3, autoflush off=B0.json" "upgraded, create_all only=B1.json" "after the rebuild=B2.json"
  done
  echo "---- D. a schema only 0.1.4 accepts, then back"
  D=$(dsn $b d1)
  new "$D" write 1 0 --create --schema new
  old "$D" write 1 0 | tail -n 1 | cut -c1-200
  echo "---- E. an upgraded database without the six tables of the unused compressed form"
  D=$(dsn $b e1)
  old "$D" write 1 250 --create
  new "$D" tables
  for t in reach_out reach_in reach_family reach_where residue_by_subject residue_star; do
      sql "$b" e1 "DROP TABLE zanzibar_$t"
  done
  new "$D" write 101 150
  new "$D" rebuild
  new "$D" dump E.json
  cmp "without the six tables=E.json"
  echo "---- F. 0.1.3 at paranoia full over a SNAPSHOT row: what gets it writing again"
  D=$(dsn $b g1)
  old "$D" write 1 250 --create
  new "$D" tables
  new "$D" rebuild
  echo "  residue level:";          old "$D" write 601 20 --paranoia residue
  new "$D" rebuild
  echo "  full level:";             old "$D" write 602 20 --paranoia full
  echo "  after writes at off:";    old "$D" write 603 20 ; old "$D" write 604 20 --paranoia full
  echo "  after 0.1.3 rebuild:";    old "$D" rebuild; old "$D" write 605 20 --paranoia full
  echo "  after the row is deleted:"
  sql "$b" g1 "DELETE FROM zanzibar_delta_outbox WHERE action = 'SNAPSHOT'"
  old "$D" write 606 20 --paranoia full
  old "$D" dump F.json
  cmp "0.1.3 after all of that=F.json"
  echo "---- G. a database made by 0.1.4, then written by 0.1.3"
  D=$(dsn $b h1)
  new "$D" write 1 250 --create
  old "$D" write 701 150
  old "$D" dump G.json
  cmp "0.1.3 on a database 0.1.4 made=G.json"
  echo "---- H. a store kept only as a BitmapStore, then 0.1.3"
  D=$(dsn $b i1)
  "$NEW" -I bitmap_back.py "$D" write 2>&1 | last
  "$OLD" -I bitmap_back.py "$D" read 2>&1 | last
done
