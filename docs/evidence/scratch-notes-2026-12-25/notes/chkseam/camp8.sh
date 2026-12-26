cd /tmp/claude-0/s/625499367457/scratchpad/notes/chkseam; export NEW=wtchkint SWALLOW=1 LOOK=1 REB=1 AGAIN=1
BOUND=$((1+$1)) ./go.sh widx 2${1}000 30 j1$1
BOUND=$((3+$1*3)) ./go.sh async 2${1}100 40 j2$1
BOUND=$((5+$1*7)) CAP=8 PATHS=4 ./go.sh async 2${1}200 30 j3$1
./go.sh async 2${1}300 30 j4$1
./go.sh widx 2${1}400 25 j5$1
BOUND=$((4+$1*6)) ./go.sh widx 2${1}500 25 j6$1
BOUND=$((8-$1*6)) PAR=full ./go.sh sync 2${1}600 20 j7$1
export DSN=postgresql+psycopg2://postgres@127.0.0.1:55917/chks_f$((1+$1))
BOUND=$((3+$1*5)) ./go.sh async 2${1}700 15 j8$1
./go.sh widx 2${1}800 15 j9$1
