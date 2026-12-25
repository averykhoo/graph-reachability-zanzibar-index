cd /tmp/claude-0/s/625499367457/scratchpad/notes/fast-fix; S=/tmp/claude-0/s/625499367457/scratchpad
P="/usr/lib/postgresql/16/bin/psql -h 127.0.0.1 -p 56041 -U postgres -q"; U=postgresql+psycopg2://postgres@127.0.0.1:56041/fuzz; $P -c 'create database fuzz'
rm -f fuzz.log same.jsonl
s() { MODE=same TABLES=$1 bash r.sh wtff-base bench.py $2 $3 $4 1 >> same.jsonl 2>> same.err; }
for w in conf:RpMAGZN 300i:RpMAG 1000i:RpMAG; do x=${w%:*}; s step3 ${w#*:} $x sqlite; s after fast $x sqlite; SEAM_BOUND=2000 s after-bound-2000 fast $x sqlite
 [ $x = 1000i ] || for r in "" 1; do $P -c "create database s_q template x$x"; SEAM_RAW=$r s after$r fast $x s_q; $P -c "drop database s_q"; done; done
(bash r.sh wtff-base limits.py; echo "--- PostgreSQL"; DSN=$U bash r.sh wtff-base limits.py paths fanout ungrant direct bound) > limits.log 2>&1
f() { local t=$1 a=$2 n=$3; shift 3; env "$@" bash r.sh $t fuzz.py $a $n >> fuzz.log 2>&1; echo "rc $? $t $a $n $*" >> fuzz.log; }
f wtff-base 10000 160 PARANOIA=off
f wtff-base 10200 60 PARANOIA=full
f wtff-base 10300 80 PARANOIA=off SEAM_BOUND=1
f wtff-base 10400 80 PARANOIA=residue SEAM_BOUND=6
f wtff-base 10500 60 PARANOIA=off SEAM_BACK=Twin SEAM_GUARD=1 SEAM_BOUND=8
f wtff-base 10600 60 PARANOIA=off CAP=4
f wtff-base 10700 60 PARANOIA=off PATHS=1
f wtff-ref 10800 120 ZFS=ref PARANOIA=off
f wtff-ref 10950 30 ZFS=ref PARANOIA=full SEAM_BOUND=5
f wtff-base 11000 40 PARANOIA=off DSN=$U
f wtff-base 11050 30 PARANOIA=off DSN=$U SEAM_BOUND=4
f wtff-ref 11100 25 ZFS=ref PARANOIA=off DSN=$U
for x in staleref pairlimit nobound; do f wtff-base 10000 40 STOP=0 PARANOIA=off SEAM_SAB=$x $([ $x = pairlimit ] && echo PATHS=1); done
echo "--- other generator and evaluator" >> fuzz.log
m() { env "$@" bash r.sh wtff-base myfuzz.py $A $N >> fuzz.log 2>&1; echo "rc $? myfuzz $A $N $*" >> fuzz.log; }
A=7000 N=60 m PAR=off; A=7100 N=40 m PAR=off OWC=1; A=7200 N=40 m PAR=off MAXP=2; A=7300 N=40 m PAR=off FAN=4; A=7400 N=40 m PAR=off SEAM_BOUND=2; A=7500 N=30 m PAR=off OWC=1 SEAM_BOUND=3
echo Q2DONE >> fuzz.log
