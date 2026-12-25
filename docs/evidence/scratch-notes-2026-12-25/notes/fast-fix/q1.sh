cd /tmp/claude-0/s/625499367457/scratchpad/notes/fast-fix; S=/tmp/claude-0/s/625499367457/scratchpad; OLD=$S/notes/fast-fix/old/tk349-fastest-glue-2026-12-25/bench.py
P="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 56041 -U postgres -q"
for w in conf 300i; do bash r.sh wtff-base load.py $w ""; ZFS=ref bash r.sh wtff-ref load.py $w -ref; done > load.log 2>&1; bash r.sh wtff-base load.py 1000i "" >> load.log 2>&1
echo LOADED >> load.log
# db: fresh copy per run; versions in turn within a world
b() { # tag tree script version world dbtemplate reps
  local tag=$1 tree=$2 scr=$3 v=$4 w=$5 d=$6 r=$7; if [ $d = sqlite ]; then TABLES=$tag bash r.sh $tree $scr $v $w sqlite $r; else n=y_$$; $P -c "create database $n template $d"; TABLES=$tag bash r.sh $tree $scr $v $w $n $r; $P -c "drop database $n"; fi; }
for w in conf 300i 1000i; do p=RpMAG; [ $w = conf ] && p=RpMAGZN; for d in sqlite x$w; do
  b step3 wtff-base bench.py $p $w $d 3; b before wtff-base $OLD fast $w $d 3; b after wtff-base bench.py fast $w $d 3
  SEAM_RAW=1 b before-raw wtff-base $OLD fast $w $d 3; SEAM_RAW=1 b after-raw wtff-base bench.py fast $w $d 3
  [ $w = 1000i ] || { e=$d; [ $d = sqlite ] || e=x${w}ref; SEAM_RAW=1 b after-raw wtff-ref bench.py fast $w $e 3; }
done; done > bench.jsonl 2> bench.err; echo DONE >> bench.jsonl
