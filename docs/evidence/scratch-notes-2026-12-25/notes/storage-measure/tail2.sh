cd /tmp/claude-0/s/625499367457/scratchpad/wtstorage
export PYTHONPATH=/tmp/claude-0/s/625499367457/scratchpad/wtstorage:/tmp/claude-0/s/625499367457/scratchpad/wtstorage/src TMPDIR=/tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure SQLITE_TMPDIR=/tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure
until grep -q TAILDONE /tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure/tail.log; do sleep 5; done
for w in jira-open-1.0 confluence-1.0; do nice ../v313/bin/python docs/evidence/storage-three-engines-2026-12-25/measure.py docs/evidence/storage-three-engines-2026-12-25/raw.jsonl sqlite roaring $w --no-set-memory; done
echo T2DONE
