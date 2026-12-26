S=/tmp/claude-0/s/625499367457/scratchpad; cd $S/wtchkint; export PYTHONHASHSEED=0 PYTHONPATH=$PWD:$PWD/src P=postgresql+psycopg2://postgres@127.0.0.1:55917; K=../notes/chkseam; Y=../v313/bin/python
$Y $K/brk2.py 24600 60
BOUND=3 $Y $K/brk2.py 25600 60
DSN=$P/chks_conc BOUND=3 $Y $K/brk2.py 25700 15
cd ../wtchkmut; git checkout -q --force .; export PYTHONPATH=$PWD:$PWD/src
python3 - <<'X'
p='src/zanzibar/graphindex/overlay.py'; s=open(p).read(); a='return self.torn or self.partial or self._rows_wait'; assert a in s; open(p,'w').write(s.replace(a,'return self.torn or self._rows_wait').replace('if not (m.torn or m.partial)','if not m.torn'))
X
echo MUT m14; $Y $K/brk2.py 24600 50; BOUND=3 $Y $K/brk2.py 25600 40
