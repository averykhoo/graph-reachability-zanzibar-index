cd /tmp/claude-0/s/625499367457/scratchpad/notes/chkseam; P=postgresql+psycopg2://postgres@127.0.0.1:55917
export SWALLOW=1
DSN=$P/chks_f1 BOUND=2 ./go.sh widx 5000 25 p2
DSN=$P/chks_f1 ./go.sh widx 5100 20 pd
DSN=$P/chks_f1 BOUND=5 CAP=8 PATHS=4 ./go.sh async 5200 20 pa
DSN=$P/chks_f1 BOUND=1 ./go.sh sync 5300 15 ps
cd ../../wtchkseam; export PYTHONHASHSEED=0 PYTHONPATH=$PWD:$PWD/src
DSN=$P/chks_conc BOUND=3 timeout 900 ../v313/bin/python ../notes/chkseam/conc.py 5400 12
DSN=$P/chks_conc timeout 900 ../v313/bin/python ../notes/chkseam/conc.py 5500 8
DSN=$P/chks_conc BOUND=3 ../v313/bin/python ../notes/chkseam/brk.py 5600 15
