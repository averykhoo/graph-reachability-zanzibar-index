cd /tmp/claude-0/s/625499367457/scratchpad/notes/chkseam; export NEW=wtchkint SWALLOW=1 LOOK=1 REB=1
BOUND=1 ./go.sh widx 11000 30 i1
BOUND=3 ./go.sh sync 11100 40 i2
./go.sh async 11200 40 i3
./go.sh widx 11300 30 i4
BOUND=6 CAP=8 PATHS=4 ./go.sh async 11400 40 i5
BOUND=12 PAR=full ./go.sh sync 11500 25 i6
DSN=postgresql+psycopg2://postgres@127.0.0.1:55917/chks_f1 BOUND=4 ./go.sh sync 11600 20 i7
DSN=postgresql+psycopg2://postgres@127.0.0.1:55917/chks_f1 ./go.sh async 11700 15 i8
