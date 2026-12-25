. /tmp/claude-0/s/625499367457/scratchpad/notes/glue3-recheck1-s3/env.sh; Q=$N/lane5.txt
j(){ l=$1; shift; "$@" > $N/$l.log 2>&1; echo "$l rc=$? $(tail -1 $N/$l.log | cut -c1-700)" >> $Q; }
while pgrep -f recheck1-s3/lane3.sh >/dev/null; do sleep 3; done
j edgepg env DSN=$PGD/e $PY $N/edge.py
cd $S/wt-rc1s3-old; j before env TAG=before DIGEST=1 PYTHONPATH=$PWD/src:$PWD $PY $N/run.py shipped 300i sqlite 3
cd $W; j after env TAG=after DIGEST=1 PYTHONPATH=$PWD/src:$PWD $PY $N/run.py shipped 300i sqlite 3
psql="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 55936 -U postgres -q"
$psql -c "create database t300i"; $PY -c "
import importlib.util as u; s=u.spec_from_file_location('probe','$S/wtduck/benchmarks/columnar_db_probe.py'); m=u.module_from_spec(s); s.loader.exec_module(m)
from pathlib import Path; m.pg_copy(Path('$S/columnar/scoped-1000u-300i/base.sqlite'),'$PGD/t300i')" > $N/load.log 2>&1; echo "load rc=$?" >> $Q
for x in before after; do $psql -c "create database ${x}300i template t300i"; done
j pgcpu $PY $N/pgcpu.py 6
export ZANZIBAR_PG_REQUIRED=1 ZANZIBAR_TEST_DSN=$PGD/zanzibar_test
j pgleg $PY -m pytest -c pytest.ini $($PY scripts/pg_leg.py --modules) -q -p no:cacheprovider --tb=short
echo done >> $Q
