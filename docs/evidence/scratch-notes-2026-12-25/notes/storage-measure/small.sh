cd /tmp/claude-0/s/625499367457/scratchpad/wtstorage
for w in jira-open-500 jira-scoped-500 jira-team-2408 confluence-0.0005 confluence-0.001; do for d in sqlite postgresql+psycopg2://postgres@127.0.0.1:56111; do for v in roaring graph; do nice ../v313/bin/python docs/evidence/storage-three-engines-2026-12-25/measure.py docs/evidence/storage-three-engines-2026-12-25/raw.jsonl $d $v $w; done; done; done
echo DONE
