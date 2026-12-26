cd /tmp/claude-0/s/625499367457/scratchpad/notes/chkseam
SWALLOW=1 BOUND=1 ./go.sh widx 1000 45 w1
SWALLOW=1 BOUND=4 ./go.sh widx 1100 45 w4
SWALLOW=1 ./go.sh widx 1200 45 wd
SWALLOW=1 BOUND=9 CAP=7 PATHS=3 ./go.sh widx 1300 45 wc
SWALLOW=1 BOUND=20 PAR=off ./go.sh widx 1400 45 w20
SWALLOW=1 BOUND=50 PAR=full ./go.sh widx 1500 30 w50
SWALLOW=1 CAP=6 PATHS=3 ./go.sh widx 1600 45 wdc
