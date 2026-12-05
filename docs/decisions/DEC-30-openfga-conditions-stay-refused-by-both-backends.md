---
type: Decision
id: DEC-30
title: OpenFGA conditions stay refused by both backends
actor: owner
decided: 2026-12-05
session: 2026-12-05b
decision_status: ACCEPTED
body_sha: sha256:6485c9fbe73f8642b686ccd286c6734886edecc1d27200f3b8de72b18649cfd1
tasks: [TK-321]
---

Conditions aren't possible to have in the graph index afaik since they're dynamic and also mean the rest of the lookup might be invalidated unexpectedly
