# lookup agent note
Worktree wtlookup (wt/lookup from 80021ac). Clean copy for comparison: notes/lookup/base.
Plan: thread-private memos, scope for one lookup, outbox position before/after so a write in between is seen, measure reach memo.
RUN prototype p1.py: conf 6,072 -> 516, jira 2,502 -> 536 for the 'who has' + person questions, digests equal. Forward lookup of a userset: 23,936 -> 13,402, subject read was outside the scope.
DESIGN: a private shallow copy (idx, widx, proc) per lookup holds the memos (nodes, stored parents, who reaches a node): nothing shared, nothing to tear down; position (max outbox id, generation) before/after, moved -> answer without the memo.
RUN built version: conf 6,072 -> 236, jira 2,502 -> 140; group lookups 23,936 -> 3,667 (jira), 7,072 -> 354 (conf). digests equal.
Test file tests/test_tk349_lookup_once.py written, green on SQLite. TODO: sabotages, PG, suites, CORRESPONDENCE, doc, timings.
RUN: new tests 13 green on SQLite and PG (server /var/tmp/lookup-pg port 56731, MINE: stop+delete at end). Sabotages in lookup/sab-sqlite.txt. Without the position check the prototype gives a stale ALLOW when two commits land mid-lookup; shipped does not.
RUN: committed, server deleted, DONE
