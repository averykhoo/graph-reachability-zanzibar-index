until grep -q '"confluence-0.0005", "db": "sqlite", "view": "graph", "phase": "\(packed\|build\)"' /tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure/small.log; do sleep 0.2; done
cp /var/tmp/tmpquesp2z8/s.sqlite /tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure/cf5.sqlite
kill 1718; sleep 20; kill $(pgrep -f 'measure.py.*confluence-0.0005') 2>/dev/null; echo DONE >> /tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure/small.log
