---
type: Decision
id: DEC-45
title: The graph index reads any query in constant time, linear only in the size of the response
actor: owner
decided: 2026-12-27
session: 2026-12-26a
decision_status: ACCEPTED
body_sha: sha256:f3d543dd026a5e9d757105dbe2602c8fe87d48aba83c43e507500160feb58ec9
---

"Wait the graph index was supposed to materialize every permission , why isn't it doing that? Don't we have a materialized virtual entity that links to everything that can see it or that it can see?"

"Hmm if you build option 2 now does it change the cost of building option 1? I still do think the point of the graph index is constant time reads for any query, albeit linear in the size of the response (unless I just ask for a count)"
