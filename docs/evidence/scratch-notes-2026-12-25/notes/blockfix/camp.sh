. /tmp/claude-0/s/625499367457/scratchpad/notes/blockfix/env.sh; PG=postgresql+psycopg2://postgres@127.0.0.1:56713/fz; L=$N/camp.log
r() { echo "\$ $*" | sed "s#$F/##; s#$PY##" >> $L; (timeout 580 env "$@") >> $L 2>&1 || echo "RC $? : $*" >> $L; }
case $1 in
lite) on base
r $PY $F/fuzz.py 20000 100
r SEAM_BOUND=1 $PY $F/fuzz.py 20100 80
r SEAM_BOUND=3 ROUTE=public SEAM_GUARD=1 $PY $F/fuzz.py 20200 80
r SEAM_BOUND=8 SIDE=across $PY $F/fuzz.py 20300 60
r SEAM_BOUND=8 SIDE=down CAP=4 PATHS=2 $PY $F/fuzz.py 20400 60
r SECS=100 $PY $F/fuzz2.py 20000 9999
r SECS=80 FBOUND=2 ROUTE=public OWC=.5 $PY $F/fuzz2.py 21000 9999
r SECS=60 FBOUND=50000 $PY $F/fuzz2.py 22000 9999
r SECS=150 BIG=1 SHIP=.3 $PY $N/gen.py 20000 9999;;
ref) on ref; export ZFS=ref
r $PY $F/fuzz.py 30000 80
r SEAM_BOUND=2 $PY $F/fuzz.py 30100 80
r SECS=80 $PY $F/fuzz2.py 30000 9999
r SECS=60 FBOUND=2 ROUTE=public $PY $F/fuzz2.py 31000 9999;;
pg) on base; export DSN=$PG
r $PY $F/fuzz.py 40000 60
r SEAM_BOUND=3 ROUTE=public $PY $F/fuzz.py 40100 60
r SECS=60 $PY $F/fuzz2.py 40000 9999
r SECS=60 FBOUND=1 $PY $F/fuzz2.py 41000 9999
r SECS=80 SHIP=.3 $PY $N/gen.py 40000 9999
on ref; export ZFS=ref; r SECS=60 FBOUND=3 $PY $F/fuzz2.py 42000 9999;;
head) cd $S/wtfastglue; export PYTHONPATH=$PWD:$PWD/src
r SEAM_GUARD=1 $PY $F/fuzz.py 50000 60
r SECS=60 $PY $F/fuzz2.py 50000 9999;;
sab) on base; export STOP=0
for s in spiltlost oldmemo; do r SEAM_SAB=$s SEAM_BOUND=3 $PY $F/fuzz.py 60000 60; done
for s in spiltlost oldmemo; do r SEAM_SAB=$s SECS=60 $PY $F/fuzz2.py 60000 9999; done;;
owc) on base; r SECS=90 OWC=1 $PY $F/fuzz2.py 70000 9999; r SECS=60 OWC=1 FBOUND=2 ROUTE=public $PY $F/fuzz2.py 73000 9999; r SECS=40 OWC=1 DSN=$PG $PY $F/fuzz2.py 76000 9999;;
esac; echo "DONE $1" >> $L
