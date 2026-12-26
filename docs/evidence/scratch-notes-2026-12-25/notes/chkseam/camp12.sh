cd /tmp/claude-0/s/625499367457/scratchpad/notes/chkseam; export NEW=wtchkint SWALLOW=1 LOOK=1 AGAIN=1
BOUND=1 ./go.sh async 26000 40 l1
BOUND=9 ./go.sh sync 26100 25 l2
BOUND=12 ./go.sh async 26200 30 l3
BOUND=5 ./go.sh widx 26300 30 l4
DSN=postgresql+psycopg2://postgres@127.0.0.1:55917/chks_f1 REB=1 ./go.sh sync 26400 15 l5
DSN=postgresql+psycopg2://postgres@127.0.0.1:55917/chks_f1 BOUND=7 ./go.sh async 26500 20 l6
