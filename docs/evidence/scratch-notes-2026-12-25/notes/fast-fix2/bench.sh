cd /tmp/claude-0/s/625499367457/scratchpad/notes/fast-fix2; OLD=$PWD/old/tk349-fastest-glue-2026-12-25
P="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 56131 -U postgres -q"
b() { # tag version world db reps kinds
 local n=$4; [ $4 = sqlite ] || { n=y_$$; $P -c "create database $n template $4"; }
 if [ $1 = before ]; then EV=$OLD TABLES=$1 bash r.sh bench.py $2 $3 $n $5 $6; else TABLES=$1 bash r.sh bench.py $2 $3 $n $5 $6; fi
 [ $4 = sqlite ] || $P -c "drop database $n"; }
"$@"
