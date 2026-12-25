. /tmp/claude-0/s/625499367457/scratchpad/notes/verify-E9/env.sh
for s in none skip_writes rollback_writes skip_remove memo_check memo_lookup memo_page memo_reverse memo_many check_true many_last lookup_loses_one page_loses reverse_extra; do
 for m in controls cell; do $PY $N/sab.py $s $m jira sqlite 2>&1 | tail -1; done; done
