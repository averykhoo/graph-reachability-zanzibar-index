---
type: Decision
id: DEC-50
title: The change log of the graph index is removed; a write holds its changes in memory
actor: owner
decided: 2026-12-30
session: 2026-12-26a
decision_status: ACCEPTED
body_sha: sha256:36d9bf634457fec526497d7d4ae288ff5efb7f87393e91eb10031a7ef9b39474
supersedes: [DEC-49]
---

**Owner, 2026-12-30 (verbatim):** "Aren't we removing the log entirely"; then, asked "Should I remove the permission change log completely, including the option to turn it on?": "Okay then let's remove it entirely, just hold what we need for the update in memory then drop it after"

Said about the change log of the graph index (the outbox, `DeltaOutbox`). Replaces DEC-49, under which it was a setting, off by default.

**What was proposed, and agreed to:**
- The log goes, with the option to turn it on, its table, its readers, its retention call and its docs.
- What the `and` / `but not` rules need during a write is held in memory for the transaction and dropped after it.
- Lost by this: a program can no longer read a list of permission changes. It can still follow the tuple log (`TupleLog`), the source of truth, which this does not touch.
- Tests that used the log to check the index use the in-memory list of changes. The code stays in git history.
