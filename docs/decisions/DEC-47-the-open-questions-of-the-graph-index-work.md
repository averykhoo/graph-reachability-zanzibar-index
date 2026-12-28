---
type: Decision
id: DEC-47
title: The open questions of the graph index work, ruled on the owner delegation
actor: owner asked
ruled_by: claude-code/fable
decided: 2026-12-28
session: 2026-12-26a
decision_status: PROVISIONAL
body_sha: sha256:57833f6ae9236b686bc5489b3048282495e82ce0ae28148bed5c0885cb2025c7
---

"Pass fable all the questions and let it decide, but you can bring it back to me if it needs me"
(2026-12-28, DEC-46)

## Ruling

Ruled by a fable subagent on the owner's delegation; only the quote above is the owner's words. Reasons and evidence: docs/evidence/open-questions-ruling-2026-12-28.md.

1. Going back to an old release: a written instruction, with 0.1.4 (which carries TK-390) as the rollback target; for 0.1.3 or older, rebuild with the old library before any old process serves. Nothing is written into an old table to protect it.
2. TK-390 and TK-391 both go into 0.1.4. It is cut before the table rename (S1). The tag stays the owner's.
3. A comparison of old and new may pause writes; on a copy of the database it needs no pause of the live one.
4. CLAUDE.md names the two read-only side sessions that use REPEATABLE READ (snapshot_read, _read_one_state).
5. The scoped residue check (TK-389) stays the recommended production setting; the new CLAUDE.md sentence lands with its merge.
6. The burst of PostgreSQL log bytes for a small write after a checkpoint is accepted and documented. Reopen only if the steady total is over 3 times today's.
7. The provisional calls of the handoff and the cut-over plan stand. TK-384 may be built after S10, but before the final run (TK-376) and before the breaking version. Small PostgreSQL cells are optional for speed only.
8. A lookup that lost three tries may hold writers off for one read (TK-380), without a bound for now.
9. No second environment or session for now.
