---
type: Decision
id: DEC-34
title: Skip the gate when no push is needed; gate and push after large integrations
actor: owner
decision_status: ACCEPTED
decided: 2026-12-06
session: 2026-12-05c
body_sha: sha256:a0b6d5a604917eb767c324207c6b76db6157cb999db5e9092da3a600f3645254
---

Owner, 2026-12-06, verbatim:

> You can push after the gate if you want but if there's no rush to push you can skip the gate and keep building as long as the tests pass, unless you wanna do an integration after some large change in which case sure run the gate and then you may as well push

Refines DEC-33. Reading (agent's): commit a row once the tests of the modules it touches pass (fast check as DEC-33 states it). The full phased gate is no longer owed per batch; it runs when the session chooses an integration point after a large change (algorithm change, locking/PG, verify.sh, floors, goldens stay gate-now as in DEC-33), and a green gate is followed by a push. No push without a green gate on exactly the pushed commit.
