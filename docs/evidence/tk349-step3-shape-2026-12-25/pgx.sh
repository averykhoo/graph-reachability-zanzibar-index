cd /tmp/claude-0/s/625499367457/scratchpad; P=$PWD/v313/bin/python; H=$PWD/notes/glue3-compare; NOW=$PWD/wtglue3; psql="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 55921 -U postgres -q"
cd $NOW; export PYTHONPATH=$NOW:$NOW/src DIGEST=1
$psql -c "create database x$1 template t$1"
for c in KpMA RpMAG RsCAG RpCAG; do for d in x$1 sqlite; do TAG=$c timeout 900 $P $H/run.py $c $1 $d 3 2>&1 | tail -20 >> $H/out3.txt; done; done; echo done $1 >> $H/out3.log
