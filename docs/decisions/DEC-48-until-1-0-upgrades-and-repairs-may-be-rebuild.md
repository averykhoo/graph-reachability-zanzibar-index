---
type: Decision
id: DEC-48
title: 'Until 1.0, upgrades and repairs may be: rebuild the index from the tuples'
actor: owner
decided: 2026-12-28
session: 2026-12-26a
decision_status: ACCEPTED
body_sha: sha256:d08790dde579a1876acfe89c869b376ed2b30e1bd8ea61dccdf427517e19bc1c
---

**Owner, 2026-12-28 (verbatim):** "About the repair, if it's annoying to do we can just say to rebuild the index from tuples, I'm okay for upgrades or repairs to be nuke and rebuild until we hit 1.0, which tbh may never happen"

Said about the upgrade notes of 0.1.4, whose repair section had four groups of affected users with different steps.

**What follows (the agent's reading):**
- Until 1.0, an upgrade or a repair may ask every user to rebuild the graph index from the stored tuples. No migration of index tables, and no working out who is affected.
- The stored tuples and their log are never the thing that is thrown away. The owner's earlier ruling stays: new table names, so that nothing old is destroyed and one can go back.
- A rebuild cannot bring back a write that was never stored. Where a bug lost one (0.1.3 and older could lose a ban), the notes say to write it again.
