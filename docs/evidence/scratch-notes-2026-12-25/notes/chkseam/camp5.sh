S=/tmp/claude-0/s/625499367457/scratchpad; cd $S/notes/chkseam/mut; export PYTHONHASHSEED=0 PYTHONPATH=$PWD:$PWD/src P=postgresql+psycopg2://postgres@127.0.0.1:55917
for b in 1 3 8 50000; do BOUND=$b ../../../v313/bin/python ../conc.py 9${b:0:1}00 12; done
for b in 2 6 15 50000; do BOUND=$b ../../../v313/bin/python ../brk.py 8${b:0:1}00 40; done
DSN=$P/chks_f2 BOUND=3 ../../../v313/bin/python ../ri.py 7700 25
DSN=$P/chks_f2 PATHS=4 ../../../v313/bin/python ../ri.py 7800 15
