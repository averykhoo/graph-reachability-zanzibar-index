---
type: Decision
id: DEC-28
title: Keep the toy Confluence fixture only if it samples an otherwise-unsampled shape
actor: owner
decided: 2026-12-05
session: 2026-12-05b
decision_status: ACCEPTED
body_sha: sha256:f4133f12cead668aaf330649acce315281047e1b976681a51e77f0566f51a641
tasks: [TK-311]
---

If the toy fixture has a shape that's otherwise not sampled we should keep it, otherwise we don't need it, reason being we want coverage of shapes so we know the tests are comprehensive

Why does the graph engine refuse the shape and how does 312 plan to fix it? Are there any other deviations between graph and set? I thought we said we were going for equivalence in what they accept for now?
