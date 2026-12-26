S=/tmp/claude-0/s/625499367457/scratchpad; cd $S/wtchkint; export PYTHONHASHSEED=0 PYTHONPATH=$PWD:$PWD/src P=postgresql+psycopg2://postgres@127.0.0.1:55917; K=../notes/chkseam; Y=../v313/bin/python
BOUND=1 timeout 300 $Y $K/intw.py 12100 15
timeout 300 $Y $K/intw.py 12200 15
DSN=$P/chks_f3 BOUND=4 timeout 400 $Y $K/intw.py 12300 12
DSN=$P/chks_f3 timeout 400 $Y $K/intw.py 12400 8
BOUND=3 $Y $K/brk.py 12500 25
$Y $K/brk.py 12600 25
BOUND=5 $Y $K/cons.py 12700 25
BOUND=4 $Y $K/ri.py 12800 40
DSN=$P/chks_conc BOUND=3 $Y $K/conc.py 12900 10
