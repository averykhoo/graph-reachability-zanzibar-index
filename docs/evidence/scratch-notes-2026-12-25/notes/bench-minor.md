# bench-minor (worktree wtbench, wt/bench, base 9fab993)
Plan: 1 shuffle known.json by seed + checks_different/checks_known in record; 2 repeats_stopped in op record, report prints with n;
3 server_disks raises Unreadable unless data dir AND pg_wal both can be examined (= existing design: stop before the seed).
Evidence (READ from records.jsonl): two cut repeats in the committed smoke that nothing said: jira set sqlite "what can X see" 42 of 56; confluence bitmap pg "check, refused" 513 of 550.
report.txt == report(records.jsonl) at base: only trailing newline differs.
DONE: committed 0b9943f; sabotage log bench-minor-sab.log; cell output bench-minor-cell.txt; server stopped and deleted
