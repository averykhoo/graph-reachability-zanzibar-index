cd /tmp/claude-0/s/625499367457/scratchpad; P=$PWD/v313/bin/python; H=$PWD/notes/glue3-compare; NOW=$PWD/wtglue3; OLD=$PWD/glue3-before; psql="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 55921 -U postgres -q"
run(){ local t=$1; shift; (cd $t; PYTHONPATH=$t:$t/src timeout ${T:-3000} $P $H/run.py "$@" 2>&1 | tail -20) >> $H/out.txt; echo "$(date +%T) done $* $(cut -c1-14 /proc/loadavg)" >> $H/out.log; }
for w in 300i 1000i; do
 $psql -c "create database t$w" ; (cd $NOW; PYTHONPATH=$NOW:$NOW/src $P -c "
import importlib.util as u; s=u.spec_from_file_location('probe','$PWD/../wtduck/benchmarks/columnar_db_probe.py'); m=u.module_from_spec(s); s.loader.exec_module(m)
from pathlib import Path; m.pg_copy(Path('$PWD/../columnar/scoped-1000u-$w/base.sqlite'),'postgresql+psycopg2://postgres@127.0.0.1:55921/t$w')")
 for x in now set old; do $psql -c "create database $x$w" ; [ $x = set ] || { $psql -c "drop database $x$w" -c "create database $x$w template t$w"; }; done
done
echo setup $(date +%T) >> $H/out.log
export DIGEST=1
for w in 300i 1000i; do
 TAG=now run $NOW shipped $w sqlite 3; TAG=set run $NOW set $w sqlite 5
 TAG=now run $NOW shipped $w now$w 3; TAG=set run $NOW set $w set$w 5
 TAG=now run $NOW shipped $w sqlite 3 residue;  TAG=now run $NOW shipped $w now$w 3 residue
done
TAG=before run $OLD shipped 300i sqlite 1; TAG=before run $OLD shipped 300i old300i 1
export ONLY=add_ordinary_issue,narrow_join,set_level; TAG=before run $OLD shipped 1000i sqlite 1; TAG=before run $OLD shipped 1000i old1000i 1
echo ALLDONE >> $H/out.log
