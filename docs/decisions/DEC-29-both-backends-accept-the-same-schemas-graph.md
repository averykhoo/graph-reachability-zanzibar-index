---
type: Decision
id: DEC-29
title: 'Both backends accept the same schemas: graph catches up, or both refuse shapes with no known use'
actor: owner
decided: 2026-12-05
session: 2026-12-05b
decision_status: ACCEPTED
body_sha: sha256:9552869fbc92acbc19eca05f0100f1658b863fb2c566cee14e2cf38470faab75
tasks: [TK-320, TK-311]
---

Okay then keep it, maybe call it simplified confluence? Or yeah just rename it, it's so generic that it could be anything. 

Also are there any useful or new shapes in the openfga samples? https://github.com/openfga/sample-stores/tree/main/stores

Both backends accepting the same thing seems ideal to me, ideally we bring the graph engine up to speed with whatever the set engine supports but if the feature isn't super important (no use cases yet) then we can just refuse with a warning that whole not impossible it's not supported as there's no known use for it yet

Okay lmk if that answers everything
