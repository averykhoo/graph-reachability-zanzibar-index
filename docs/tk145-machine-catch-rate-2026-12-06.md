# TK-145: how often `TestLookupSurfaceMachine` catches a dropped `lookup_reverse` exclusion (2026-12-06)

FROZEN 2026-12-06 (session 2026-12-05c): below, the doc as it stood

**Status: ACTIVE-PLAN** (docs/README.md §3), opened 2026-12-06 (session 2026-12-05c) for `TK-145`; freeze when TK-145 closes. Corrections are appended dated at the top. Provenance labels: **READ** = first-hand, run or read this session in the named file or command; **REASONED** = inference; **UNVERIFIED** = not checked. Numbers are dated 2026-12-06, tree `64748a2` plus the uncommitted TK-145 edit to `tests/test_lookup_hypothesis.py`, conda env `graph-reachability-zanzibar-index`, hypothesis 6.160.0.

## 1. The question and the ruling

`TK-145`: `tests/test_lookup_hypothesis.py::TestLookupSurfaceMachine` caught the graph-side mutant G1 only some of the time (`docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md` C2 said 4/8). Done when the catch rate under G1 and M1 is measured over at least 8 runs with `database=None`, then made deterministic or recorded with number and date. Ruling (arbiter `claude-fable-5`, PROVISIONAL, 2026-12-06): option (a) record the rate plus a scripted replay; biasing `_CORPORA` (b) rejected; `@example` (c) is not available for `RuleBasedStateMachine` in hypothesis 6.160 (READ by the planner, no explicit-example handling in `hypothesis/stateful.py`).

## 2. Mutants (READ, in-process pytest plugins, `git diff src/` empty throughout)

| id | site | mutant |
|---|---|---|
| G1 | `src/zanzibar/graphindex/wildcard.py::WildcardIndex.lookup_reverse` | call the real method, then `res.excluded_node_ids.clear()` |
| M1 | `src/zanzibar/setengine/engine.py::SetEngine.lookup_reverse` | same wrapper |

Plugins lived in `.scratch/2026-12-05c/b145/plugins/` (gitignored; the two bodies are the whole recipe above, patching inside `pytest_configure`, loaded with `-p mut_g1` / `-p mut_m1` and that directory on `PYTHONPATH`). Instrument control: the same two plugins turn the replay test RED (section 5), so the patches are live.

## 3. Measurement (READ, 2026-12-06)

Command shape, one fresh log per run, rc captured without a pipe:
`HYPOTHESIS_PROFILE=sabotage python -m pytest tests/test_lookup_hypothesis.py::TestLookupSurfaceMachine [-p mut_g1|-p mut_m1] --hypothesis-seed=N -q`, N = 0..15. The sabotage profile is the ci budget (`max_examples=12`, `stateful_step_count=8`) with `database=None`. Five corpora (`_CORPORA`).

| config | caught / 16 | red seeds | green seeds |
|---|---|---|---|
| unmutated | 0 red (16/16 green) | none | 0..15 |
| G1 | **7 / 16** | 3, 4, 5, 8, 10, 11, 12 | 0, 1, 2, 6, 7, 9, 13, 14, 15 |
| M1 | **7 / 16** | 3, 4, 5, 8, 10, 11, 12 | 0, 1, 2, 6, 7, 9, 13, 14, 15 |

First failure line of every red (the shrunk example, `history:` block of `_Gate.assert_surfaces`):
* G1, seeds 3, 4, 5, 8, 10, 11 (corpus `demorgans_reverse`): `Failed: lookup/oracle divergence (hypothesis walk): graph.lookup_reverse('does_not_label', 'attr', 'at1') vs oracle on subject (...,doc,dc1): graph=True oracle=False`, history `add ('...', 'doc', '*', '_all_docs', 'attr', 'at1')` then `add ('...', 'doc', 'dc1', 'labels', 'attr', 'at1')`.
* G1, seed 12 (corpus `boolean`): `graph.lookup_reverse('viewer', 'doc', 'd2') vs oracle on subject (...,user,u1): graph=True oracle=False`, six adds on `doc:d2` ending in `blocked`.
* M1, seeds 3, 4, 5, 8, 10, 11 (`demorgans_reverse`): `set.lookup_reverse('does_not_label', 'attr', 'at1') [py]: excluded_node_ids set() != expand.neg {3}`, same two-add history.
* M1, seed 12 (`boolean`): `set.lookup_reverse('viewer', 'doc', 'd2') [py]: excluded_node_ids set() != expand.neg {12}`, same six adds.

Reading (REASONED): both mutants are caught on exactly the same seeds, because the same example draw reaches an exclusion state for both; 7/16 = 44% with a wide interval (about 23% to 67%, Wilson 95%), so "roughly 4 in 10" is the honest summary, not a decimal. The old 4/8 (2026-10-14) was four corpora; the 2026-12-05 `atlassian_confluence` corpus (graph-absent) made it five, and the new rate is statistically indistinguishable from the old one at this sample size (REASONED: not a regression claim). Wall time of one run: about 2 minutes alone on the machine, up to 10 minutes under contention from other sessions (READ, logs' elapsed lines). Default hypothesis state is irrelevant: `database=None`, so no run replayed a stored failure.

## 4. Decision

(a) recorded: the rate, date and seeds are in the `LookupSurfaceMachine` docstring. Plus the scripted replay, so the catch does not depend on luck: `tests/test_lookup_hypothesis.py::test_lookup_surface_machine_reaches_the_exclusion_shape` instantiates `LookupSurfaceMachine`, calls its own `setup(corpus='demorgans_reverse')`, `add(data=_Fixed(raw))` for the two raws of `_EXCLUSION_SHAPE` (read off the shrunk G1 and M1 failures above) and `surfaces_match_oracle()` after each step, then asserts `gate.set_reverse_neg_graph_joined > 0 and gate.graph_reverse_excl > 0` (tripwire against pool/corpus drift). +1 collected test.

## 5. Sabotage of the replay test (READ, 2026-12-06)

| run | rc | literal output |
|---|---|---|
| unmutated | 0 | `1 passed in 4.67s` |
| G1 | 1 | `Failed: lookup/oracle divergence (hypothesis walk): graph.lookup_reverse('does_not_label', 'attr', 'at1') vs oracle on subject (...,doc,dc1): graph=True oracle=False` |
| M1 | 1 | `Failed: lookup/oracle divergence (hypothesis walk): set.lookup_reverse('does_not_label', 'attr', 'at1') [py]: excluded_node_ids set() != expand.neg {3}` |
| second raw dropped from `_EXCLUSION_SHAPE` (tripwire) | 1 | `AssertionError: the replayed walk no longer reaches an exclusion state (set_reverse_neg_graph_joined=0, graph_reverse_excl=0); a dropped lookup_reverse exclusion would pass this test silently` |

The tripwire edit was reverted and the file compared byte for byte with a pre-edit copy (`cmp` clean).

## 6. Not done / UNVERIFIED

* The optional per-example reach census (how many of the 12 examples reach an exclusion state) was not run; the 7/16 rate is the evidence, the cause (draw probability of `demorgans_reverse` times the walk reaching both adds) is REASONED.
* F1 (forward `SetEngine.lookup` exclusion drop) is TK-148's, not measured here.
