# TK-321: OpenFGA sample-store assertions as a permanent conformance test

FROZEN 2026-12-10 (session 2026-12-10a): TK-321 closed; below, the plan as it stood

**ACTIVE-PLAN 2026-12-09** (row `TK-321`; session 2026-12-09b). Corrections are appended dated at the
top; FROZEN when `TK-321` closes (`docs/README.md` §3). Labels: **READ** (first-hand, this agent),
**RAN** (executed, output quoted), **REASONED**, **UNVERIFIED**.

**Correction 2026-12-10 (fix round 4, answering `docs/tk-321-verify-2026-12-09.md` round 3)**:
- (d) The other two condition refusals now carry the WHY and INSTEAD of the `with` refusal (DEC-30): the `condition` block head in `src/zanzibar/schema/parser.py::_reject_unsupported_openfga_line` and its twin in `tests/oracle.py::_reject_unsupported_openfga_line`, and `src/zanzibar/schema/json_frontend.py::parse_openfga_json` (model-level `conditions`), which shares `parser.CONDITION_WHY_INSTEAD`. Both parsers still accept identical texts. Pinned by `tests/test_tk321_openfga_sample_stores.py::test_condition_block_refusal_says_why_and_what_instead` (product and oracle) and `::test_json_conditions_refusal_says_why_and_what_instead`.
- (e) The `with` message (product and oracle) was reordered so the stored-fact example `define viewer: [user] but not suspended` follows the stored-fact clause, not the ip-range / time-window case.
- RAN, sabotage (`.scratch/2026-12-09b/fr4_sab_cond.py`, in process, no file edited): `CONDITION_WHY_INSTEAD` replaced by `'sabotaged'` in both modules: exit 1, `2 failed, 1 passed` (`test_condition_block_refusal_says_why_and_what_instead[product]` and `test_json_conditions_refusal_says_why_and_what_instead` red; the oracle leg is independent text and stays green). Clean: `tests/test_tk321_openfga_sample_stores.py`, `tests/test_userdocs_refused_shapes.py`, `tests/test_p23_parser_refusal_parity.py`, `tests/test_refused_shape_comments.py`: 224 passed, exit 0.

**Correction 2026-12-09 (fix round 2, verifier SOUND-WITH-FIXES)**:
- RAN, comparator gap CLOSED: `tests/test_tk321_openfga_sample_stores.py::run_case` now takes
  `invert="drop"` (list expectations lose a member: want < got) or `invert="add"` (gain an impossible
  one: want > got); `test_sabotage_inverted_expectations_make_every_assertion_red` runs both modes
  (corpus-wide on the oracle leg, and gdrive on all three legs). REASONED: no single corruption catches
  both loosenings (add-only is blind to `want <= got`, drop-only to `got <= want`), hence two modes.
  Sabotage, log `.scratch/2026-12-09b/tk321-r2-sab.log` (script `tk321_r2_sab.py`): the comparator
  loosened four ways (`list_objects` `want <= got` and `got <= want`, `list_users` the same two) each
  turned `test_sabotage_inverted_expectations_make_every_assertion_red` RED (`1 failed`, rc=1); with
  drop-only the `got <= want` loosening stayed green (rc=0) and with drop+add in one mode every one
  stayed green, which is why there are two modes. File restored after each run. The always-true-leg
  test is left as is: with the two-mode inversion the comparator is covered, and that test guards the
  `check` instrument.
- DONE, message wording (`parser.py::_reject_conditional_restriction`, `tests/oracle.py::_reject_conditional_restriction`):
  WHY now says request-time context cannot be precomputed into the closure; INSTEAD says evaluate the
  condition in the app around `check`, or model the attribute as an app-maintained relation (ip-range or
  time-window group). Edited while TK-320 was still NOW, touching only those two blocks (small
  localized edits; REASONED collision risk accepted, edits re-read the file at call time).
  Pinned by `test_condition_refusal_says_why_and_what_instead` (both parsers). Sabotage, log
  `tk321-r2-sab2.log`: the product WHY phrase altered -> that test RED for the product param; the oracle
  INSTEAD phrase altered -> RED for the oracle param (each `1 failed, 1 passed`).
- DONE, cosmetic: `want_legs` expression line break restored and parenthesised.
- Unchanged, the integrator's: `MIN_TESTS_ALL`, FINAL_REVIEW counts, TK-324 freezes.

**Correction 2026-12-09 (fix round 1, verifier SOUND-WITH-FIXES, `docs/tk-321-verify-2026-12-09.md`)**:
- RAN (find): the vendored tree holds 30 `.fga` files, not 31; the line below is fixed.
- DONE: the condition refusal now says WHY and INSTEAD, in both twins
  (`src/zanzibar/schema/parser.py::_reject_conditional_restriction`, `tests/oracle.py::_reject_conditional_restriction`):
  "...not supported; dropping the condition would make the grant unconditional. Instead, model the
  condition as a stored fact, e.g. 'define viewer: [user] but not suspended'". The old prefix is kept,
  so `tests/test_tk137_openfga_dsl_refusals.py` still matches; neither file had other pending changes.
- DONE: `test_sabotage_inverted_expectations_make_every_assertion_red` now inverts every
  oracle-admitted store (oracle leg) and requires mismatches == assertions run, total == the
  `PINNED_RUN["oracle"]` sum; gdrive still runs on all three legs. The docstring no longer points at a
  commit-message SABOTAGE_NOTE.
- DONE: `test_sample_store_assertions` pins that the legs that ran equal the legs
  `ORACLE_SETENGINE_ADMITS` / `GRAPH_ADMITS` name. RAN sabotage (LEGS without "store"):
  `1 failed` with "gdrive/store: legs that ran ['oracle', 'setengine'] != legs pinned
  ['oracle', 'setengine', 'store']"; restored.
- RAN: module 61 passed; tk137 + p23 parity + refused-shape comments + tk320 parity 233 passed;
  `lint_gate.py` red only on `tests/test_tk116_oracle_only_setengine.py` (not mine, TK-228 area);
  `handoff_lint.py` red only on TK-324 ACTIVE-PLAN docs needing a freeze (not mine).

## What landed (BUILDS, not committed by this agent)

- `tests/test_tk321_openfga_sample_stores.py` (module docstring is the method), vendored data under
  `tests/openfga_sample_stores/` (LICENSE, NOTICE.txt, 55 yaml files incl. one bare tuple file, 30 `.fga`,
  `fga.mod`; LF-normalised; `.md` files deliberately NOT vendored).
- RAN 2026-12-09: `pytest tests/test_tk321_openfga_sample_stores.py -q -s` -> all green; log
  `.scratch/2026-12-09b/t321.log` (about 2 minutes: every Store write runs paranoia mode, so a store leg
  is shared across the yaml tests of one store that add no tuples of their own; a test that adds
  tuples gets a fresh leg).

## Licence (READ)

`openfga/sample-stores` at **6802b4d859d2773eea72c2315b3a9f027a2893a0**: `LICENSE` is Apache License 2.0;
`NOTICE.txt`: "Copyright 2022 Okta, Inc." Redistribution with the licence and notice is allowed, so the
files are vendored verbatim (only CRLF -> LF) with both kept beside them. No fetch at test time. Drift
guard: `VENDORED_SHA256` over (path, LF-normalised bytes).

## Survey figures reproduced (RAN) and the pins

| pin | value | where |
|---|---|---|
| store yaml files | 54 (50 single models + 4 `modular/`; `core-tuples.yaml` is a tuple file, not a store) | `load_cases` |
| skipped `conditions` | 14 files; 175 check, 9 list_objects, 4 list_users assertions | `PINNED_SKIPS` |
| skipped `modules` | 4 files; 11 check, 0, 0 | `PINNED_SKIPS` |
| skipped `other` | 0 (a new refusal reason is red) | `test_every_refusal_reason_is_a_known_one` |
| run per leg (oracle, SetEngine, Store) | 1417 check, 220 list_objects, 108 list_users, each on all three legs | `PINNED_RUN` |
| mismatches | 0 on every leg | `test_sample_store_assertions[<store>]` |

175 + 11 = 186 unrun check assertions, matching the survey's 1603 - 1417. Admitted set: the same 36
stores on the oracle, SetEngine and Store (`ORACLE_SETENGINE_ADMITS`, `GRAPH_ADMITS`).

## Decisions (REASONED)

- **Graph expectations key off live admission.** `admission()` builds each leg and records the live
  refusal; a store runs on exactly the legs that accept it. `GRAPH_ADMITS` is pinned separately from
  the oracle/SetEngine set, so when `TK-320` changes what the graph accepts, the test names the stores
  that moved and ONE constant (plus the `PINNED_*` counts) is edited, deliberately. If `TK-320` lands
  first, re-run and re-pin; do not widen a pin to pass.
- **Skip reasons are classified from the live refusal plus the model text** (`reason()`): `modules`
  for `fga.mod`, `conditions` when a leg refuses and the text has `with <cond>` / `condition`, else
  `other` (pinned zero). Not a pytest skip: the counts are printed (`-s`) and asserted.
- **list_users in OpenFGA form**: a leg answers `{type:*}` ALONE when the `type:*` subject passes
  `check`, else the concrete subjects that do (`user_filter.relation` becomes a `#pred` suffix).
  Pins gdrive `doc:public-roadmap#viewer` (the survey's one "mismatch", a converter artefact).
- **list_objects / list_users are brute force over `check`**, as `tests/test_lookup_oracle.py` does;
  the real `lookup` / `lookup_reverse` surfaces are NOT driven here (UNVERIFIED value of adding them;
  `TK-228` is changing lookup concurrently).
- PyYAML is a hard import: it is a dependency of `myst-parser`, a declared test dependency
  (`requirements.txt`), so no `importorskip` (a tolerated skip would leak coverage).

## Sabotage (RAN 2026-12-09)

- Permanent: `test_sabotage_inverted_expectations_make_every_assertion_red` (mismatches == assertions
  run, per leg, on gdrive); `test_sabotage_a_leg_that_says_yes_to_everything_is_red` (an always-True
  leg is red on every expected-false check of accounting).
- One-off on the guards: flipping one `true` to `false` in the vendored gdrive yaml ->
  `test_vendored_tree_is_the_pinned_copy` FAILED and `test_sample_store_assertions[gdrive/store]` FAILED;
  restored (byte-compared). Changing `PINNED_SKIPS["conditions"]` and dropping `slack/store` from the
  admitted set -> `test_skip_and_run_counts_are_pinned` and `test_admission_is_pinned` FAILED
  (`test_every_refusal_reason...` passed); restored.

## Not done / next

- **DEC-30 follow-up, not done here**: the refusal message for conditions should say why (request-time
  context cannot be precomputed into the closure) and what to do instead; that is in
  `src/zanzibar/schema/parser.py` (and the oracle twin), `TK-320`'s files, so left to that agent.
- `formal/verify.sh` floors (`MIN_TESTS_ALL`), `formal/FINAL_REVIEW.md` counts and the claim-rot pins are
  the integrator's (new test count: collect `tests/test_tk321_openfga_sample_stores.py`).
- Not run: any `modular` store assertion (11 check assertions skipped by reason `modules`).

## Verify round 3 fixes (2026-12-09b, claude-code/claude-sonnet-5-5)

- READ: the `condition` block-head refusal (`parser.py::_reject_unsupported_openfga_line`,
  twin `tests/oracle.py::_reject_unsupported_openfga_line`) and the JSON front end's model-level
  `conditions` refusal (`json_frontend.py::parse_openfga_json`) now carry the WHY and INSTEAD
  (`parser.py::CONDITION_WHY_INSTEAD`). Pins: `test_condition_block_refusal_says_why_and_what_instead`,
  `test_json_conditions_refusal_says_why_and_what_instead`. Sabotage: blanking the product and
  JSON suffixes turned 2 of them red (`[product]` and the JSON one), restored.
- READ: the `with` message no longer pairs the stored-fact example with the ip-range group.
