---
type: Task
id: TK-319
title: 'Gate: task/doc-only changes re-run lean + reader tests, not all ten phases'
brief: 'an excluded path fails open: readers list must be guarded and sabotaged'
pri: NOW
state: closed
deps: []
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-11a
updated: 2026-12-11a
status: deprecated
closed: 2026-12-11a
---

Gate: a task/doc-only change re-runs only lean + the tests that read those files, not all ten phases

Owner 2026-12-03 (DEC-27). Today any edit under tasks/ or HANDOFF.md stales every test tile in
scripts/gate_status.py (CODE_SCOPE_MD_KEEP), and any *.md edit stales lean, so a records-only
commit or a push after one costs the full ~50 min ten-phase gate. The engine already supports a
code scope with `readers` (context.toml [gate.scopes.*], `gate run --readers`,
`gate status --require <scope>+readers`), but this repo has [gate] command = [] and uses
verify.sh + gate_status.py.

Acceptance:
- A code scope whose exclusions are exactly the record/doc paths no test reads, and a `readers`
  list naming every test that reads an excluded path (census: grep tests/ and formal/conformance/
  for reads of tasks/, HANDOFF.md, docs/, CLAUDE.md, context.toml; cite file::symbol).
- The census is guarded mechanically (context_engine.scope_guard or a repo test): a test that
  reads an excluded path but is not in `readers` fails. Sabotage: drop one reader from the list,
  watch the guard go red; record the literal output.
- gate_status.py (or the engine's gate) reports a records-only change as covered after lean +
  readers only; a code change still demands all ten phases. Pin both directions.
- docs/gate-runbook.md and CLAUDE.md § Gate say which command is the gate for which change.
- The push rule (every push runs the whole gate) is decided explicitly: either a push whose code
  scope is unchanged since a green full run counts as gated, or it stays full; record the call.

## Traps
- An exclusion fails OPEN: a test reading an excluded file that is missing from readers lets a
  broken record through silently. That is why the guard and its sabotage are acceptance, not polish.
- tests/test_tasktool.py pins the task corpus; handoff_lint.py reads HANDOFF.md/CLAUDE.md (via lean).

## Read first
- docs/gate-runbook.md; scripts/gate_status.py::CODE_SCOPE_MD_KEEP; context.toml [gate];
  docs/runbooks/gate.md (engine gate, readers).

## Log

- 2026-12-10a (claude-code/claude-opus-5-5): Owner, 2026-12-11, asked mid-gate: "Can you run the python gate concurrently to the lean test?" Not today: verify.sh takes one repo-wide gate.lock per phase (scripts/gate_lock.py). Scope here should include a lean-vs-python lock split so lean and tests tiles can run side by side. Owner picked this row as NOW the same day.
- 2026-12-11a (claude-code/claude-opus-5-5): Merged scope from TK-328 (PROVISIONAL, coordinator call 2026-12-11): plan in docs/tk328-records-vs-gate-2026-12-11.md option C -- split lean into lean (proof steps, narrower key: t2a minus docs/ledger, context.toml, *.md except formal/CORRESPONDENCE.md) and a ~1-min records phase (handoff_lint 4f, doc_counts --check 4e, live reader tests, context-engine lint); drop tasks/ and HANDOFF.md from CODE_SCOPE_MD_KEEP. Lock split: tests tiles may run beside lean, conf tiles must not (zcli rebuild race, gate_lock.py docstring). Open calls 2-4 in that doc.
- 2026-12-11a (claude-code/claude-opus-5-5): Owner, 2026-12-11, verbatim: "We may as well do 319, it is helpful". Scope = the merged TK-328 plan (option C). TK-329 (gate fail-open, same files) goes to the same builder.
- 2026-12-11a (claude-code/claude-opus-5-5): closed: Built in 844afee: records phase + t2p lean key + class locks with heartbeat + read-scope guard; record-only writes now stale only records (~2 min); tests tiles run beside lean/conf. Verified (FAIL->PASS->PASS). Gate COVERED, wall 7247 s two-lane. Map docs/tk319-records-phase-2026-12-11.md. Follow-up TK-330.
  residual risk: RISK-20
