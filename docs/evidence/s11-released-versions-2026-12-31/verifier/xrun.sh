V=/tmp/claude-0/s/568974596689/scratchpad/vs11-yAAq; R=/tmp/claude-0/s/568974596689/scratchpad/wt/s11
old=$1; dsn=$2; red=0
o(){ $V/$old/bin/python -I $V/xw.py $R $dsn installed "$@" || { echo "RC $?"; red=1; }; }
n(){ PYTHONPATH=$R:$R/src /root/.venvs/zanzibar/bin/python $V/xw.py $R $dsn $R/src "$@" || { echo "RC $?"; red=1; }; }
echo "== old makes, async lags"; o create w,1 v
echo "== upgrade"; n build v
echo "== new writes, async lags"; n w,2 t v; echo "== catch_up"; n cu v
echo "== new: more, lag left for the way back"; n w,3 t v
echo "== old: rebuild"; o rebuild v
echo "== old writes; catch_up"; o w,4 t v cu v
echo "== new again"; n rebuild v w,5 v cu v
echo "== old back, catch_up INSTEAD of rebuild (undocumented)"; o cu v
echo "ALL red=$red"; exit $red
