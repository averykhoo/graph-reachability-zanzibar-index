# TK-409: what the retired task tool's tests guarded, and where it went

**FROZEN 2026-12-31** (TK-409). Provenance for the deletion of `scripts/task.py`, `tests/test_tasktool.py` and the
scripts that served only the tool. Every planted fault below ran on a scratch clone; the ids `TK<98765>` are
written with angle brackets here because the citation check refuses a spelled one.

## What the deleted files were (first-hand READ)

- `scripts/measure_glyphs.py`: counted non-ASCII code points against `task.py`'s fold table.
- `scripts/measure_stale.py`: measured row ages to tune `tasks/config.json` `stale_days`, a knob only `task.py` read.
- `scripts/trial_metrics.py`: the instrument of the task-tool trial (`docs/tasktool-trial-protocol.md`, FROZEN).

## The criterion

A test is kept alive elsewhere if it could go red from a change to something other than the tool itself. In
`tests/test_tasktool.py` the only reads of the living tree were the walk for cited ids and the `budgets` of
`tasks/config.json`. Everything else ran the tool on fixtures, or on the board frozen at commit `4826a01` that it
read from git. `task.py` refuses the engine's tree, so no tool check had run on the live board or the live note
since 2026-11-03 (`formal/verify.sh` step 4g retired).

## Groups

| tests in `tests/test_tasktool.py` | guarded | verdict |
|---|---|---|
| `test_shipped_config_is_measured_not_an_example`: the walk | every cited task id resolves | LIVING: `handoff_lint.py::check_task_citations` (planted faults A) |
| the same test: floor, provenance, `stale_days`; `test_a_missing_floor_*`, `test_a_disabled_floor_*`, `test_new_ratchets_*`, `test_sabotage_check_min_parsed_*`, `test_sabotage_live_min_parsed_floor`, `test_sabotage_live_blind_parser` | the tool's parse floor over its own tree | tool; a deleted record is now engine G-W7 (B) |
| `test_board_stays_under_its_size_ceiling`, `test_promote_refuses_budget_*`, `test_regression_zero_now_message_*`, `test_sabotage_check_pri_budget_*`, `budgets` in config | NOW and NEXT caps | LIVING: engine G-W5 and `check_priority_capacities` (B); the two copies of the number stay pinned (C) |
| `test_sabotage_check_ids_unique`, `_filenames`, `_enums_moved`, `_enums_open_blank`, `_enums_closed_bad`, `_enums_updated`, `_enums_stamp_order`, `_enums_source_*`, `_labels`, `_closed_field`, `_parses`, `test_sabotage_live_enums_*`, `test_lint_check_4_*`, `test_id_is_the_address_*`, `test_non_task_md_*`, `test_lint_clean_on_a_good_tree`, `test_lint_prints_one_violation_per_line` | the tool's record schema | tool; the engine records' schema, ids and files are engine lint (B), except an unknown label and a dangling parent, which lint clean there (F2) |
| `test_sabotage_check_deps`, `_deps_cycle`, `_deps_related_*`, `_parents`, `test_dep_add_refuses_*`, `test_regression_set_parent_*`, `test_parent_depth_*`, `test_related_is_navigation_*`, `test_sabotage_wp_parent_depth_*` | the tool's dependency graph | tool. The engine does NOT hold the cycle or hand-edit halves (D) |
| `test_lint_check_12_*` (three), `test_board_refuses_a_missing_or_overlong_banner` | the `## Banner` of `HANDOFF.md`: present, single, capped in lines and width | width: engine route cap. Presence and duplicates: engine G-W1, G-D8. Banner line cap: nothing, so MOVED to `handoff_lint.py::check_banner_size` with the width cap (E) |
| `test_the_banner_may_not_carry_a_glyph_*`, `test_board_ascii_under_cp1252` | the tool's console rendering | tool |
| `test_sabotage_rf_path`, `test_sabotage_rf_symbol`, and `GONE_FILES` / `GONE_NAMES` | `## Read first` pointers of the frozen corpus resolving against today's source | frozen history only. Living docs naming a gone file or symbol: engine G-D3 and `anchor_check.py` (F), only for the docs those read (F1) |
| `test_roundtrip_*`, `test_new_allocates_*`, `test_new_id_is_explicit_*`, `test_comment_touch_*`, `test_close_moves_*`, `test_reopen_inverts_close`, `test_ready_excludes_*`, `test_board_footer_*`, `test_regression_empty_message_*`, `_title_stays_*`, `_bracketed_title_*`, `_session_key_*`, `_lettered_created_*`, `_write_ops_refuse_*`, `_reopen_names_*`, `_comment_keeps_*`, `test_unknown_id_*`, `test_counts_*`, `test_the_moved_updated_split_*`, `test_source_is_written_once_*`, `test_retired_verbs_*`, `test_list_truncation_*`, `test_list_parent_filter_*`, `test_set_refuses_*`, `test_brief_*` (two), `test_show_renders_*`, `test_new_help_*`, `test_lint_reads_no_board_*`, `test_sabotage_wp_ack_*`, `_wp_mechanical_*`, `_wp_source_validation_*`, `test_sabotage_bprime_*` (three), `test_the_sabotage_record_is_complete`, `test_asks_*`, `test_board_prints_one_asks_line_*`, `test_an_ask_at_now_*`, `test_asks_line_is_printed_*`, `test_ask_age_*`, `test_sabotage_ask_*`, `test_an_engine_tree_is_refused_*`, `test_a_tree_without_the_engine_config_*` | the tool's ops and views | tool. The ask nag on the live board is `handoff_lint.py::check_session_receipt`, pinned by `tests/test_handoff_lint_b_prime.py` |

## Planted faults and literal output

**A. Cited unfiled id** (`scripts/handoff_lint.py`, one plant at a time; rc=1 each). Planted in `CLAUDE.md`,
`docs/README.md`, `docs/runbooks/gate.md`, `scripts/pg_leg.py`, `tests/oracle.py`, `formal/README.md`,
`userdocs/index.md`, and the hyphenated form in `docs/README.md`:

    FAIL: task citations: TK<98765> (first seen in CLAUDE.md) resolves to no task. ...

`context-engine lint` stays clean on the same plants (recorded in the TK-409 log).

**B. Engine lint and handoff lint on the live board.**

    G-W5 tasks: NOW holds 2 (TK-334, TK-409); the cap is exactly 1. ...
    FAIL: tasks/ (...): found 2 NOW open task files ([...]), must be exactly 1. ...
    G-W5 tasks: NEXT holds 9 (...); the cap is at most 5. ...
    FAIL: tasks/ (...): found 9 NEXT open task files ...
    G-D2 tasks/TK-409-...md: id TK-409 is carried by 2 files (...)
    schema tasks/TK-409-...md: has pri 'URGENT'. ...
    schema tasks/TK-409-...md: has no `title`. ...
    schema tasks/TK-409-...md: has no frontmatter. ...
    G-W7 docs/ledger/ops.jsonl: line 97 (import TK-1, ...) names tasks/TK-1-...md, which is not in the tree ...
    G-W7 docs/ledger/ops.jsonl: line 1456 (new TK-409, ...) ... which is not in the tree ...   [file renamed]
    G-D11 tasks/BANNER.md: has no `type` in an OKF bundle directory. ...

**C. The NEXT cap's two copies** (`context.toml` `NEXT = 6`):

    E       AssertionError: ({'NOW': 1, 'NEXT': 6}, 5)
    FAILED tests/test_handoff_lint_b_prime.py::test_next_cap_matches_the_shipped_tree_budget

The test now reads `context.toml`, so the read-scope guard refused it until it was listed in
`gate_status.py::RECORDS_READERS`: `READ-SCOPE GUARD ... open context.toml`.

**D. Not covered, and not covered before this change either.** `context-engine lint` printed `lint: clean` for
`deps: [TK<99999>]` written by hand, and for a two-item cycle made by `task dep`. Filed in
`docs/context-engine-feedback.md`.

**E. The banner.** Before the new check, a banner over the line cap linted clean in both linters, and so did a
width-121 line in `handoff_lint.py` (engine: `G-D1 HANDOFF.md: 1 lines wider than 120 characters`; its message
says tables are exempt). A missing banner: `G-W1 HANDOFF.md: no ## Banner (<key>) heading`; a second one:
`G-D8 HANDOFF.md: 2 banner headings`. With the new check, on the live note:

    FAIL: HANDOFF.md: the banner is 15 lines, cap 14. ...
    FAIL: HANDOFF.md: banner line(s) wider than 600 characters (BANNER_MAX_WIDTH): banner line 8 is 602. ...

Mutants of the check, run against `tests/test_tk130_handoff_size_caps.py` (and `_b_prime` for the first):

    removed from CHECKS:  FAILED ...::test_the_banner_caps_ride_the_gated_check
                          FAILED ...::test_the_two_checks_are_in_the_list_and_nothing_was_inserted
    heading matched only as the bare `## Banner` (the live heading carries a key; the live lint stays clean):
                          FAILED ...::test_an_overwide_banner_line_is_red_even_at_the_line_cap
                          FAILED ...::test_the_real_evading_line_is_red
                          FAILED ...::test_a_banner_one_line_over_the_line_cap_is_red
    fence ignored:        FAILED ...::test_a_banner_one_line_over_the_line_cap_is_red

**F. A living doc naming what is gone.**

    G-D3 HANDOFF.md: line 42: `src/zanzibar/graphindex/core.py` has no `NoSuchThing` ...
    G-D3 HANDOFF.md: line 42: `scripts/task.py` does not exist (case-exact). ...
    FAIL: HANDOFF.md:42 links to 'docs/zz-gone.md', which does not exist ...
    FAIL: 1 CORRESPONDENCE.md anchor(s) no longer resolve ...

## The readers of the tool in other test modules

- `tests/test_handoff_lint_warn_budget.py`: the dropped test tied `WARN_SPELLINGS` to the tool's fold table. The
  ascii spelling stays pinned; mutant `WARN_SPELLINGS = (WARN,)` fails `test_ascii_spelled_overflow_is_red` and
  `test_mixed_spellings_add_up`.
- `tests/test_tk130_handoff_size_caps.py`: retargeted at `check_banner_size` (E).
- `tests/test_read_scope_guard.py`: two parameters naming the deleted module, dropped.

## Left in place with no reader

`tasks/config.json` has no reader in code now (`context.toml` holds the caps). `tasks/README.md` is only skipped
by name. `tasks/retired-ids.txt` is read by `handoff_lint.py::_tree_ids`. All three are under `tasks/` and were
not touched.

## Found by the independent verifier (2026-12-31)

- **F1.** A gone symbol planted in `docs/README.md`, `docs/gate-runbook.md`, `docs/architecture/overview.md` or
  `formal/ARCHITECTURE.md` passes every check: engine G-D3 reads only what `context.toml` `[guards] links` names
  (`CLAUDE.md` and `docs/runbooks/gate.md` go red), and `anchor_check.py` reads the correspondence map. Not lost
  here: `GONE_NAMES` never read living docs, it patched the pointers of the board frozen at `4826a01`. That
  board did go red by accident when a function named by a task still open was deleted; nothing does now.
- **F2.** Engine lint is also clean on a dangling `parent` and on an unknown label. None of these was checked on
  the live board before this change either.
- **F3.** Some open records still quote `python scripts/task.py show <id>`. Read it as `context-engine task show <id>`,
  which resolves the old ids.
