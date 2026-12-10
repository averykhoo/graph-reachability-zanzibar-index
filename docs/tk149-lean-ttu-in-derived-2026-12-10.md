# `TK-149`: why the Lean graph model under-reports a `.ttu` arm inside a derived def, and what fixing it costs

FROZEN 2026-12-11 (session 2026-12-10a): TK-149 closed; below, the plan as it stood

**ACTIVE-PLAN, 2026-12-10.** Investigation only (agent, session 2026-12-10a); no file under `src/`, `tests/`, `formal/` was edited.
Corrections are appended dated at the top, never edited into the body. FROZEN when `TK-149` closes.
**2026-12-11, correction (claude-code/claude-opus-5-5, implementer; spike by claude-code/claude-fable-5-2): IMPLEMENTED as Plan A', which supersedes §3, §7 and §9.3 where they differ. Read §0 below first; §1-§9 are the 2026-12-10 investigation, kept as written.**

## 0. What landed, and the spike evidence it rests on (2026-12-11)

Labels as in the body: **READ** (`file::symbol` read first-hand), **PROBE** (compiled or run first-hand, by
the agent named), **REASONED**, **UNVERIFIED**. The spike's scratch files were under
`.scratch/2026-12-10a/tk149-spike/` (gitignored); everything that matters from them is copied here.

### 0.1 Verdict and design (spike PROBE 2026-12-10 23:02-23:40; implementer READ)

- **Plan A', not Plan A.** A parallel "T" driver, `formal/lean/ZanzibarProofs/GraphIndex/TtuDriver.lean`
  (21 defs, 20 theorems, no `sorry`), proved EQUAL to the existing driver on every schema whose derived
  defs are `ComputedOrDirect` (`GraphIndex/TtuDriver.lean::graphRunAuxT_eq`, `::graphRunOpsAuxT_eq`,
  `::drainedBT_eq`; the only premise is the schema-level `W4Fragment.computedOrDirect`, no induction over
  reached states). `Cli.lean`'s `graph` and `graph-state` modes call `graphRunT` / `graphRunOpsT` /
  `drainedBT` (6 sites). NO existing Lean definition, statement or proof changed: `Cascade.lean`,
  `CascadeStrataEnum.lean`, `Exec.lean` are untouched. Plan A (edit `enumJob2D` in place) is rejected
  because `CascadeStrataAssemble.lean::enumJobs2At` is hard-wired into `Exec.lean::cascadeLeg`, and the
  fix also needs `Cascade.lean::affectedKeys` (pinned in `headline_definitions.txt`, `mem_affectedKeys`
  in `audited_closure.txt`), whose own docstring warns a third append component would perturb every
  `List.mem_append_left/right` shape in the tree (spike READ).
- **§1's root cause is HALF the defect (spike PROBE).** Besides the missing candidate source there is a
  missing SCHEDULING channel. §1's sentence "`Cascade.lean::affectedKeys` already schedules the key from
  the LEAF delta" holds only when the tuple that lands last is the parent (tupleset) tuple. When the
  GRANT lands after the parent, the delta's node is the target node (`folder:f1#viewer`), the leaf node
  is only in its reach cone, and `affectedKeys`' own-key branch reads `d.node` alone (READ). A
  candidates-only fix (spike v1) left `SlXt`, `SlXtR`, `probe1_order2`, `two_stratum` wrong and, worse,
  left a STALE public edge after a grant was removed (`remove_grant`): fail-open on remove streams.
  The two halves land together or not at all.
- **§3's candidate source (a) is not the twin (spike PROBE + READ).** Two leaf kinds, as Python has them:
  * pure TTU member (Python plan kind `closure`): `GraphIndex/TtuDriver.lean::ttuLeafConcretes`, the
    plain star-free nodes reaching the def's TTU-bearing closure leaf node, decoded with `nodeSubj`; twin of
    `src/zanzibar/graphindex/processor.py::DeltaProcessor._leaf_concretes` kind `closure`. It yields the
    grantee AND the from-chain userset node `folder:f1#viewer`, hence the public edge and both `upos` rows.
  * TTU target derived on the parent type (Python kind `derived-ttu`, no leaf index; two of the five
    TK132 fixtures, `StD` among them): `GraphIndex/TtuDriver.lean::derivedTtuCands`, for every stored
    concrete parent: the nodes reaching the parent's target node, the parent's residue row
    (`_derived_leaf_neg_ids` / `_ttu_target_upos_nodes`) and the from-chain subject `(pt, pn, tr)`
    (`_from_chain_keys`). Star-filtered at the end, so star-freeness is unconditional
    (`::ttuCands_name_ne_star`).
  * Scheduling, `GraphIndex/TtuDriver.lean::ttuKeysOf` appended by `::affectedKeysT`: (a) a TTU-bearing
    closure leaf node in the delta's cone -> its key (Python: the `LeafFamily` own-key arm of
    `::DeltaProcessor._map_deltas_to_keys` on per-closure-pair outbox rows); (b) the tupleset node of a
    non-pure member (`tupleset_feeders`); (c) the target node of a non-pure member -> every object whose
    tupleset node is reached from it (`target_feeders`, `::DeltaProcessor._fan_out` via `'ttu'`).
- **No audited or headline statement moved (implementer PROBE 2026-12-11, `git diff --numstat` after
  `bash formal/regen_audit_pin.sh` and `statement_pin.py --generate`):** `audited_theorems.txt` 20 added,
  0 removed; `headline_statements.txt` 3 added (the three T capstones, appended to
  `formal/conformance/statement_pin.py::HEADLINE`), 0 removed; `headline_definitions.txt` 23 added (the 21
  T defs, the `TtuDriver.lean` ambient context, and the existing `Leaf.lean` def `leafNode`, newly
  reached), 0 removed; `audited_closure.txt` unchanged. `verify.sh::HEADLINE_AUDITS` is untouched: the
  capstones are statement-pinned but kept out of the TK-103 closure roots (PROVISIONAL, spike actor
  claude-code/claude-fable-5-2, carried by the implementer).

### 0.2 State probe: Python vs zcli before the fix vs the T-driver (spike PROBE 2026-12-10)

Edge SET and residue rows (P4 empty rows dropped), `extractor.lean_graph_state`'s projection. "v1" =
candidates only, "v2" = the landed design.

| fixture | shape | zcli before | v1 | v2 (landed) |
|---|---|---|---|---|
| `SlXt`, `SlXtR` (TK132) | pure TTU arm, parent tuples before the grant | DIFF (edge + 2 upos rows) | DIFF (edge missing) | EQUAL |
| `StD` (TK132) | TTU target DERIVED on the parent type | DIFF | DIFF | EQUAL |
| `D`, `D_nested` (TK132) | pure TTU arm, grant first | DIFF | EQUAL | EQUAL |
| `probe1_full` (§1 probe 1) | `viewer from parent but not banned` | DIFF | EQUAL | EQUAL |
| `probe1_order2` | same, parent tuple first | DIFF | DIFF | EQUAL |
| `attribution` (§1 probe 2) | `(viewer from parent or member) but not banned` | DIFF | EQUAL | EQUAL |
| `multi_parent` | two parents, one banned grantee | DIFF | EQUAL | EQUAL |
| `userset_member` | target `[user, group#member]` | DIFF | EQUAL | EQUAL |
| `star_viewer` | target `[user, user:*]`, star grant | DIFF | EQUAL | EQUAL |
| `inter_ttu` | `viewer from parent and member` | EQUAL | EQUAL | EQUAL |
| `neg_ttu` | `member but not viewer from parent` | EQUAL | EQUAL | EQUAL |
| `tainted_target`, `tainted_order2` | target `e but not b` | DIFF | DIFF | EQUAL |
| `two_stratum` | `open: access but not locked` over the TTU def | DIFF | DIFF | EQUAL |
| `remove_grant` (op stream) | add, add, add, remove a grant | not run | STALE edge kept | EQUAL |
| `remove_parent`, `remove_ban`, `tainted_remove` (op streams) | removes | not run | not compared | EQUAL |
| `parent_upos`, `parent_upos_order2` | derived target with a stored `group#member` grant | DIFF | n/a | EQUAL |
| `parent_neg`, `parent_neg_order2` | derived target, `user:*` grant, `bob` in `b` | DIFF (`bob` missing from `neg`) | n/a | EQUAL |
| `two_ttu_same_tupleset` | `(viewer from parent or viewer from parent) but not banned` | DIFF | n/a | EQUAL |
| `mixed_inter_direct` | `[user] and viewer from parent` | EQUAL | n/a | EQUAL |
| `three_strata` | target `e but not b`, `e: e0 but not b0` | DIFF | n/a | EQUAL (rc 0, drained) |
| `parent_upos_remove`, `parent_neg_remove` (op streams) | remove the member / the `b` tuple | not run | n/a | EQUAL |
| `star_parent` | `parent: [folder, folder:*]`, star parent tuple | DIFF | DIFF | DIFF: public edge right; one only-Lean bridge edge `folder:f1#viewer -> folder:*#viewer(any)`, the same row zcli showed before (outside `TtuStarFree`, not this row's defect) |
| `tainted_userset` | bad fixture: recursion through a stored userset (SCC class) | DIFF | DIFF | DIFF; a different class, not counted, not tracked |

Edge MULTIPLICITY still differs on most of these (Lean 2-4, Python 1): the recorded stacking of
`reconcileKeyDR` (`formal/CORRESPONDENCE.md` §7.2 item 6), inherited by the T candidates, not new.

### 0.3 Mutation sweep over the spike driver (spike PROBE 2026-12-10 23:20-23:32)

One sub-source disabled per mutant, probe re-run; the two baseline-red fixtures left out.

| mutant | disables | turns red |
|---|---|---|
| M1 | from-chain subject in `derivedTtuCands` | `StD`, `tainted_target`, `tainted_order2`, `tainted_remove` |
| M2 | parent `residueNamed` in `derivedTtuCands` | first fixture set: nothing (SURVIVED); extras: `parent_upos`, `parent_upos_order2`, `parent_neg`, `parent_neg_order2`, `parent_upos_remove`. On `parent_neg` the mutant drops `bob` from `neg`: a star-covered ALLOW for an excluded user. This source is the fail-open guard. |
| M3 | target feeder, `ttuKeysOf` (c) | `StD`, `tainted_remove` |
| M4 | tupleset feeder, `ttuKeysOf` (b) | first set: nothing (SURVIVED); extras: `parent_upos`, `three_strata` |
| M5 | leaf-cone own key, `ttuKeysOf` (a) | `SlXt`, `SlXtR`, `probe1_order2`, `two_stratum`, `remove_grant` |
| M6 | nodes reaching the parent's target node | `StD`, `tainted_target` |
| M7 | the `wAllNode` disjunct of `hitsTtuLeaf` | nothing; the disjunct was DROPPED from the landed def (Python's `_incoming_concretes` reads the leaf node alone and a derived key has no object wildcard; REASONED) |

Lesson kept in the tracked module: the first fixture set missed two of the six sources; `parent_upos`,
`parent_neg` and `three_strata` are what kill M2 and M4.

### 0.4 What the implementer ran (PROBE 2026-12-11, claude-code/claude-opus-5-5)

- Build: `lake build ZanzibarProofs.GraphIndex.TtuDriver` rc 0 (`Built ZanzibarProofs.GraphIndex.TtuDriver
  (41s)`; every upstream module Replayed), `lake build zcli` rc 0 (`Build completed successfully (2166 jobs)`).
- The old pin went red as built to, before any test was touched:
  `pytest formal/conformance/test_conformance_tk132_leaf_rows.py -q` -> `5 failed, 6 passed`; each
  `test_residual_public_diff_is_exactly_the_c4_rows[D|D_nested|SlXt|SlXtR|StD]` failed with
  `AssertionError: assert [] == [(('user', 'a...<rel>', ''))]` / `Right contains one more item:
  (('user', 'alice', '...', ''), ('doc', 'd1', '<rel>', ''))`; `test_leaf_rows_equal` x5 and the S4
  sabotage stayed green.
- Pin swapped to `formal/conformance/test_conformance_tk132_leaf_rows.py::test_public_rows_and_residues_equal`
  (spike §10.4 text); new module `formal/conformance/test_conformance_tk149_ttu_derived.py` (24 cases + a
  `star_parent` positive pin + a Python-side `_from_chain_keys` sabotage), unchanged from the spike draft.
  Both modules: `38 passed`, first run.
- Results of the other zcli-driving conformance modules, the gate phases and the Lean mutants against the
  real zcli: §0.5.

### 0.5 Gate, fallout and Lean mutants (2026-12-11)

- **Fallout (trap T6), PROBE:** the nine other zcli-driving conformance modules (`test_cli_mode`,
  `test_conformance_bulk_state`, `_enum`, `_enum_state`, `_fragment`, `_graph`, `_nary_strata`,
  `_remove_graph`, `_state`) on the rebuilt zcli: `670 passed in 487.44s`. NOTHING else moved, as
  expected: every graph-mode corpus there is in `GRAPH_FRAGMENT`, where the driver equality is a theorem.
- **Counts:** `doc_counts --generate` ratcheted `MIN_CONF_REST` 1114 -> 1141 and `MIN_CONF_ALL` 1264 -> 1291
  (+27 = the new module); `tests/` untouched.
- **Lean mutants against the REAL zcli, PROBE** (`TtuDriver.lean` edited, zcli rebuilt rc 0, the tk149 +
  tk132 modules run, file restored byte-identical and rebuilt; restored run `38 passed` each time).
  Literal results:

  | mutant | what it removes | result |
  |---|---|---|
  | M2 | parent `residueNamed` in `derivedTtuCands` | `6 failed, 32 passed` (`parent_neg`, `parent_neg_order2`, `parent_upos`, `parent_upos_order2`, `parent_upos_remove`, + the sabotage test's baseline) |
  | M1 | from-chain subject in `derivedTtuCands` | `12 failed, 26 passed` (all ten derived-target cases, + sabotage test, + TK132 `StD`) |
  | M5 | leaf-cone own key, `ttuKeysOf` (a) | `9 failed, 29 passed` (`parent_upos`, `probe1_order2`, `three_strata`, `two_stratum`, `two_ttu_same_tupleset`, `remove_grant`, + sabotage test, + TK132 `SlXt`, `SlXtR`) |
  | MS | the whole scheduling channel (compiled `affectedKeysT` = `affectedKeys`) | `16 failed, 22 passed` (12 `test_state_equal` cases, + sabotage test, + TK132 `SlXt`, `SlXtR`, `StD`) |
  | MC | candidates back to the computedRefs-only enumeration (compiled `enumJob2DT` = `enumJob2D`) | `28 failed, 10 passed` (21 of 24 cases, all but `inter_ttu`, `neg_ttu`, `mixed_inter_direct`; the `star_parent` pin; all five TK132 cases) |

  MS and MC as plain source edits do NOT build (the proofs restate the def bodies: `rewrite failed` at
  `affectedKeysT_eq_affectedKeys`, type mismatches in `enumJob2DT_negCands_subset` and `w3cJobValid_enumJob2DT`), so they were applied at
  runtime only with `@[implemented_by]`. M1's red set on the real zcli is wider than the spike's (the
  `parent_*` and `three_strata` cases also need the from-chain subject). The per-mutant red sets are
  also in the test module's docstring.
- **Gate:** run after this record was written (records first, then gate); results in the commit message.

### 0.6 Still open (UNVERIFIED unless said)

- Three or more cascade rounds (`runCascade2T` is two rounds, like `runCascade2`): `three_strata` is green
  at rc 0, deeper chains are not probed.
- Star tupleset parents (`ttuParents` skips them; `star_parent` positively pinned), object wildcards,
  wildcard usersets on a TTU target, mixed parent types with one derived and one underived target.
- Python's subject-GC residue rescan (`_map_deltas_to_keys` part (A)) has no twin; the six remove streams
  are green without it.
- REASONED: `negCands` takes positive-leaf concretes too (as `enum2BaseD` already does), while Python
  feeds `neg` from negative-polarity leaves only; a subject that is only a positive-leaf concrete cannot be
  star-covered-and-false without also being a negative-leaf concrete or a lower-stratum `neg` member.
- DW-1 (no rc for "outside the proved fragment") stays open: off the fragment the T-driver is tested on
  29 shapes, not proved.

**2026-12-10, correction (claude-code/claude-fable-5-2):** §3 steps 1 and 2 are wrong in two places (`cands` does not read `enum2BaseD`; four patch sites carry no `ComputedOrDirect` hypothesis). Read §9 (Decision: not now, and what it takes) before §3.

Provenance labels: **READ** = cited `file::symbol` read first-hand 2026-12-10; **PROBE** = run first-hand
2026-12-10 (scripts in gitignored `.scratch/2026-12-10a/tk149_probe.py`, `tk149_probe2.py`; output quoted);
**REASONED** = inferred, not executed; **UNVERIFIED** = not checked. Line numbers omitted on purpose; the `file::symbol` is the anchor.

## 1. Verdict

- **Root cause (READ + PROBE):** it is NOT the evaluator and NOT `isPure`. It is the **candidate enumeration of the
  derived reconcile**. `GraphIndex/CascadeStrataEnum.lean::enumJob2D` builds its candidate subjects from
  `enum2Base` = `CascadeEnum.lean::leafConcretes` (via `hitsLeaf`) + `residueNamed`, and **both are driven only by
  `ReconcileCorrect.lean::computedRefs e`**, which returns `[]` for `.ttu` (and for `.direct`). A subject that
  reaches a derived def only through a `.ttu` arm is therefore never a candidate, so the reconcile never evaluates
  it, so Python's public edge `alice -> doc:d1#access` is never written. The same hole drops the userset candidate
  `folder:f1#viewer`, hence the two missing `upos` residue rows.
- **What is NOT broken (READ):** `Spec/Semantics.lean::evalE`/`ttuLeaf` evaluate `.ttu` correctly, including the
  from-chain identity rule (`s.type == pt && s.name == pn && s.predicate == targetRel`) that yields the `upos` row;
  `GraphState.checkFnR` (`CascadeStrata.lean`) reads through `evalE`; `Leaf.lean::isPure` allocates the closure
  leaf `access.0` (leaf rows are EQUAL after `TK132`, `test_leaf_rows_equal`); `Cascade.lean::affectedKeys`
  already schedules the key `(doc, access, d1)` from the LEAF delta (its first clause, `publicOfLeaf`), so the job
  exists, it just has the wrong candidate list. For the Direct arm the gap is closed by
  `storedDirectSubjects` / `freshDirectCands` (read from the fixed store `T`), `.ttu` has no such source.
- **Reproduction (PROBE, 2026-12-10, `zcli graph-state` vs Python, helper `formal/conformance/extractor.py`):**
  1. `access: viewer from parent but not banned`, `viewer(alice, folder:f1)`, `parent(f1, doc:d1)`: only-Python edge
     `(user:alice,'...') -> (doc:d1,access)`; Python residues `doc:d1#access` and `doc:d2#access` both
     `(∅,∅,{folder:f1#viewer})`, Lean none. Same without the exclusion tuple and with the tuples in the other order.
  2. Attribution control: `access: (viewer from parent or member) but not banned` with `member(bob, doc:d1)`:
     Lean writes bob's edge (found via `computedRefs = [member, banned]`) and MISSES alice (reaches only via the
     ttu arm). So the cause is "no candidate source for a ttu arm", not the exclusion or the TTU alone.
  3. Control: `access: [user] but not banned` with a stored Direct grant: Lean and Python agree (via
     `storedDirectSubjects`).
- **Direction and blast radius (READ, unchanged):** fail-closed (a missed ALLOW); outside `W4Fragment`
  (`FullScope.lean::W4Fragment.computedOrDirect` / `ReconcileCorrect.lean::ComputedOrDirect` maps `.ttu` to `False`);
  `formal/conformance/test_conformance_tk132_leaf_rows.py::test_residual_public_diff_is_exactly_the_c4_rows` pins it
  positively on 5 fixtures (`SlXt`, `SlXtR`, `StD`, `D`, `D_nested`) and goes red the moment it is fixed.

## 2. What touches the defect (measured by grep, READ, 2026-12-10)

| symbol | lines / files | role |
|---|---|---|
| `enum2Base` | 36 / 4 | base candidate list (leaf concretes + residue-named) |
| `enum2BaseD` | 20 / 3 | Direct-widened base = `enum2Base ++ storedDirectSubjects` (the template for the fix) |
| `enumJob2D` | 33 / 6 | the job the zcli graph mode and the headline path actually run |
| `freshDirectCands` | 12 / 4 | presence-diff on the Direct contribution |
| `leafConcretes` / `hitsLeaf` | 30 / 4; 4 / 1 | `computedRefs`-only reach test |
| `ComputedOrDirect` | 156 uses / 19 files | the shape hypothesis threaded through the cascade proofs |
| `ComputedOnly` | 431 uses / 27 files | same, narrower |
| `computedRefs` | 435 uses / 25 files | do NOT change its meaning (would move everything) |

Headline statements that mention the fragment: `Zanzibar.graph_correct`, `graph_correct_public`, `graph_reached_inv`
(`formal/headline_statements.txt`), all taking `hF : W4Fragment S T`.

## 3. Plan A (RECOMMENDED if done): extend the enumeration, theorems and fragment untouched

Mirror exactly how the Direct arm was added (`CascadeStrataEnum.lean::storedDirectSubjects`, `enum2BaseD`,
`storedDirectSubjects_computedOnly`, `enumJob2D_eq_enumJob2`).

1. `CascadeStrataEnum.lean`: new `storedTtuCands (σ) (T) (dt on) (e)`: for every `.ttu tr ts` in `exprTtus e`
   (`GraphIndex/State.lean::exprTtus`, READ) and every stored parent tuple `(pt,pn)` of `(dt,on,ts)` (same read as
   `Spec/Semantics.lean::ttuLeaf`, star parents skipped: `TtuStarFree` stays a precondition of the operational claim):
   (a) the bare, star-free nodes that reach `objNode ⟨pt,pn⟩ tr` or `wAllNode pt tr` (the ttu twin of `hitsLeaf`),
   (b) the from-chain userset subject `⟨pt,pn,tr⟩` itself (Python `_from_chain_keys`, ttu identity rule),
   (c) residue-named subjects of `(pt,pn,tr)` (Python `_ttu_target_upos_nodes`, the X4b lift).
   Append it to `enum2BaseD` (cands / negCands / uposCands all derive from that, `enumJob2D`).
2. Lemma `storedTtuCands_nil_of_computedOrDirect : ComputedOrDirect e → storedTtuCands σ T dt on e = []`
   (`exprTtus` is `[]` on a `.ttu`-free tree; the `.ttu` case of `ComputedOrDirect` is `False`). Then repair
   `enumJob2D_eq_enumJob2` and every place that unfolds `enum2BaseD` (`enumJob2D_negCands_subset`,
   `mem_enumJob2D_cands`, `w3dJobCoverage_enumJob2D`, `enumJobs2At_*`; 20 lines in 3 files) with
   `simp [storedTtuCands_nil_of_computedOrDirect hcd]`. Each already takes `hCO`/`hcd`, REASONED.
3. No change to `W4Fragment`, `computedRefs`, `affectedKeys`, `evalE`, `ComputedOrDirect`, any headline statement.
   So `headline_statements.txt` and the two `theorem-statement` rows of `correspondence_anchor_pin.txt` do NOT move
   (REASONED; verify by running `statement_pin.py`). `headline_definitions.txt` rows for `enum2BaseD` /
   `enumJob2D` move (definition text pinned); `audited_theorems.txt` is a superset rule, so only additions
   (`storedTtuCands_nil_of_computedOrDirect`, plus the `#print axioms` row in `Audit.lean`). No audited theorem is
   re-proved in meaning; their proofs gain one rewrite (REASONED, UNVERIFIED until built).
4. Conformance: flip `test_residual_public_diff_is_exactly_the_c4_rows` to equality (the five fixtures then agree on
   edges and residues); add ttu-in-derived fixtures incl. probe 2 above (attribution control) and a
   multi-parent case; they are NOT theorem-backed, so label them in `corpus.py` as outside `GRAPH_FRAGMENT`
   (header there says mode=graph on such a schema "compares two models no theorem relates"). `CORRESPONDENCE.md`
   §0 note and §7 get a dated FIXED-in-model line; DW-1's pre-check (`admissionB` for mode=graph) is NOT closed
   (the answer is now equal on the probed shapes, but still unproven).
5. Sabotage (each must go red): (S1) drop the (b) from-chain candidate -> `upos` rows missing, residual test red;
   (S2) drop (a) -> alice's edge missing; (S3) make `storedTtuCands` nonempty on a `.ttu`-free def -> the nil
   lemma will not build; (S4) a conformance fixture with a star parent must still match Python or be excluded
   by name (`TtuStarFree`).

**Size (REASONED): M.** 2 Lean files edited (`CascadeStrataEnum.lean`, possibly `CascadeEnum.lean` for a shared
`hitsLeafTtu`), ~1 new def + 1-3 new lemmas, ~6-12 existing proof sites to patch by a one-line `simp`, 1 conformance
module + corpus entries, 1 pin regeneration (`headline_definitions.txt`), `CORRESPONDENCE.md` edits. Lean rebuild
of every `CascadeStrata*` module (long, background). **Risk:** medium-low. The danger is a proof that relied on
`enum2BaseD σ T dt on R e = enum2Base ++ storedDirectSubjects` by `rfl`/`show`: the break is loud (build red), not
silent. A second risk is the model gaining ttu candidates but still missing other Python behaviour on such shapes
(derived target, star parents): the plan states them out of scope and pins one fixture for each as a positive
divergence, never an xfail.

## 4. Plan B (not recommended now): bring `.ttu` INTO the proved fragment

Add `ttu` to `ComputedOrDirect` (new class), prove the star/concrete split for ttu
(`CascadeEnum.lean::checkFn_eq_coveredFn_of_no_extra_cd` and `CascadeStrataEnum.lean::evalE_star_of_noConc` have an
explicit `| ttu tr ts => ... hcd.elim` case), the four `W3dJobCoverage` clauses with ttu candidates, `NoTtuTarget` /
`term` interplay (a ttu arm whose target is derived is exactly the `derived-ttu` kind, which also needs a trigger
from the TARGET's deltas in `affectedKeys`), and re-thread through ~156 `ComputedOrDirect` and ~431 `ComputedOnly`
uses in 19-27 files. `W4Fragment.computedOrDirect` changes, so `graph_correct`, `graph_correct_public`,
`graph_reached_inv` statements change (statement pins + anchor pins), `FragmentDecide.lean::w4FragmentB_iff`,
`Python w4_fragment_report` (differential-pinned, `test_conformance_fragment.py`), `TK-103`'s
`audited_closure.txt` closure split and a lot of audited names would be re-proved. **Size (REASONED): XL**, many
sessions, high risk, and the user's stated goal ("assurance honest and legible, perf a bound") is already served by
Plan A plus the pinned boundary. Only worth it if the owner wants ttu-in-boolean (the OpenFGA `viewer from parent but
not banned` idiom, Jira/Confluence first) PROVED rather than conformance-tested.

## 5. Plan C (cheapest, honest): refuse instead of answer

Wire `FragmentDecide.lean::w4FragmentB` as a `mode=graph` pre-check in `Cli.lean` (that is the existing DW-1 criterion,
`CORRESPONDENCE.md` §0). S: ~1 Lean file + 1 conformance test; but it only makes the driver stop answering, it fixes
nothing, and the corpus would have to drop the five TK132 fixtures from graph-state mode. Not recommended as THE fix;
compatible with A as a later step.

## 6. Doable this session?

**NO for fixing it, in a session that shares the tree with 7 other rows; YES-able later as its own session.**
Reasons: (1) Plan A is M but its cost is dominated by Lean rebuilds of the whole `CascadeStrata*` chain and by
`formal/verify.sh lean` plus `statement_pin`/`audited` regeneration, which this session's rules forbid running
(verify.sh is owned by one integration agent) and which collide with TK-103/TK-54, rows that edit the same Lean
file set and the same pin files in this very session. (2) Plan A's key claim, that no audited proof breaks beyond a
`simp`, is REASONED, not built; I did not start the edit because a half-landed edit to `CascadeStrataEnum.lean`
would turn the tree red under other agents. (3) The row is fail-closed, Python is correct, and it is SOMEDAY.
Recommended action: keep it SOMEDAY, `context-engine task comment TK-149` with this doc (root cause + Plan A
size M), and when scheduled run it after TK-103/TK-54 land, as the sole `formal/` agent.

## 7. Next action (single)

Start Plan A step 1 on a clean `formal/` tree: add `storedTtuCands` + `storedTtuCands_nil_of_computedOrDirect`,
`lake build ZanzibarProofs.GraphIndex.CascadeStrataEnum` and fix the first red proof site; the probes
`.scratch/2026-12-10a/tk149_probe.py` / `tk149_probe2.py` (copy into a tracked `tests/` fixture) are the acceptance.

## 8. Not verified

- The exact set of proof sites patched in Plan A (counts above are grep counts of the symbol, not of
  sites that must change); `Cli.lean`'s graph mode was not read line by line.
- Why the Direct control (probe 3) finds the subject: attributed to `storedDirectSubjects`/`freshDirectCands`
  from the `enumJob2D` definition (READ), not confirmed by a Lean `#eval`.
- Behaviour with star parents, derived ttu targets, multi-stratum ttu: not probed.

## 9. Decision, 2026-12-10 (actor: claude-code/claude-fable-5-2, executive call under CLAUDE.md § Who decides; PROVISIONAL)

**Decision: (b) not now. `TK-149` is not blocked by anything, but it is not a fix to land inside this
session. It is schedulable as its own session with `formal/` to itself, after a one-hour spike that
settles two design points §3 gets wrong or leaves open.** It does NOT need a Lean model of the SCC
fixpoint, so the owner's RISK-19 deferral (`tasks/TK-258-*.md`, owner words 2026-12-09) does not apply.

### 9.1 What I checked first-hand (READ, 2026-12-10, no build run)

- Root cause CONFIRMED. `ReconcileCorrect.lean::computedRefs` is `[]` on `.ttu`; `CascadeEnum.lean::hitsLeaf`
  and `CascadeStrataEnum.lean::enum2Base` (`leafConcretes ++ (computedRefs e).flatMap residueNamed`) read
  only `computedRefs e`; `enum2BaseD = enum2Base ++ storedDirectSubjects`; `ComputedOrDirect (.ttu _ _) = False`;
  `Spec/Semantics.lean::ttuLeaf` has the identity rule. `CascadeStrataAssemble.lean::enumJobs2At` runs
  `enumJob2D`. The probes were not re-run by me (UNVERIFIED here, the investigator's PROBE).
- **CORRECTION to §3 step 1** ("cands / negCands / uposCands all derive from that"): FALSE for `cands`.
  `enumJob2D.cands` is `((enum2Base ..).filter bare ++ freshDirectCands .. ++ edgeHolders ..).eraseDups`; it
  does not read `enum2BaseD`. Appending to `enum2BaseD` alone widens `negCands`/`uposCands` only, alice's edge
  would still be missed, and `mem_enumJob2D_cands` (every bare member of `enum2BaseD` is in `cands`) would
  become false. So the `enumJob2D` definition itself changes, and the three proofs that open with a literal
  `show ... (enum2Base.filter ++ freshDirectCands) ++ edgeHolders ...` break (`mem_enumJob2D_cands`,
  `w3dJobCoverage_enumJob2D` clause 1, and the `rcases (hcl | hcm) | hcr` splits in `w3cJobValid_enumJob2D`).
- **CORRECTION to §3 step 2** ("each already takes `hCO`/`hcd`"): FALSE for four sites.
  `CascadeStrataAssemble.lean::w3cJobValid_enumJob2D`, `::enum2BaseD_name_ne_star`,
  `CascadeStrataEnum.lean::mem_enumJob2D_cands` and `CascadeStrataInv.lean::enumJob2D_negCands_subset` carry NO
  `ComputedOrDirect` hypothesis, so `simp [storedTtuCands_nil_of_computedOrDirect hcd]` cannot patch them. They
  need real, unconditional lemmas about the new list (every member star-free, the reach part bare), exactly as
  `storedDirectSubjects_name_ne_star` is unconditional. Only `checkFnR_eq_star_of_not_baseD` and
  `w3dJobCoverage_enumJob2D` do carry `hcd`. Four of these names are in `formal/audited_closure.txt`
  (load-bearing for the headline theorems per `TK-103`): `mem_enumJob2D_cands`, `enumJob2D_negCands_subset`,
  `w3cJobValid_enumJob2D`, `w3dJobCoverage_enumJob2D`.
- **Open design point §3 does not see.** In Python the pure ttu arm is a CLOSURE LEAF (`access.0`), and
  `processor.py::DeltaProcessor._reconcile` finds alice through the leaf's concretes, not by reaching the
  parent's target node; (b) is `_from_chain_keys`, (c) is `_ttu_target_upos_nodes`, which reads only TAINTED
  targets. §3's (a) (reach to `objNode ⟨pt,pn⟩ tr`) is a different enumeration that happens to coincide on the
  probes (REASONED). The twin of the shipped code is "nodes that reach `objNode ⟨dt,on⟩ <leaf name>`" over the
  def's leaf names. The implementing agent picks the twin of the Python, not the shorter Lean.
- Tree state: `.gate-runs/ledger.tsv` shows the `lean` phase FAILED twice today (13:32 and 14:45, +0800) after
  its last PASS at 05:58; `formal/CORRESPONDENCE.md` and `formal/correspondence_anchor_pin.txt` are modified by
  another row right now. `TK-103`/`TK-54` are committed (`ff18f19`, `10136c7`), so that part of §6 is stale, but
  `TK-103` added a new pin (`formal/audited_closure.txt`, verify.sh step 4a2) that this change must regenerate.
  A cold `lean` phase took 1843 s today.

### 9.2 Reasoning

1. **The goal is not served by rushing it.** The goal is graph index = set engine, with the oracle as referee.
   Python is right here and matches the oracle; the defect is in the Lean operational driver, on a shape no
   theorem covers, and it errs towards deny. Fixing it buys agreement of an unproven model on five fixtures and
   no new theorem. That is worth having (a model that under-reports is a model of something other than the
   shipped code), but it is not worth a red `formal/` tree on the day seven other rows integrate.
2. **The change is to load-bearing definitions.** `enum2BaseD` and `enumJob2D` are pinned in
   `formal/headline_definitions.txt` and sit under four names in the audited closure. A wrong edit is loud
   (build red), but it is red for everyone, and the lean gate is already red on this tree for another reason;
   two causes of red in one phase cannot be told apart cheaply.
3. **The sizing came in low, again.** Two of §3's three "only a simp" claims fail on a first-hand read (9.1).
   M is still my estimate, but M with real proof work at 4-6 sites and three Lean-mutation sabotages, each a
   rebuild: a session, not "a few hours beside other work".
4. Plan B stays rejected (XL, moves the three headline statements). Plan C stays rejected as the fix (it
   stops the driver answering and fixes nothing).

### 9.3 What it takes (the row's next action)

Run as the ONLY `formal/` writer, on a tree whose `lean` phase is green before the first edit.

1. Spike, 1 hour, no proof edits: write the new candidate list as a standalone `def` in a probe file under
   `formal/probes/`, `#eval` it on the five TK132 fixtures plus the attribution control (§1 probe 2), a
   multi-parent case, a star parent, a tainted ttu target and a two-stratum case, and compare to Python's
   `_reconcile` candidates. This settles leaf-name reach versus target reach, and says which unprobed shapes
   still diverge. Land the table in this doc.
2. Choose between Plan A (edit `enumJob2D` in place, 9.1 corrections applied) and Plan A' (below) on the
   spike's evidence.
3. Lean: the new list with an unconditional star-free lemma and a bare-part lemma, the nil lemma under
   `ComputedOrDirect`, `enumJob2D` (all three fields), then the sites in 9.1. Rebuild
   `CascadeStrataEnum`, `CascadeStrataAssemble`, `CascadeStrataInv`, `CascadeStrataEdge`, `ShadowBattery`,
   `FullScope`, `Audit`.
4. Pins: `headline_definitions.txt` (2 rows move, new rows), `audited_theorems.txt` and `Audit.lean` (additions),
   `audited_closure.txt` through the `TK-103` probe, the generated counts block, `CORRESPONDENCE.md` §0/§7.
   `headline_statements.txt` must NOT move; if it does, stop, that is Plan B by accident.
5. Conformance: flip `test_residual_public_diff_is_exactly_the_c4_rows` to equality, add the spike's fixtures
   outside `GRAPH_FRAGMENT`, pin every shape that still diverges positively. Sabotages S1-S4 of §3, literal red
   output in the docstrings.
6. `bash formal/verify.sh lean`, then the conformance tiles, one phase per command.

Stop rule: if step 3 needs a new hypothesis on any name in `audited_closure.txt`, or step 4 moves a statement
pin, stop and write it up; do not widen the fragment to make it build.

### 9.4 Open calls (for the lead)

- **Plan A versus Plan A' (UNVERIFIED, not sized).** A' leaves `enumJob2D` and every audited proof untouched:
  a new `enumJob2DT` (with the ttu candidates) used by the `zcli` graph driver, plus one theorem
  `enumJob2DT = enumJob2D` under `ComputedOrDirect`, the same move as `enumJob2D_eq_enumJob2`. It costs zero
  proof patches if the driver's cascade takes its job enumerator as a parameter, and a parallel driver chain if
  `enumJobs2At` is hard-wired (I did not read `Cli.lean` or the cascade driver). It is the more legible form:
  the proved definitions stay byte-identical and the theorem says where the two coincide. A costs the 9.1
  sites but keeps one enumerator. The spike agent reads the driver and decides.
- **Priority.** I leave the row SOMEDAY (owner-accepted rerank, ASK-13, DEC-22). The owner asked for it to be
  done if doable; it is doable in a dedicated session, so promoting it is the owner's call, not mine.
