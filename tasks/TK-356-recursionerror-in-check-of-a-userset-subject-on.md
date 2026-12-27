---
type: Task
id: TK-356
title: RecursionError in check() of a userset subject on deep parent chains (graph index)
brief: A check whose subject is a group fails about 100 page levels down; a person is fine
pri: LATER
state: open
deps: [TK-369, TK-381, TK-386]
source: session 2026-12-23a
created: 2026-12-25
moved: 2026-12-23a
updated: 2026-12-26a
---

## What
- `check()` with a userset as the subject (`group:x#member`) raises `RecursionError` when the answer goes through about 100 levels of parent pages. A person's check at that depth is answered. An error, never a wrong answer. The read path does it, with both builders, so it is older than the streaming builder whose check found it. RUN by the builder's agent; not reproduced by a second one.
- To do: a directed test at 100 and 1,000 levels for check and lookups of a userset on both backends, then a loop in place of the recursion.

## Log

- 2026-12-23a (claude-code/cloud): Second fault on the same read path (independent checker, RUN; also with the incremental builder): a check of a userset subject takes exponential time on dense data cycles. can_view: (owner or can_view from parent) but not banned, every page parent of every other: 0.05 s at 5 pages, 0.26 s at 6, 1.6 s at 7, 12.0 s at 8. A small store can hang a reader, so fix both together (visit each key once).
- 2026-12-26a (claude-code/cloud): RUN by the TK-379 agent, not checked by a second: on full-size Jira a group as the subject of "what can X see" cannot be answered at all by the graph index. `src/zanzibar/graphindex/wildcard.py::WildcardIndex._self_lookup` asks one check for each derived entity: at least 2,000,000 at 5.4 ms, about 3 hours. The owner wants group questions in the final benchmark, so this row must also make that lookup work by sets (or record it as a refusal). See docs/tk379-see-all-2026-12-27.md.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-27, on the slow group lookup: "Wait that doesn't make sense, what any entity is linked to is an o(1) number of queries to the graph index db, why would a group lookup be 5 mins?" The owner is right about the design: this is a shortcut in the code, not a limit of the index. READ first-hand by the coordinator: wildcard.py::_lookup serves a person from the closure (plus the residue); for a userset subject it calls ::_self_lookup, which reads the closure for the plain relations but for every relation with and / but not loops over ::_entity_names of the type and calls check on each, and that check evaluates the rule live (::_derived_read_eval). Cause: TK144 made a group a member of itself at read time, and the stored residue holds the answer without that self-membership, so the stored answer is not used. TK-162 had already measured the loop as linear. Fix to build (REASONED, not built): read the reachable set once for each seed node of the group, take the positive leaf nodes of each rule as the candidates, and evaluate the rule over sets (union, intersection, difference) stratum by stratum, instead of one check per object. Relations inherited from a parent need care, as does star coverage. The referee is the present loop on small worlds plus tests/oracle.py. Build after TK-381, which edits the same lookup code.
- 2026-12-26a (claude-code/cloud): Direction changed by the owner's DEC-45 (2026-12-27): constant-time reads for any query. So the plan is option 1, STORE the answers of group subjects under and / but not with the self-membership included, and read them like a person's; the read-time set evaluation of the earlier comment is not built as the product path. Agent's calls, PROVISIONAL: (1) a design with a small prototype comes first, because the write cost and the size are unknown and some group subjects have no node; (2) it changes stored data, so it goes with TK-382 into the tables of the cut-over TK-372, and indexes are rebuilt once; (3) counts without listing are part of the design.
- 2026-12-26a (claude-code/cloud): Design and prototype done: docs/tk356-stored-group-answers-2026-12-27.md (merged). The stored residue answer is right for a group except on the group's own object and, for a few shapes, where other relations rewrite to the subject's (0 exceptions outside that in 6,713 random worlds; argued from the oracle, NOT proven in Lean). This row is now step 1: a group reads the stored answer like a person, only the schema-named own-object keys are evaluated; no stored data changes. MEASURED on SQLite, small sites: what can a group see, Jira 1,000 tickets, 5.8 s to 0.05 s; check of a group 1,000 pages down, RecursionError to 1.2 ms. New fault it also fixes: who can see Y raises RecursionError for a page 100 levels down, for any caller. Step 3 is TK-384, counts are TK-385. Next: a second agent attacks the claim; then build after TK-381. PROVISIONAL: the changed modelled read (SelfRead.lean checkRAux) is logged in CORRESPONDENCE.md section 7 and proven later.
