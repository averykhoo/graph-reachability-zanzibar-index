---
type: Decision
id: DEC-24
title: "Atlassian-on-zanzibar: library owns arbitrary-schema support, correctness and scalability; migration is the app's"
actor: owner
decided: 2026-12-03
session: 2026-12-03a
decision_status: ACCEPTED
body_sha: sha256:f04ae7559cb9eb0787ce48c83ee107526092f351de7d03ebbf47ee82ba11bcaf
---

tbh our current perf/speed seems fine, this delta is largely batching features, and the rest is benchmarks and even more tests (some against a specific jira schema) which is pretty much correctness and scalability which i am interested in. jira migration is the other repos job yes, but ensuring support for it (or for any arbitrary schema really) and correctness should be here.
