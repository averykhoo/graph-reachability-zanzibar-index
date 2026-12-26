S=/tmp/claude-0/s/625499367457/scratchpad; cd $S/wtchkint; export PYTHONHASHSEED=0 PYTHONPATH=$PWD:$PWD/src P=postgresql+psycopg2://postgres@127.0.0.1:55917; K=../notes/chkseam; Y=../v313/bin/python
BOUND=2 timeout 300 $Y $K/intw.py 24100 15
DSN=$P/chks_f3 timeout 400 $Y $K/intw.py 24300 12
BOUND=4 $Y $K/brk.py 24500 30 | head -1
$Y $K/brk.py 24600 30 | head -1
BOUND=3 $Y $K/ri.py 24800 40
$Y $K/cons.py 24700 15 | head -1
DSN=$P/chks_conc BOUND=3 $Y $K/conc.py 24900 10
