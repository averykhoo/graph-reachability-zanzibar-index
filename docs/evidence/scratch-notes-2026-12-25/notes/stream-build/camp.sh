cd /tmp/claude-0/s/625499367457/scratchpad/wtstream
for f in schemas "star bridges" "boolean star bridges" recursive groups "mixed parents" deep; do ../notes/stream-build/py.sh ../notes/stream-build/camp.py "$f" 100 500 2>&1 | cut -c1-900; done > ../notes/stream-build/camp.log
