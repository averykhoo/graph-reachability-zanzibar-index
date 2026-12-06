---
type: Decision
id: DEC-33
title: Fast checks per commit, full gate per batch and before every push
actor: owner
decision_status: ACCEPTED
decided: 2026-12-06
session: 2026-12-05c
body_sha: sha256:dbbc67e753cf72c424f0a9b0ce0a7255caf4915189bb9d97ab83074e578b831e
---

Owner, 2026-12-06 (verbatim):

> Should we build more and run the gate less often? The full gate takes a lot of time and I think we can afford to rely on the faster tests for most tasks

The agent proposed (2026-12-06): while building a row, run only the tests for the modules it touches (plus `lean` when `*.md` or Lean changed); commit locally on that fast check, saying so in the message with the tests run; run the full phased gate once per batch and before every push (push rule unchanged); keep the full gate immediately for algorithm changes (plus the fuzz sweep), locking/PostgreSQL work, and edits to `verify.sh`, floors or goldens; change the CLAUDE.md commit rule accordingly; file a task on whether the tiles must depend on `tasks/`.

Owner, 2026-12-06 (verbatim), in reply:

> Yes okay
