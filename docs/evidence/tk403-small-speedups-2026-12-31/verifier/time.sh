O=("base chg var" "chg var base" "var base chg" "chg base var" "base var chg" "var chg base")
for r in 0 1 2 3 4 5; do for t in ${O[$r]}; do cd $D/$t; echo "== $t r$r load $(cut -d' ' -f1 /proc/loadavg) $(PYTHONPATH=$D/$t:$D/$t/src /root/.venvs/zanzibar/bin/python -c 'import zanzibar;print(zanzibar.__file__)')"
PYTHONPATH=$D/$t:$D/$t/src /root/.venvs/zanzibar/bin/python $D/s/run.py confluence0.05-r0.05 "a big group" --keep k > $D/one.log 2>&1; echo "rc=$?"; cat $D/one.log; done; done; echo DONE
