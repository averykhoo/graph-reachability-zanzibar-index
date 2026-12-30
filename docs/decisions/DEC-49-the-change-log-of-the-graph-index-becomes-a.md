---
type: Decision
id: DEC-49
title: The change log of the graph index becomes a setting, off by default, after the bulk write
actor: owner
decided: 2026-12-29
session: 2026-12-26a
decision_status: SUPERSEDED
body_sha: sha256:456cdfd9270de006623f8bde60359e0668eb0aa69ca2e7e523c085ace0acc659
status: deprecated
superseded_by: DEC-50-the-change-log-of-the-graph-index-is-removed-a.md
---

**Owner, 2026-12-29 (verbatim):** "why not stop writing this log entirely"; then, asked "Do you want me to plan for the log being off by default, once the faster bulk write is built and checked?": "yes lets do that"

Said about the change log of the graph index (the outbox, `DeltaOutbox`): one row for every permission that appears or disappears, about 63 million rows for one grant of a big project on full Jira.

**What was proposed, and agreed to:**
- The log becomes a setting that is off by default. It is on in our tests, and for anyone who wants to follow the changes.
- Order: the faster bulk write (TK-403) is built and checked first with the log still on, because the log is how the new calculation is checked. Then what the `and` / `but not` rules need during a write is kept in memory, and the log goes off by default.
- Someone who turns the log on later takes a fresh copy first. Both settings stay tested.
- The format of the log does not change (one row per permission).
- The tuple log (`TupleLog`), the source of truth, is not touched by this.
