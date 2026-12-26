---
type: Task
id: TK-325
title: 'Scale benchmark: realistic team-scoped Jira tenant profile, SQLite and PostgreSQL'
brief: Measure, do not tune; parameters cited to owner words or public data; assert the PG dialect
pri: LATER
state: open
deps: []
source: session 2026-12-08b
created: 2026-12-08
moved: 2026-12-13a
updated: 2026-12-26a
---

Scale benchmark: a realistic team-scoped Jira tenant profile (owner sizing + public data), graph and set engine on SQLite and PostgreSQL (size M).

## What
TK-314 measured Jira with 1,000 users in one flat organisation where most users see most issues (`open`; `scoped` still wide). That is the worst case for the graph index's closure (rows ~ users x visible issues, ~5k rows per issue; docs/tk314-scale-results-2026-12-06.md section 3.4). Add a profile shaped like the owner's real tenant and re-run both backends on it, on SQLite AND on PostgreSQL (scripts/pg_local.sh).

Owner's words, 2026-12-08 (verbatim): "Hmm realistically jira projects are only seen by a few teams and teams are like maybe 5-20 people? Each project is likely to have maybe 1-2k issues, each person is gonna be in at least one team (sometimes up to 3) and each team should have at least one project (sometimes up to 2). The largest project by far ice ever seen internally is the it helpdesk "project"  which has 10k+ issues, but that's unusual, people don't usually file that many things per day, so even after 5 years I don't think we have more than 3k issues for 90+% of projects. Any real life data about projects tasks, teams, etc stats or distributions? Maybe we can model it after the real atlassian? Or whatever is public anyway, they probably do have 10k+ issues visible to 10k+ users, but then again they also have a real database and not SQLite, at this scale postgres would probably be faster"

Distributions: the owner's sizing above, cross-checked against public data (research doc docs/jira-workload-distributions-2026-12-08.md, being written 2026-12-08b). Include one outlier helpdesk-style project (10k+ issues) and one public project visible to everyone, so the tail is measured too.

## Why
Whether the graph index can serve the owner's real tenant decides the open goal question from the 2026-12-08b rerank (does the graph index need tenant scale, or only a realistic per-team visibility?). DEC-22: perf is a bound.

## Acceptance
- Profile generator in the TK-314 harness, parameters cited to owner words / the research doc.
- Both backends, SQLite and PG, at the owner's tenant size: build, check, lookup, lookup_reverse, single writes; answers equal (controls as in TK-314).
- Results doc with READ / REASONED labels; the goal question re-stated with the numbers.

## Traps
- A PG number without `ZANZIBAR_TEST_DSN` set is a SQLite number: assert the dialect in the record.
- Do not tune the graph index here; measure it.

## Read first
docs/tk314-scale-results-2026-12-06.md; the TK-314 harness (find it from that doc's section 6 Reproduce); docs/jira-workload-distributions-2026-12-08.md.

## Log

- 2026-12-08b (claude-code/claude-opus-5-5): Owner words 2026-12-08 (verbatim), on the IT helpdesk outlier: "Yes true I think tickets are only shared to the helpdesk team and the submitter plus a few manually chosen people each time, the highest I've seen is 10-15 per issue when it involved a whole team's request and they were all added to watch it". Model the helpdesk project as service-desk shaped: agents (the helpdesk team) see all its issues; each issue adds its reporter plus 0-15 named participants (typical few, max 10-15).
- 2026-12-12a (claude-code/claude-opus-5-5): rerank 2026-12-12a: NEXT first. Answers the open perf-bound question (DEC-22/DEC-37, G-3); TK-326 steps 2-4 wait on its numbers.
- 2026-12-12b (claude-code/claude-opus-5-5): DEC-42 (owner, 2026-12-12) sets the lookup bar: wall-clock per lookup, 0.5 s target, over 1 s slow, ~1 s fine for 100-1,000 results. Measure both backends against it, quote result size with every time; tenant-size answers (24k-243k ids) will need paging, raise that with the owner with the numbers.
- 2026-12-13a (claude-code/claude-opus-5-5): Owner pick 2026-12-13 (AskUserQuestion answer verbatim: "TK-325 out (Recommended)"): LATER, to make room for the TK-333 probe in NEXT; the probe measures tenant-scale lookup. Still a milestone exit criterion in the charter.
- 2026-12-22a (claude-code/claude-opus-5-6): Paused; benchmark on branch tk325-tenant-bench (WIP commit, not merged, not gated, no run at scale). Two blocking findings open: the one-digest test stays green with a constant digest (also survives: digest = size, reverse filter time 0), and Target.size_mb counts indexes twice on PostgreSQL. Reports: docs/evidence/tk325-agent-reports-2026-12-23.md there. Next: fix both, re-check, merge, raise the floor, then the runs smallest first.
- 2026-12-23a (claude-code/cloud): Code half done and merged into claude/zealous-cray-qr926i (44f2418, 3522eec): digest pins compare with brute-force answers and move on any single element; Target.size_mb counts each PostgreSQL index once. Independent verifier: first round FAIL (partial digests survived), second PASS (13 own mutations red). OWED: full gate at integration, then the scale runs, smallest first, on an idle machine; no timing exists yet.
- 2026-12-26a (claude-code/cloud): 021387e: TK-325: cite TK-314 with its hyphen (two record tests were red); TK-332, TK-341 progress
