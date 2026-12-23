---
type: Decision
id: DEC-44
title: Merge to master when local tests and the branch gate pass; the full gate should run on the branch
actor: owner
decided: 2026-12-23
session: 2026-12-23a
decision_status: ACCEPTED
body_sha: sha256:3ecb1ba2670cdbfceb766caed2494a4cd0d9ddcd8c25b22e00e7faa231e9bb2e
---

"Okay to merge to master if local tests pass and the gate on the branch passes

Btw is the full gate a branch ci job now or is it all local? It should be on the branch maybe this should be a task to move it if it isn't yet"

## Amendments

- **2026-12-23a (claude-code/cloud):** "hmm wait so is the full gate local? maybe we don't need the entire full gate on a branch, as long as we're confident it'll pass in master? like the fuzz can be skipped in a branch"

- **2026-12-23a (claude-code/cloud):** "can the postgres tests also move to the cloud?"

- **2026-12-23a (claude-code/cloud):** "okay the less we can run locally the better, also note this into context engine feedback, reason being the local laptop is limiting the rate of getting things done because it just cant compute fast enough to get tests passed (or maybe it's io)"
