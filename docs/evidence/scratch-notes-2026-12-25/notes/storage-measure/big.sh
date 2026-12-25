cd /tmp/claude-0/s/625499367457/scratchpad/wtstorage
export PYTHONPATH=/tmp/claude-0/s/625499367457/scratchpad/wtstorage:/tmp/claude-0/s/625499367457/scratchpad/wtstorage/src TMPDIR=/tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure SQLITE_TMPDIR=/tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure
PG=postgresql+psycopg2://postgres@127.0.0.1:56111
m() { nice ../v313/bin/python docs/evidence/storage-three-engines-2026-12-25/measure.py docs/evidence/storage-three-engines-2026-12-25/raw.jsonl "$@"; }
until grep -q DONE /tmp/claude-0/s/625499367457/scratchpad/notes/storage-measure/small.log; do sleep 5; done
for w in jira-open-0.1 jira-scoped-0.1 jira-team-0.1 confluence-0.1; do for d in sqlite $PG; do m $d roaring $w; done; done
m sqlite graph jira-team-0.1
for w in jira-team-1.0 jira-open-1.0 confluence-1.0; do for d in sqlite $PG; do
  [ $(df --output=avail -BG /var/tmp | tail -1 | tr -dc 0-9) -ge 14 ] || { echo NO DISK $w $d; continue; }
  x=; [ $w = jira-team-1.0 ] || x=--no-set-memory; m $d roaring $w $x; done; done
echo ALLDONE
