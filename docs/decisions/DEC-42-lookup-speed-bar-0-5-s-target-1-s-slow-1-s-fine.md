---
type: Decision
id: DEC-42
title: 'Lookup speed bar: 0.5 s target, 1 s slow, ~1 s fine for 100-1,000 results (DEC-37 bar, TK-228)'
actor: owner
decided: 2026-12-12
session: 2026-12-12b
decision_status: ACCEPTED
body_sha: sha256:0764613d8b8f959951e2d715c8c524c5944ae0dee803db1be4e00a4f40636382
---

Owner, 2026-12-12, verbatim, answering TK-228's open question (what multiple of DEC-37's DB-query yardstick a lookup may cost):

"Um I guess my benchmark would be half a second for the query, anything over a second is quite slow (although it does depend on the number of things returned, but for someone who has maybe a hundred or thousand things a second seems okay"

Reading (agent's, PROVISIONAL): the bar is wall-clock per lookup call, not per-id multiples of a PK SELECT. Target <=0.5 s per lookup; >1 s is slow. For a subject whose answer holds about 100-1,000 ids, up to 1 s is acceptable (so roughly <=1 ms per returned id at 1,000 ids, looser than the <=1 PK-SELECT (~75 us) per id proposed in docs/tk228-lookup-measurement-2026-12-09.md Q2). Answers far beyond ~1,000 ids (the 24k-243k-id tenant lookups measured on TK-228) cannot meet a 1 s bar by any constant-factor fix, so they need paging (a first-page bar at the same 0.5-1 s) - an API question for the owner when TK-325's numbers are in. Applies to both backends' lookup; TK-325 measures against it.

## Amendments

- **2026-12-12c (claude-code/claude-opus-5-5):** Owner, 2026-12-12, verbatim, correcting the reading above:

  "For someone with 100 I think 1s is still kinda slow tbh, 1k plus and 1s maybe okay due to paging but ideally still under 0.5s, I feel like the graph engine would get it all in 0.5,does it not? Maybe  I should be able to get a roaring bitmap per user in constant time? Although I guess this is a slightly new architecture but it does seem like a reasonable standard"

  Corrected reading (agent's, PROVISIONAL): the target is under 0.5 s per lookup at every result size; 1 s is tolerable only for 1,000+ results, and then only because paging bounds what the user waits for. For ~100 results, 1 s is too slow. The owner also asks whether a per-user roaring bitmap retrievable in constant time should be the standard (a new architecture; open question, raised in chat 2026-12-12c).
