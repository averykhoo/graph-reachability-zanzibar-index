cd /tmp/claude-0/s/625499367457/scratchpad/wtchkseam; export PYTHONHASHSEED=0 PYTHONPATH=$PWD:$PWD/src
BOUND=3 ../v313/bin/python ../notes/chkseam/brk.py 3100 40
../v313/bin/python ../notes/chkseam/brk.py 3200 40
BOUND=1 ../v313/bin/python ../notes/chkseam/brk.py 3300 40
BOUND=12 CAP=9 PATHS=4 ../v313/bin/python ../notes/chkseam/brk.py 3400 40
cd ../wtchkref; PYTHONPATH=$PWD:$PWD/src ../v313/bin/python ../notes/chkseam/brk.py 3200 40
