---
type: Decision
id: DEC-51
title: Full scale is probably the roaring engine; the graph index gets one more attempt, then may be archived or kept small
actor: owner
decided: 2027-01-01
session: 2026-12-26a
decision_status: ACCEPTED
body_sha: sha256:7c3a30d37b3ffab4cc075692767f843bfed2f2ffc470254ac87c0ea04f213007
---

**Owner, 2027-01-01 (verbatim):** "Make a task to make the permissions more complete but you can add a note that this is probably as far as the graph engine gets and for full scale the roaring engine is probably the way to go instead, no rush to get this done, but if the attempt to get the graph index reasonably performant on the current confluence and jira doesn't get it to within spitting distance from the other two we'll probably have to archive it or keep it as a small scale only engine"

Said after the profile of the graph index's very wide writes (docs/evidence/wide-write-profile-2027-01-01/README.md).

**Read by the agent (not the owner's words):**
- The roaring engine is the likely one for full scale. The more complete permissions (TK-412) are not a target for the graph index, and are not urgent.
- The graph index gets one more attempt on the current Confluence and Jira: TK-411, with TK-351 and TK-384. If the result is not close to the set and roaring engines, the likely outcomes are to archive it or to keep it for small sites only. That choice is the owner's, when the figures are in.
- "Within spitting distance" has no number. The agent brings the owner the figures, and does not decide.
