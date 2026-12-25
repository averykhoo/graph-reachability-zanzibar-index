cd /tmp/claude-0/s/625499367457/scratchpad/wtstorage
export PYTHONPATH=/tmp/claude-0/s/625499367457/scratchpad/wtstorage:/tmp/claude-0/s/625499367457/scratchpad/wtstorage/src TMPDIR=/tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure SQLITE_TMPDIR=/tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure
until grep -q ALLDONE /tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure/big.log; do sleep 5; done
m() { nice ../v313/bin/python docs/evidence/storage-three-engines-2026-12-25/measure.py docs/evidence/storage-three-engines-2026-12-25/raw.jsonl "$@"; }
PG=postgresql+psycopg2://postgres@127.0.0.1:56111
m $PG roaring confluence-0.0005
m $PG graph confluence-0.0005 --from /tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure/cf5.sqlite
m $PG graph jira-team-0.1
echo TAILDONE
