---
type: Task
id: TK-409
title: Delete the retired task tool scripts/task.py and its tests
brief: Owner said yes 2026-12-31; keep the unfiled-id check and the HANDOFF.md width cap alive
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-31
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Owner, 2026-12-31, asked whether to delete the retired task tool and its tests: "Are all tasks migrated? Then okay yes since the tool isn't needed anymore".

Migrated: yes. `docs/evidence/board-import-check-2026-11-03.md` (byte-equal bodies, equal frontmatter, sabotaged) and a second script on 2026-12-31 (every line over 40 characters of every old record at `4826a01` found in its new record).

To do:
- Delete `scripts/task.py`, `tests/test_tasktool.py`, `scripts/measure_glyphs.py` if it serves only the tool, and the readers of it in `tests/test_handoff_lint_warn_budget.py` and `tests/test_tk130_handoff_size_caps.py` (move what still guards `HANDOFF.md` to `handoff_lint.py`'s own constants).
- Before that: `test_shipped_config_is_measured_not_an_example` also refuses an unfiled task id cited anywhere in the repo. Prove by a planted id that `handoff_lint.py`'s citation check still catches it, or move the check.
- `.gitattributes`, `context.toml` line 351, `scripts/gate_status.py`, `tests/test_read_scope_guard.py`, `CLAUDE.md`, living docs (`docs/README.md`, `docs/gate-runbook.md`, `docs/latent-gaps.md`, `docs/spec-deviations.md`, `docs/perf-next-round.md`, `docs/architecture/`): the command is `context-engine task ...` now. `tasks/config.json` and `tasks/retired-ids.txt` stay while `handoff_lint.py` or its tests read them.
- Floors in `formal/verify.sh`, recounted.

## Log

- 2026-12-26a (claude-code/cloud): The unfiled-id check already lives on in scripts/handoff_lint.py::check_task_citations: planted ids in CLAUDE.md, docs/README.md, docs/runbooks/gate.md, a source file and tests/oracle.py (scratch copy, 2026-12-31) all went red there. The engine lint catches none of them (it reads records only); fed back in docs/context-engine-feedback.md.
- 2026-12-26a (claude-code/cloud): closed: Merged: scripts/task.py, tests/test_tasktool.py and three scripts that only served the tool are deleted. A second agent found no lost guard of anything living; the table is docs/evidence/tk409-task-tool-removal-2026-12-31.md. Open records that still quote scripts/task.py mean context-engine task show.
  residual risk: RISK-51
