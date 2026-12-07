---
type: Decision
id: DEC-37
title: Accept the PROVISIONAL TK-305/TK-313/TK-309 rulings; read DEC-22's speed bar in absolute milliseconds scaled to DB query latency
actor: owner
decided: 2026-12-07
session: 2026-12-07b
decision_status: ACCEPTED
body_sha: sha256:4f55cc84c79a41707d561e46f393b04a27ad97847d3690d75f9e965ac803e3f2
---

Owner, 2026-12-07, verbatim, answering three items raised in chat (the PROVISIONAL fable rulings on TK-305 items 1 and 5 and on TK-313/TK-309; TK-301's corrupted-record CI proof, local proof or a throwaway red branch; TK-228's reading of DEC-22's "not much slower than brute force" at small scale):

> okay to all, and we can consider "not much slower" in absolute terms, e.g., some number of milliseconds? scaled to a db query latency?

Reading (agent's): the PROVISIONAL rulings listed are accepted as stated on their rows. DEC-22's speed bar is read in absolute terms: the graph index's per-operation latency is measured in milliseconds against a reference DB query latency on the same backend, not as a ratio to the set engine at small scale. The exact bar (which reference query, which multiple) is to be proposed, measured and confirmed with the owner on TK-228. Which TK-301 option "okay to all" picks is asked back in chat, since one option is a push.
