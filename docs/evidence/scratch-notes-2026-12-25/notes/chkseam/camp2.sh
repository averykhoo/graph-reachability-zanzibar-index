cd /tmp/claude-0/s/625499367457/scratchpad/notes/chkseam
BOUND=1 ./go.sh async 2000 45 a1
BOUND=5 ./go.sh async 2100 45 a5
./go.sh async 2200 45 ad
BOUND=2 ./go.sh sync 2300 45 s2
BOUND=12 ./go.sh async 2400 45 a12
./go.sh sync 2500 45 sd
BOUND=7 CAP=8 PATHS=4 ./go.sh sync 2600 45 sc
BOUND=7 CAP=6 PATHS=30 ./go.sh async 2700 45 ac
