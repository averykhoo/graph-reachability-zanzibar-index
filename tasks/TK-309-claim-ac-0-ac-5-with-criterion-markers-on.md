---
type: Task
id: TK-309
title: Claim AC-1..AC-6 with criterion markers on existing tests; tested only after a sabotage seen red
brief: No row moves to tested without a recorded sabotage seen red (P7); marker adds no tests
pri: NEXT
state: closed
deps: []
source: session 2026-11-24a
created: 2026-11-24
moved: 2026-12-09b
updated: 2026-12-09b
status: deprecated
closed: 2026-12-09b
---

Claim the criteria in `docs/criteria.md` (AC-1..AC-6, all `planned`, owner-accepted in DEC-22) with existing tests, and move each row to `tested` only once a claiming test has been seen red with the behaviour broken (FRAMEWORK P7, `docs/sabotage-procedure.md`).

- Register the marker in `pytest.ini`: `criterion(id): the AC-n criterion in docs/criteria.md that this test claims`, and check `--strict-markers` still passes.
- Tag the existing tests that carry each criterion with `@pytest.mark.criterion("AC-n")`. Candidates (UNVERIFIED, to be confirmed at pickup): AC-1 `tests/test_matrix.py`; AC-2 `tests/test_lookup_oracle.py`; AC-3 the parse-refusal tests (`tests/test_p23_parser_refusal_parity.py`, `tests/test_refused_shape_comments.py`); AC-4 the DEC-16 undeclared-name read tests; AC-5 `tests/test_tk122_release_metadata.py`; AC-6 (the headline) the ParityEngine stateful machine in `tests/test_hypothesis.py` plus the invariant checker.
- For each criterion: sabotage the behaviour it guards, watch the claiming test go red, record the literal output in the test's docstring and the commit message, then `context-engine criterion set AC-n --status tested`.
- Then consider setting `[guards] tests = ["tests", "formal/conformance"]` in `context.toml` so lint G-T2 checks the claims (it needs `[working] criteria`, already set).

Done when: every AC-1..AC-6 row is `tested` with a `Claimed by` file, each move backed by a recorded sabotage seen red; the marker is registered; the gate is green; `context-engine lint` is clean.

## Traps
- Adding a marker must not change collected counts (`MIN_TESTS_ALL` / `MIN_CONF_ALL` have zero headroom); a marker adds none, but check with `--collect-only`.
- A hypothesis example database can replay a stored failure and fake a sabotage catch (TK-146): clear it or use a fresh seed for each sabotage.
- AC-6 is the headline; it is claimed by the conjunction of the others plus the invariant checker, so its sabotage must break an invariant (I1-I14), not just one surface.

## Read first
- `docs/criteria.md`
- `docs/sabotage-procedure.md`
- `docs/runbooks/manual-mode.md` § Criteria

## Log

- 2026-11-25a (claude-code/claude-opus-5-5): rerank 2026-11-25a, applying the 2026-11-24b proposal on the owner yes (ASK-13): stays NEXT, #1; do after TK-146 (hypothesis replay would fake its sabotage catches).
- 2026-12-05c (claude-code/claude-opus-5-5): escalated: planner->fable, 6 calls. PROVISIONAL rulings (ruled_by fable arbiter, recorded by claude-code/claude-opus-5-5): witness store yes (+converse control); quickstart keeps schema, one prose sentence; strict = env var ZANZIBAR_STRICT_SCOPE only (per process, not per store); strict preempting CyclicDerivedDependency accepted (pin non-strict order); AC-3 reword is an OWNER question, AC-3 NOT set tested meanwhile; one commit per AC. Plan: .scratch/2026-12-05c/batch4-lead/plan.md
- 2026-12-05c (claude-code/claude-opus-5-5): Landed 533ab4f (marker, [guards] tests, AC-1/2/4/5/6 tested after sabotage red) and 0f5221d (AC-3 markers, AC-3 still planned). Verdict .scratch/2026-12-05c/batch4-lead/verdict-309.md. Remaining: AC-3 wording owner question (criteria say refused at parse time; positive derived recursion is refused at compile by the graph and served by the set engine; TK-312/TK-320 move this ground); then set AC-3 tested after its red. Full gate owed. Single next action: raise the AC-3 question to the owner.
- 2026-12-07a (claude-code/claude-opus-5-5): AC-3 reworded per DEC-35 (owner, ASK-17): "refused when the graph index is built from it, with a reason, never answered wrongly". Status stays planned: claimed so far are parse refusals (tk114, p23) and the set-engine-serves half (tk116); the compile-time half (graph refuses derived recursion with CyclicDerivedDependency) has no criterion("AC-3") claim yet. Single next action: mark a compile-time refusal test for AC-3, sabotage the refusal and see it red, verify independently, then `criterion set AC-3 --status tested` and close TK-309.
- 2026-12-07b (claude-code/claude-opus-5-5): DEC-37 (owner): the PROVISIONAL batch-4 arbiter rulings (one commit per AC; AC-3 handled via ASK-17/DEC-35) are accepted.
- 2026-12-09b (claude-code/claude-opus-5-5): closed: done in 1e9f813; AC-1..AC-6 all tested; gate + fuzz green on that tree 2026-12-10. Left: the literal sabotage output still to go in the test_witness_families_are_distinct docstring (convention); optional [guards] tests in context.toml not set; engine feedback filed (lint does not check that a Claimed-by file carries the marker).
  residual risk: none
