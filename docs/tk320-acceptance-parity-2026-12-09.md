# TK-320: backend acceptance parity (DEC-29), every census row resolved

FROZEN 2026-12-10 (session 2026-12-10a): TK-320 closed; below, the plan as it stood

**ACTIVE-PLAN 2026-12-09** (row `TK-320`; builds `DEC-29`, closes the census of
[`tk311-acceptance-census-2026-12-05.md`](tk311-acceptance-census-2026-12-05.md)). Body is provenance; corrections
are appended dated at the top, FROZEN when `TK-320` closes (`docs/README.md` §3).

Provenance labels: **READ** (first-hand, this agent, 2026-12-09), **RAN** (a command executed, output quoted),
**REASONED**, **UNVERIFIED**. No subagent was used. Line numbers are deliberately absent (they rot).

## Round 4 fixes (2026-12-10, session 2026-12-09b; answering `docs/tk-320-verify-2026-12-09.md` round 3)

- (a) RAN, RED -> green: `userdocs/_ext/refused_shapes.py::_OTHER_OVERRIDES` fingerprints for `setengine/engine.py` (`__init__`, 0) and `schema/compiler.py::_reject_object_wildcard_scope` re-pinned after re-reading each override text against the current comment. The `_reject_object_wildcard_scope` WHY and the `SetEngine.__init__` WHAT/WHY/INSTEAD were reworded to the current meaning (both backends now refuse alike). `tests/test_userdocs_refused_shapes.py`: 4 passed (a later TK-321 comment edit left it green, 224 passed in the combined TK-321 run, `.scratch/2026-12-09b/fr4_t321.log`).
- (b) RAN: the full grep-derived module set (121 modules, seed 0) and `formal/conformance/test_conformance_enum.py` alone (9 passed; the round-3 zcli rc=0xC0000142 failures were Windows process-init under load) are in `.scratch/2026-12-09b/v4/rc.txt` (exit 0 for every module except `tests/test_claim_rot_gate.py`, which is the integrator's owed claim_rot pins, and one batch-only flake of `tests/test_tk146_sabotage_profile.py::test_ci_profile_replays_stored_failure`, 8 passed alone).
- (c) `CLAUDE.md` § Gotchas, ASK-1 bullet: the sentence 'A test that needs "graph refuses, set engine accepts" uses a derived cycle through a TTU TARGET' was false after TK-312/TK-320 (the census table above: no graph-refuses/set-accepts text remains except the caller-chosen `enable_boolean=False`). It now says both backends accept and refuse the same texts and points at `tests/test_tk320_acceptance_parity.py` (file 33350 B, under `handoff_lint.py::MAX_BYTES`; `handoff_lint.py` shows only the two known TK-324 FAILs).

## 0. The call, in one paragraph

`DEC-29` (owner, 2026-12-05): both backends accept the same schemas; the graph catches up, or both refuse a shape with
no known use, saying so. The census rows D3-D8 have no known use (§2), D2 was `TK-312`, D10 only existed because the set
engine ran ruleset-less, and D1 is a caller-chosen flag. So: the set engine now re-raises every refusal the graph compile
raises, every such message ends with `NO_KNOWN_USE`, and the one acceptance difference left in the tree is
`enable_boolean=False`, which no other entry point has.

## 1. Census row by row

| row | shape | resolution | where (READ 2026-12-09) |
|---|---|---|---|
| D1 | `and` / `but not` under `enable_boolean=False` | **KEEP the flag, PROVISIONAL** (§3). Not a deviation between backends: `SetEngine` and `Store` have no such parameter. | `compiler.py::_emit_expr`, `compile_ruleset`; pin `tests/test_tk320_acceptance_parity.py::test_the_boolean_flag_is_a_caller_restriction_no_other_entry_point_reaches` |
| D2 | positive recursion through a derived relation | graph learned it, `TK-312` (SCC least fixpoint). Negative recursion: both refuse (parse, `TK114`; `boolean.py::_stratify` for a hand-built AST), now also on the standalone `SetEngine`. | control `positive-recursion-through-derived (D2, TK-312)` in `test_tk320_acceptance_parity.py::_CONTROLS` |
| D3 | OWC shape on a derived relation | BOTH REFUSE | `compiler.py::_reject_object_wildcard_scope`; witness `owc-on-derived` |
| D4 | OWC shape expanding onto a compiled leaf | BOTH REFUSE | same; witness `owc-expands-onto-leaf` |
| D5 | OWC shape on the TTU tupleset of a derived relation | BOTH REFUSE | same; witness `owc-on-derived-ttu-tupleset` |
| D6 | OWC shape on the TTU target of a derived relation | BOTH REFUSE | same; witness `owc-upstream-of-derived-ttu-target` |
| D7 | star tupleset `[T:*]` whose TTU target is derived | BOTH REFUSE | same; witness `star-tupleset-over-derived-target` |
| D8 | wildcard userset `[T:*#p]` over a derived relation | BOTH REFUSE | `boolean.py` (`build`, the `r.wildcard` branch); witness `wildcard-userset-over-derived` |
| D9a/b | tupleset with computed/userset arm; untainted TTU reaching a derived target | already both-refuse at parse (TK106/TK108); the compile-side branches are hand-built-AST second lines (`UNREACHABLE` in the TK116 module) | unchanged |
| D10 | `group#member` data cycle admitted by a ruleset-less `SetEngine` | gone: the schema that admitted it is refused at construction on every backend. `test_admission_asymmetry_is_deliberate` is now `test_data_cycle_admission_is_at_parity`. | `tests/test_tk116_oracle_only_setengine.py` |

Limits (`PathCountExceeded`, `ClosureFanoutExceeded`, `IndexStalled`) are graph-only by nature and unchanged (census §1.3).

## 2. Why D3-D8 are both-refuse (the use-case check)

* **READ** `docs/tk311-openfga-samples-survey-2026-12-05.md` verdict 3: the 50 OpenFGA sample stores add no new shape,
  "essentially none"; no store declares an object wildcard (the DSL has no syntax for one), none puts a wildcard userset
  over a derived relation. Its §2.2 lists every unsupported feature; D3-D8 are not among them because no store reaches them.
* **REASONED** the Atlassian fixtures (Confluence, Jira DC) carry subject wildcards (`[user:*]`) and `but not`, never
  `[group:*#p]` over a derived relation or an object wildcard (`OWC` shapes are a deliberate extension beyond OpenFGA,
  `CLAUDE.md` § Gotchas, and `ASK-2` already warns on them).
* **REASONED** engineering cost of learning them is real: each needs symbolic every-object (`w_all`) state or a wildcard
  userset composed through residues in the delta processor (`compiler.py::_reject_object_wildcard_scope` docstring).
  Against zero demand, `DEC-29` says to refuse. Each message now says "not supported because it has no known use yet (it
  is not impossible, so ask for it if you need it)".
* **UNVERIFIED** that no downstream user wants one; the only evidence is the absence above.

## 3. D1: does `enable_boolean=False` survive? KEEP (PROVISIONAL)

Options weighed (**REASONED**): (a) delete the parameter from `compile_ruleset` / `parse_openfga_schema`; (b) keep it.
(a) removes the only remaining graph-refuses/set-accepts text, but the flag is public API (`tests/test_tk179_public_arg_census.py`
pins its type), the `not enable_boolean` branch carries its own pinned fence
(`tests/test_tk113_remove_node_fence.py`, "returns from its own branch"), and ~10 test modules use it as the plain-union
control. Deleting those would delete probes to reach green. (b) costs nothing and is honest: the refusal happens only when
the CALLER asks for "plain unions only"; neither `SetEngine.__init__` nor `Store.__init__` can pass it, so there is no
served configuration in which the backends differ. The pin
`test_the_boolean_flag_is_a_caller_restriction_no_other_entry_point_reaches` asserts exactly that (it goes red if either
signature grows the parameter). If the owner wants the parameter deleted, that is one follow-up with its tests listed above.
Recorded PROVISIONAL on the task row.

## 4. What changed (READ, `git diff`)

* `src/zanzibar/schema/errors.py`: `NO_KNOWN_USE`; `UnsupportedByGraphIndex` / `DoublyBridgedShapeError` /
  `CyclicDerivedDependency` comment says both backends refuse.
* `src/zanzibar/schema/compiler.py`, `boolean.py`: the six scope messages (and the wildcard-userset one) end with
  `NO_KNOWN_USE`; the comment that said "GRAPH-only" says "both".
* `src/zanzibar/setengine/engine.py::SetEngine.__init__`: no swallow (a `REFUSED SHAPE` block above a bare `raise`, which
  also keeps `tests/test_refused_shape_comments.py`'s floor of two honest). `_ruleset is None` guards stay as belts.
* `tests/parity.py::ParityEngine`: no 3-way degrade (`graph` is always set, `graph_drop_reason` always `None`, kept for
  callers).
* New `tests/test_tk320_acceptance_parity.py`; rewritten `tests/test_tk116_oracle_only_setengine.py` (§5);
  adapted `tests/test_blind_audit_regressions.py`, `tests/test_parity_engine.py`, `tests/test_hypothesis.py` (§5).
* Docs: `docs/spec-deviations.md` (new 2026-12-09 entry; a dated blockquote under the 2026-07-07 P2 item 8),
  `docs/specs/graph-boolean-ivm-spec.md` (the "survives only for decision-15 rejections" line).

## 5. Claims made honest (nothing weakened silently)

Each of these pinned a claim that "the set engine serves a graph-refused schema". That claim is now false by decision, so
the pin was reclassified, not loosened:

* `test_tk116_oracle_only_setengine.py`: the set-vs-oracle walks with removes (`test_set_engine_matches_oracle_with_removes`),
  the set-only lookup battery, the planted-lie instrument control, the generated-refused lookup walk (`TK142` tripwire),
  `test_lookup_marker_carries_its_exclusions`, `test_set_forward_checker_sees_a_tampered_exclusion` and the `TK-148`
  forward-exclusion tripwire are RETIRED: their subject (a `SetEngine` on those schemas) cannot be constructed. They are not
  moved to another schema because the exclusion-carrying forward marker is an object-wildcard-on-derived phenomenon
  (**REASONED**); `_check_set_forward`'s S4 clause stays in `test_lookup_oracle.py` and is still exercised wherever a marker
  appears. The witnesses (with their scripts), the distinct-families test and the zero-headroom raise-site census stay.
  New: `test_every_backend_refuses_every_witness`, `test_data_cycle_admission_is_at_parity`.
* `test_blind_audit_regressions.py`: the memo-poisoning repro needed a data cycle the set engine only admitted
  ruleset-less. The repro is kept on the same tuples, now on the served schema (the same text without the `w` relation) with the
  rows written to `RelationTuple` and replayed by `SetEngine.rebuild()` (which applies rows without admission, as a restored
  log does). `test_parity_engine_constructible_on_cyclic_boolean_schema` became the refusal pin.
* `test_parity_engine.py`: the 3-way degrade half became `pytest.raises`.
* `test_hypothesis.py`: `test_bool_star_bridge_deterministic_pin` (a 3-way run of the boolean-on-target config) became the
  refusal pin on all three entry points; the state machines `ParityEngine(...)` setup skips a refused draw with `assume`
  after asserting a recorded scope family; `test_sabotage_readding_a_stratify_refusal_fails_the_scope_check` now sees
  `ParityEngine` raise `CyclicDerivedDependency` and still pins the `UNRECOGNISED` red.

## 6. Sabotage (observed 2026-12-09; the instrument is controlled)

* Mutant S1: the old swallow restored in process (`.scratch/2026-12-09b/swallow_plugin.py`, `compile_ruleset` wrapped to return
  `None` on `UnsupportedByGraphIndex` / `CyclicDerivedDependency`, loaded with `-p`). Run:
  `tests/test_tk320_acceptance_parity.py tests/test_tk116_oracle_only_setengine.py`. Observed: `11 failed, 28 passed`; red:
  the six `test_every_refusal_witness_is_refused_by_all[...]`, `test_seeded_sweep_agrees_and_is_not_vacuous`,
  `test_hypothesis_schema_asts_agree`, `test_hypothesis_swarm_configs_agree`, `test_swarm_draws_reach_a_refusal_family`,
  `test_every_backend_refuses_every_witness`. Control (no plugin, honest tree): the same two modules `39 passed` (35 + 4).
  Permanent form: `test_parity_comparator_sees_a_set_engine_that_swallows` (instrument control; asserts the comparator's
  `ACCEPTANCE DIVERGENCE` message).
* The control for the instrument itself (the comparator cannot be satisfied vacuously): `test_seeded_sweep_agrees_and_is_not_vacuous`
  asserts the sweep draws both accepted and refused schemas; `test_fixture_corpus_is_found` asserts the fixture glob is non-empty.

## 7. Open, for the integrator

* `docs/criteria.md` AC-3 row: the new module and the rewritten TK116 module claim it; the row's `planned` / evidence cell is the
  integrator's. (UNVERIFIED whether a lint reads the marker.)
* Floors, `FINAL_REVIEW.md` counts and `claim_rot` pins move with the retired walks (test counts down, new ones up): run
  `formal/verify.sh`, then the integrator edits `MIN_*` only if a phase is red on a floor. I did not touch them.
* `ParityEngine.graph_drop_reason` and the `if pe.graph is None` branches in several modules are dead after this change; they
  were left (callers assert them) and are a cleanup, not a gap.

## Fix round 1 (2026-12-09b; READ, first-hand)

Verifier report `docs/tk-320-verify-2026-12-09.md` (SOUND-WITH-FIXES). Applied: `userdocs/reference/exceptions.md`
(CyclicDerivedDependency row: the standalone set engine re-raises it); `errors.py::CyclicDerivedDependency` comment
(no in-tree consumer degrades; section 4 above now true); `tests/parity.py` module docstring (no 3-way degrade);
`formal/CORRESPONDENCE.md` enum_objstar row (`boolean_exclusion` refused by every backend, sizes not asserted);
`pytestmark = criterion("AC-3")` on `tests/test_tk320_acceptance_parity.py` and the marker on
`test_every_backend_refuses_every_witness`; `test_data_cycle_admission_is_at_parity` now writes `_CYCLE` to a standalone
`SetEngine` and asserts the second add raises `AdmissionRejected`; the sabotage-record docstring says in-process plugin.
Left to the integrator: CLAUDE.md ASK-1 gotcha wording, `docs/criteria.md` AC-3 cell, claim_rot pin regen, floors.
D1 (`enable_boolean=False` kept) stays a task comment (no decision record filed).
Run: tk116 + tk320 + test_parity_engine + enum_objstar: 62 passed, rc=0; `lint_gate.py` rc=0.
`handoff_lint.py` rc=1 on a file not mine: `docs/tk324-citation-lint-2026-12-08.md` needs `doc freeze`.
