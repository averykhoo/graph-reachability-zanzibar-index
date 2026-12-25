import ZanzibarProofs.Equiv
import ZanzibarProofs.FullScope
import ZanzibarProofs.GraphIndex.CascadeStrataInv
import ZanzibarProofs.GraphIndex.Exec
import ZanzibarProofs.GraphIndex.LeafBridge
import ZanzibarProofs.SetEngine.Algebra
import ZanzibarProofs.SetEngine.Contains
import ZanzibarProofs.Spec.FuelStable
import ZanzibarProofs.Spec.Counterexample
import ZanzibarProofs.GraphIndex.Leaf
import ZanzibarProofs.GraphIndex.LeafRules
import ZanzibarProofs.GraphIndex.TtuStarWide
import ZanzibarProofs.GraphIndex.FragmentDecide
import ZanzibarProofs.GraphIndex.AdmissionDecide
import ZanzibarProofs.GraphIndex.Write
import ZanzibarProofs.GraphIndex.DirectCorrect
import ZanzibarProofs.GraphIndex.BareStarCorrect
import ZanzibarProofs.GraphIndex.ObjStarWrite
import ZanzibarProofs.GraphIndex.ObjStarCorrect
import ZanzibarProofs.GraphIndex.ObjStarClosure
import ZanzibarProofs.GraphIndex.UsStarWrite
import ZanzibarProofs.GraphIndex.UsStarCorrect
import ZanzibarProofs.GraphIndex.RulesWrite
import ZanzibarProofs.GraphIndex.RulesCorrect
import ZanzibarProofs.GraphIndex.RulesSound
import ZanzibarProofs.GraphIndex.RulesChain
import ZanzibarProofs.GraphIndex.RulesSaturate
import ZanzibarProofs.GraphIndex.RulesComplete
import ZanzibarProofs.GraphIndex.RulesBareStar
import ZanzibarProofs.GraphIndex.Reconcile
import ZanzibarProofs.GraphIndex.ReconcileWrite
import ZanzibarProofs.GraphIndex.ReconcileCorrect
import ZanzibarProofs.GraphIndex.RestrictBase
import ZanzibarProofs.GraphIndex.ReconcileComplete
import ZanzibarProofs.GraphIndex.ReconcileStars
import ZanzibarProofs.GraphIndex.ReconcileStarsComplete
import ZanzibarProofs.GraphIndex.Cascade
import ZanzibarProofs.GraphIndex.CascadeStable
import ZanzibarProofs.GraphIndex.CascadeInv
import ZanzibarProofs.GraphIndex.CascadeEnum
import ZanzibarProofs.GraphIndex.CascadeStrata
import ZanzibarProofs.GraphIndex.CascadeStrataSettle
import ZanzibarProofs.GraphIndex.CascadeStrataEnum
import ZanzibarProofs.GraphIndex.CascadeStrataAssemble
import ZanzibarProofs.GraphIndex.Correct
import ZanzibarProofs.GraphIndex.SelfWitness
import ZanzibarProofs.GraphIndex.TtuDriver
import ZanzibarProofs.GraphIndex.ScopeWitness

/-!
# Axiom audit (plan C4)

`#print axioms` on representative theorems documents the axiom surface. Fully proved
lemmas should depend only on `[propext, Classical.choice, Quot.sound]`; anything
routed through a `sorry` or an `opaque` model lists `sorryAx` / the opaque constant.

This file is DIAGNOSTIC — its output goes to the build log, it is not imported by the
library root. Build it on demand: `lake build ZanzibarProofs.Audit`. The final C4
gate (Phase 6) requires every T-theorem to show only the three standard axioms.
-/

namespace Zanzibar

-- Fully proved — expect only [propext, Classical.choice, Quot.sound]:
#print axioms MemberSet.ext_normalize
#print axioms MemberSet.ext_union
#print axioms MemberSet.containsStar_subtract
#print axioms MemberSet.mem_ext_union
#print axioms restrictionMatches_type
#print axioms wildcard_scoping
#print axioms phat_boundary
#print axioms phat_recurrence
#print axioms pathsOfLength_card_vanish
#print axioms pathCount_addEdge
#print axioms pathCount_removeEdge
#print axioms stratify_none_iff_cycle
#print axioms stratify_topological
-- T1 corrected containsShape distribution (SetEngine/Contains.lean):
#print axioms MemberSet.containsShape_union_focus
#print axioms MemberSet.containsShape_intersect_focus
#print axioms MemberSet.containsShape_subtract_focus
-- T0a ingredient 1 — untainted monotonicity (Spec/FuelStable.lean):
#print axioms evalE_mono
-- T1 — set engine computes sem (SetEngine/Correct.lean), now fully proved:
#print axioms setEngine_correct
-- T5 — cascade convergence + T2a — invariant preservation (GraphIndex/Correct.lean),
-- restated 2026-07-10 over the OPERATIONAL closure `ReachedByDirect` (the abstract
-- `WriteStep`/`ReachedBy` layer was deleted as unsound-by-weakness); plus the
-- concrete graph-model base-case lemmas. Expect only the three standard axioms:
#print axioms cascade_converges_direct
#print axioms graph_reached_inv_direct
#print axioms inv_empty
#print axioms quiescent_empty
#print axioms reach_empty
-- T2a write-path groundwork (GraphIndex/State.lean) — fuel-free reachability,
-- cycle-rejection, primitive invariant preservation, reachB<->NReaches bridge.
-- All expect only the three standard axioms (no `sorryAx`):
#print axioms acyclic_addEdge
#print axioms structInv_addNode
#print axioms structInv_addEdge
#print axioms inv_putResidue
#print axioms reachB_sound
#print axioms nreaches_iff_reachB
#print axioms trail_compress
#print axioms reach_complete
#print axioms reach_iff_nreaches
-- T2a concrete write model, untainted direct fragment (GraphIndex/Write.lean).
-- All expect only the three standard axioms (no `sorryAx`):
-- (`writeDirect_writeStep` / `reachedBy_of_direct` were deleted with the abstract
-- `WriteStep`/`ReachedBy` layer, 2026-07-10 — removed from this list.)
#print axioms structInv_writeDirect
#print axioms inv_writeDirect
#print axioms residueEmpty_writeDirect
#print axioms reachedByDirect_inv
-- T2b groundwork (this session) — read-side relational bridge, edge/tuple
-- soundness, and the graph-reachability ⇒ membership-chain lemma, plus the T2b
-- base case (empty state). All expect only the three standard axioms (no `sorryAx`):
#print axioms GraphModel.probeNonDerived_iff
#print axioms writeDirect_edges
#print axioms reachedByDirect_edge_sound
#print axioms reachedByDirect_nreaches_chain
#print axioms sem_empty_store
#print axioms check_empty
#print axioms graph_correct_empty
-- Evaluator fuel monotonicity on exclusion-free schemas (Spec/FuelStable.lean).
-- Expect only the three standard axioms (no `sorryAx`):
#print axioms semAux_mono
-- **T2b on the star-free pure-direct fragment (GraphIndex/DirectCorrect.lean)** —
-- the semantic core (userset lifting, chain ⇔ sem) and the end-to-end fragment
-- read-correctness theorem. All expect only the three standard axioms (no `sorryAx`):
#print axioms semAux_lift
#print axioms semAux_of_chainN
#print axioms nreaches_of_semAux
#print axioms admitted_edge_complete
#print axioms isDerived_pureDirect
#print axioms stratifiable_pureDirect
#print axioms graph_correct_direct
-- **T2b stage W1a — bare star grants `[user:*]`, ZERO bridges
-- (GraphIndex/BareStarCorrect.lean)** — soundness over `Covers` (leading bare-star
-- hop), the probe-1∨probe-2 completeness disjunction, and the end-to-end widened
-- read-correctness theorem. All expect only the three standard axioms (no `sorryAx`):
#print axioms directLeaf_elim_bs
#print axioms semAux_lift_bs
#print axioms semAux_of_chainN_bs
#print axioms reach_of_semAux_bs
#print axioms admitted_edge_source_char
#print axioms graph_correct_bareStar
-- **T2b stage W1b — object wildcards, the bridge-materializing write model
-- (GraphIndex/ObjStarWrite.lean)** — attack-first established bridges are MANDATORY
-- (machine-checked, unlike the bridge-free W1a); the faithful `writeWild` model
-- (bridge-before-grant + cycle-rejected grant), structural preservation through the
-- `w_all → concrete` bridges, and the W1b write-closure `WildReached`. All expect
-- only the three standard axioms (no `sorryAx`):
#print axioms nodeEnc_wAllNode
#print axioms structInv_ensureBridges
#print axioms structInv_writeWild
#print axioms wildReached_structInv
-- **T2b stage W1c — the userset-star (in-bridge) write model
-- (GraphIndex/UsStarWrite.lean)** — `concrete → w_any` in-bridges for declared
-- subject-wildcard userset shapes, the faithful bridge-before-grant write
-- `writeUsStar` (out-bridges then in-bridges then cycle-rejected grant), structural
-- preservation through the in-bridges, and the W1c write-closure `UsStarReached`.
-- All expect only the three standard axioms (no `sorryAx`):
#print axioms nodeEnc_wAnyNode
#print axioms structInv_ensureInBridges
#print axioms structInv_writeUsStar
#print axioms usStarReached_structInv
-- W1c edge characterization (GraphIndex/UsStarCorrect.lean) — every edge of a
-- `UsStarReached` state is a stored grant, a `w_all → concrete` out-bridge, or a
-- `concrete → w_any` in-bridge (the new W1c machinery). Standard axioms only:
#print axioms bridgedInConcrete_elim
#print axioms ensureInBridges_edges_mem
#print axioms usStarReached_grant_or_bridge
-- W1c completeness semantic core (GraphIndex/UsStarCorrect.lean) — the userset-star
-- leaf eliminations (admitting the `instances`-branch / userset-star direct match),
-- `instances_ne_star`, and `reach_of_semAux_us` (`sem ⇒ probe 1 ∨ probe 2`, threading
-- the `concrete → w_any` in-bridge), parametrized by edge-completeness + in-bridge
-- completeness. Standard axioms only:
#print axioms instances_ne_star
#print axioms directLeaf_elim_us
#print axioms mog_elim_us
#print axioms reach_of_semAux_us
-- W1c soundness semantic core (GraphIndex/UsStarCorrect.lean) — the userset-star-aware
-- lift (`semAux_lift_us`, absorbing a userset-star intermediate via the outer subject's
-- `instances`-branch flow-through), the in-bridge-absorbing chain `UsStarReach`, and its
-- two directions: `UsStarReach ⇒ sem` (`semAux_of_usStarReach`, no `instances` needed —
-- an in-bridge maps to a direct shape-match) and `trail ⇒ UsStarReach`
-- (`usStarReach_of_trail`). Standard axioms only:
#print axioms mog_intro_star
#print axioms objectName_mem_instances
#print axioms directLeaf_grant_usStar
#print axioms semAux_lift_us
#print axioms semAux_one_covers_us
#print axioms semAux_of_usStarReach
#print axioms usStarReach_of_trail
-- W1c ASSEMBLY (GraphIndex/UsStarClosure.lean) — closes `graph_correct_usStar`
-- (`check = sem` on the userset-star fragment) end-to-end. Soundness discharges the
-- fuel obligation via T0a stability (`sem_of_usStar_probe`, no tight chain-length
-- bound — the W1b plain-node count fails since a userset-star grant's source is a
-- `w_any` node). Completeness discharges `reach_of_semAux_us`'s `hEC`/`hib` over the
-- admitted closure `UsStarReachedAdmitted` (`hib` = in-bridge completeness, via the
-- liveness invariant + `isSWU_of_storeValid`). Standard axioms only:
#print axioms storeDeclared_of_storeValid
#print axioms sem_of_usStar_probe
#print axioms isSWU_of_storeValid
#print axioms usStarReachedAdmitted_edge_complete
#print axioms usStarReachedAdmitted_inbridge_live
#print axioms usStarReachedAdmitted_hib
#print axioms graph_correct_usStar
-- **T2b stage W1b — the read-correspondence SOUNDNESS core
-- (GraphIndex/ObjStarCorrect.lean)** — the grant-or-bridge edge characterization,
-- the bridge-absorbing generalized grant chain `GrantReach`, and its two directions:
-- `GrantReach ⇒ sem` (via userset lifting, keyed through `matchingObjects`) and
-- `trail ⇒ GrantReach` (peeling grant / grant+bridge hops). All expect only the
-- three standard axioms (no `sorryAx`):
#print axioms wildReached_grant_or_bridge
#print axioms semAux_lift_os
#print axioms semAux_one_of_grant
#print axioms semAux_of_grantReach
#print axioms grantReach_of_trail
-- completeness semantic core (`sem ⇒ probe 1 ∨ probe 3`), parametrized by
-- edge-completeness + the bridge hypothesis (the admitted, bridge-complete
-- write-closure that discharges them is the deferred next increment):
#print axioms reach_of_semAux_os
-- **T2b stage W1b — the admitted, bridge-complete write-closure
-- (GraphIndex/ObjStarClosure.lean)** — the composed-system closure
-- `WildReachedAdmitted`, edge-completeness (`hEC`), Lemma A (a reachable `w_all`
-- node forces a declared object-wildcard shape), bridge-completeness, the `hbr`
-- discharge, and the operationally-closed completeness theorem (probe 1 ∨ probe 3).
-- All expect only the three standard axioms (no `sorryAx`):
#print axioms wildReachedAdmitted_edge_complete
#print axioms wall_reach_isObjectWildcard
#print axioms writeWild_subjBridge
#print axioms wildReachedAdmitted_bridge_complete
#print axioms wildReachedAdmitted_hbr
#print axioms graph_complete_objStar
-- **T2b stage W1b — SOUNDNESS assembly + full `check = sem`
-- (GraphIndex/ObjStarClosure.lean)** — the plain-node accounting (`≤ 2|T|`) that
-- bounds the `GrantReach` chain length under `fuelBound`, the dead `w_any` probes,
-- and the assembled `graph_correct_objStar` (probe 1 ∨ probe 3, both directions).
-- All expect only the three standard axioms (no `sorryAx`):
#print axioms wildReached_edge_source_ne_wAny
#print axioms ensureBridges_plainCount
#print axioms writeWild_plainCount_le
#print axioms wildReachedAdmitted_plainNodes
#print axioms graph_correct_objStar
-- T3 / T6a / T6b (Equiv.lean), restated 2026-07-10 over the operational closure
-- at fragment scope — now REAL proved theorems (were false over the deleted
-- abstract closure). Expect only the three standard axioms (no `sorryAx`):
#print axioms backend_equivalence_direct
#print axioms exclusion_effective_direct
#print axioms no_ghost_grant_direct
-- T3 / T6a / T6b widened to the W1b object-wildcard fragment (Equiv.lean), one-line
-- corollaries of T1 ∘ graph_correct_objStar. Expect only the three standard axioms:
#print axioms backend_equivalence_objStar
#print axioms exclusion_effective_objStar
#print axioms no_ghost_grant_objStar
-- T3 / T6a / T6b widened to the W1c userset-star fragment (Equiv.lean), one-line
-- corollaries of T1 ∘ graph_correct_usStar. Expect only the three standard axioms:
#print axioms backend_equivalence_usStar
#print axioms exclusion_effective_usStar
#print axioms no_ghost_grant_usStar

-- **T2b stage W2 — the untainted RULE-ROUTING write model
-- (GraphIndex/RulesWrite.lean, 2026-07-10).** The rewrite-fanout write `writeRules`
-- (computed / union / ttu materialized as the rewrite-closure of a raw write, each
-- triple a guarded direct edge) and its full-`Inv`/residue-free/quiescence
-- preservation + the W2 write-closure `ReachedByRules`. Standard axioms only:
#print axioms structInv_writeRules
#print axioms inv_writeRules
#print axioms reachedByRules_inv
-- W2 read-routing (GraphIndex/RulesCorrect.lean): on the untainted fragment taint
-- collapses, so `check` routes to `probeNonDerived` (pure reachability). Standard axioms:
#print axioms taintedKeys_untainted
#print axioms check_eq_probeNonDerived
#print axioms reachedByRules_edge_sound
-- W2 storage-only tupleset fragment (GraphIndex/RulesCorrect.lean, 2026-07-10):
-- attack-first found `check ≠ sem` without the `_validate_ttu_tuplesets` condition
-- (a `computed` tupleset makes the rewrite-fanout fire a TTU on a rewrite-produced
-- triple while `ttuLeaf` reads stored tuplesets). `TtuTuplesetsDirect` + the
-- rewrite-closure structure lemmas: no rewrite outputs a tupleset relation, so a
-- closure tuple on a tupleset relation is the raw seed. Standard axioms only:
#print axioms exprArms_directsOnly
#print axioms no_rewrite_outputs_tupleset
#print axioms rewriteClosure_object
#print axioms rewriteClosure_seed
#print axioms closure_tupleset_is_seed

-- W2 SOUNDNESS core (GraphIndex/RulesSound.lean, 2026-07-10): the rewrite-closure
-- realises `evalE`'s computed/ttu/union recursion. `semAux_of_rewriteClosure` — every
-- rewrite-closure tuple of a stored tuple is a `sem` membership at some fuel (seed =
-- direct self-grant; computed = the predecessor's membership under the computed arm;
-- ttu = `ttuLeaf`'s stored-tupleset disjunct on the seed via `closure_tupleset_is_seed`).
-- `lookup_of_mem` needs `NodupKeys` (the Python schema is a dict). Standard axioms only:
#print axioms lookup_of_mem
#print axioms untainted_noExclAll
#print axioms storeDeclared_of_validRules
#print axioms semAux_seed
#print axioms semAux_step
#print axioms semAux_of_rewriteClosure

-- W2 SOUNDNESS direction end-to-end (GraphIndex/RulesChain.lean, 2026-07-10): the
-- userset lift generalised from PureDirect to UntaintedSchema (`semAux_lift_untainted`,
-- via `evalE_lift` — direct/computed/ttu/union), chain composition over the
-- rewrite-closure (`semAux_of_ruleChain`), and the top-level `sem_of_rules_reach` (graph
-- reachability ⇒ sem; fuel via the T0a-stability sidestep). Standard axioms only:
#print axioms ttuLeaf_elim
#print axioms semAux_lift_untainted
#print axioms rewriteClosure_subjectName
#print axioms rewriteClosure_rel_ne_bare
#print axioms semAux_of_ruleChain
#print axioms sem_of_rules_reach

-- W2 completeness groundwork (GraphIndex/RulesComplete.lean, 2026-07-10): the
-- admitted rule-routed write-closure + edge-completeness of every materialised
-- rewrite-closure tuple. Expect only the three standard axioms:
#print axioms foldl_writeDirect_edge_complete
#print axioms reachedByRulesAdmitted_edge_complete
#print axioms reachedByRulesAdmitted_seed_edge
#print axioms reachedByRules_of_admitted

-- W2 rewrite-closure saturation (GraphIndex/RulesSaturate.lean, 2026-07-10): under
-- rewrite-acyclicity (RewriteRanked) the |keys|+1-level closure is closed under one
-- more rewrite step — the depth-bound the completeness `computed` case consults.
-- Expect only the three standard axioms:
#print axioms rewriteClosure_saturated
#print axioms stepN_rank_ge
#print axioms rwKey_rank_lt

-- W2 completeness core + top-level (GraphIndex/RulesComplete.lean, 2026-07-10):
-- sem ⇒ reach (nreaches_of_semAux_rules, with the computed-case last-edge rewrite
-- nreaches_relation_rewrite) and the full check = sem assembly graph_correct_rules.
-- Expect only the three standard axioms:
#print axioms nreaches_relation_rewrite
#print axioms nreaches_of_semAux_rules
#print axioms graph_correct_rules

-- T3/T6 widened to the W2 rule-routing fragment (Equiv.lean, 2026-07-10), free
-- corollaries of T1 ∘ graph_correct_rules. Expect only the three standard axioms:
#print axioms backend_equivalence_rules
#print axioms exclusion_effective_rules
#print axioms no_ghost_grant_rules

-- T0a statement-level refutation (Spec/Counterexample.lean, 2026-07-10): the
-- pre-`StoreDeclared` statement is machine-checked FALSE. Expect only the
-- standard axioms (decide-based, no sorryAx, no ofReduceBool):
#print axioms T0aCounter.oscillates
#print axioms T0aCounter.fuel_stable_step_false
#print axioms T0aCounter.not_storeDeclared

-- **T0a — FULLY PROVED 2026-07-10** (sorry count 0): the confinement layer
-- (Spec/Confine.lean), the taint-fixpoint + untainted counting stabilization
-- (Spec/Stabilize.lean), the strict Kahn interface, and the rank-induction
-- assembly (Spec/WellDef.lean). Expect only the three standard axioms:
#print axioms evalE_congr
#print axioms step_congr
#print axioms untainted_closed
#print axioms semAux_mono_untainted
#print axioms untainted_stable
#print axioms kahn_topo_strict
#print axioms stratify_covers
#print axioms stratify_topo_strict
#print axioms layer_stable
#print axioms all_stable
#print axioms semAux_fuel_stable_step
#print axioms sem_fuel_stable

-- **ROADMAP W3a — the derived reconcile / residue path, read-side collapse
-- (GraphIndex/Reconcile.lean, 2026-07-10).** On the star-free bare-subject fragment
-- the processor stores no residue row, so the state stays `ResidueEmpty` and the
-- derived read `probeDerived` collapses to the bare edge probe (a derived relation
-- only adds edges — structurally an ordinary `writeDirect`). Standard axioms only:
#print axioms GraphModel.probeDerived_residueEmpty
#print axioms GraphModel.probeDerived_ResidueEmpty
#print axioms GraphModel.check_derived_ResidueEmpty

-- **ROADMAP W3a — the derived reconcile WRITE model (GraphIndex/ReconcileWrite.lean,
-- 2026-07-10).** `checkFn` (the compiled `check_fn`, modelled as `evalE` reading the
-- graph via `graphRec`), the guarded `reconcileKey` derived-edge fold (a derived edge
-- is structurally `writeDirect ⟨s,R,o⟩`), its full Inv/residue-free/quiescence
-- preservation, the W3a write-closure `ReachedByW3a`, and its T2a `Inv` conjunct
-- `reachedByW3a_inv` (residue-free ⇒ the read collapses to the edge probe). The
-- correspondence (checkFn = sem + candidate completeness) is the next increment.
-- Standard axioms only:
#print axioms structInv_reconcileKey
#print axioms inv_reconcileKey
#print axioms reachedByW3a_inv
#print axioms reachedByW3a_residueEmpty

-- **ROADMAP W3a — the `check_fn` ↔ `sem`-step reduction (GraphIndex/ReconcileCorrect.lean,
-- 2026-07-10).** The first spine of the W3a read correspondence: on the `ComputedOnly`
-- derived-def fragment (boolean tree over `computed` refs), `evalE`'s graph node-recursion
-- and `sem`'s fuel recursion agree (`evalE_computedOnly`), so `checkFn` equals one `sem`
-- immediate-consequence step of the derived key given per-relation graph↔`sem` agreement
-- on the operands (`checkFn_eq_semStep`) — isolating the remaining blocker to that
-- per-relation untainted fact. Standard axioms only:
#print axioms evalE_computedOnly
#print axioms checkFn_eq_semStep

-- **ROADMAP W3a — the reconcile edge characterization (GraphIndex/ReconcileCorrect.lean,
-- 2026-07-10).** The structural spine for the bare-subject reach-collapse: the reconcile
-- fold only adds edges (`reconcileKey_edges_mono`), every new edge is a candidate's derived
-- edge (`reconcileKey_edge_sound`), and every edge of a W3a state is either a materialised
-- rewrite-closure tuple (untainted base) or a reconcile derived edge
-- (`reachedByW3a_edge_sound`). Standard axioms only:
#print axioms reconcileKey_edges_mono
#print axioms reconcileKey_edge_sound
#print axioms reachedByW3a_edge_sound

-- **ROADMAP W3a — the bare-subject reach-collapse spine (GraphIndex/ReconcileCorrect.lean,
-- 2026-07-11).** A generic single-edge collapse (`nreaches_collapse_of_source_notarget`),
-- the structural fact that every W3a edge target has a non-`BARE` predicate — so a bare
-- candidate node is never an edge target (`reachedByW3a_edge_target_ne_bare` /
-- `reachedByW3a_bareNode_no_inedge`) — and their assembly: a bare-subject path to a derived
-- object node collapses to a single edge, given every R-node in-edge source is bare
-- (`reachedByW3a_reach_collapse`; the `NoRuleOutputs` gap is the next increment). Standard
-- axioms only:
#print axioms nreaches_collapse_of_source_notarget
#print axioms reachedByW3a_edge_target_ne_bare
#print axioms reachedByW3a_bareNode_no_inedge
#print axioms reachedByW3a_reach_collapse

-- **ROADMAP W3a — `hsrcbare` discharged via `NoRuleOutputs` (GraphIndex/ReconcileCorrect.lean,
-- 2026-07-11).** The reach-collapse's `hsrcbare` hypothesis (every R-node in-edge source is
-- bare) is discharged on the `ComputedOnly` derived-def fragment: such a
-- def emits no `Direct` storage arm, and the taint filter emits no rewrite outputting `(dt,R)`
-- (`noRuleOutputs_of_derived`) and no stored tuple sits on it — killing the base leg, leaving
-- every R-node in-edge a bare-sourced reconcile edge (`reachedByW3a_Rnode_source_bare`).
-- Hence the fully-discharged collapse `reachedByW3a_reach_collapse_root`. Standard axioms only:
#print axioms noRuleOutputs_of_derived
#print axioms reachedByW3a_Rnode_source_bare
#print axioms reachedByW3a_reach_collapse_root

-- **ROADMAP W3a — reconcile-edge reachability inertness (GraphIndex/ReconcileCorrect.lean,
-- 2026-07-11).** Resolves the flagged R-node-source subtlety: on the single-stratum W3a
-- fragment the derived boolean `R` is terminal (`NoTtuTarget` + `NoStoreSubjectR`), so no
-- rewrite-closure subject predicate is `R` (`rewriteClosure_subject_pred_ne`) and no W3a edge
-- is sourced at an `R`-userset node (`reachedByW3a_edge_source_ne_R` /
-- `reachedByW3a_Rnode_not_source`) — the R-node has no out-edge. Hence a reconcile pass is
-- reachability-inert for any non-R-node read (`reconcileKey_reach_inert`, via the generic
-- `nreaches_cons_inert`). The per-pass inertness the multi-pass `hag` transfer folds over.
-- Standard axioms only (two axiom-free):
#print axioms nreaches_cons_inert
#print axioms rewriteClosure_subject_pred_ne
#print axioms reachedByW3a_edge_source_ne_R
#print axioms reachedByW3a_Rnode_not_source
#print axioms reconcileKey_reach_inert

-- **ROADMAP W3a — multi-pass reconcile inertness folded to the untainted base
-- (GraphIndex/ReconcileCorrect.lean, 2026-07-11).** Folds `reconcileKey_reach_inert` over the
-- whole W3a write path: for a W3a state there is an untainted base (`ReachedByRules`) with the
-- same reachability into every *untainted-key* node (`isDerived S (v.type,v.pred) = false`).
-- Each reconcile pass writes only into its derived R-node (`hder : isDerived (dt,R) = true`),
-- distinct from any untainted target since equal keys share `isDerived`; the R-node-not-a-source
-- premise comes from the pre-pass sub-derivation via the schema-level terminal hypothesis
-- `hterm`. The reachability half of the `hag` reduction (PROOF_STATUS point 2). Standard axioms:
#print axioms reachedByW3a_reach_inert

-- **ROADMAP W3a — the operand-read reduction to the untainted base
-- (GraphIndex/ReconcileCorrect.lean + State.lean, 2026-07-11).** Upgrades the inertness fold to
-- a biconditional (`reachedByW3a_reach_inert_iff`, backward via the general subset-monotonicity
-- `NReaches.mono_subset` + `σ0.edges ⊆ σ.edges`), then lifts it to the `probeNonDerived` read
-- `hag` consults: every W3a edge endpoint is plain on the star-free fragment
-- (`reachedByW3a_edges_plain`, using the new star-free constructor fields), so the read collapses
-- to probe 1 (`probeNonDerived_plainEdges`, strengthened to need only plain edges), and
-- `graphRec_reduce_base` equates the operand read on the full W3a state to the read on the
-- untainted base for every untainted operand relation. Reduces `hag` to a *base* per-relation W2
-- fact. Standard axioms only:
#print axioms NReaches.mono_subset
#print axioms reachedByW3a_reach_inert_iff
#print axioms reachedByW3a_edges_plain
#print axioms probeNonDerived_plainEdges
#print axioms graphRec_reduce_base

-- **ROADMAP W3a Step A — schema restriction to the untainted fragment
-- (GraphIndex/RestrictBase.lean, 2026-07-11).** The `hag` base reduction: restrict `S` to
-- `S↾U := restrictUntainted S` (drop every tainted-key def), which is untainted
-- (`untaintedSchema_restrict`, under `NodupKeys`), and transfer `sem` between `S` and `S↾U` on
-- untainted keys (`semAux_restrict`) — untaintedness is hereditary (the taint fixpoint confines
-- an untainted def's references to untainted keys, `untainted_closed`), so evaluating an untainted
-- relation never consults a dropped derived def. `restrictUntainted_lookup`: the schemas agree at
-- every untainted key. This lets `graph_correct_rules` (proved over whole-schema `UntaintedSchema`)
-- discharge the mixed-schema `hag` as a black box. Standard axioms only:
#print axioms untaintedSchema_restrict
#print axioms restrictUntainted_lookup
#print axioms semAux_restrict
-- The rewrite fan-out is preserved by the restriction (tainted defs emit no arms), the
-- state-transfer groundwork: schemaRewrites unchanged, hence rewriteStep and the bounded
-- closure (at any fixed fuel) unchanged. Standard axioms only:
#print axioms schemaRewrites_restrict
#print axioms rewriteClosureAux_restrict
-- **The fuel bridge, closed (2026-07-11).** The two canonical closures — `rewriteClosure S t`
-- (fuel `|S.keys|+1`) and `rewriteClosure (S↾U) t` (smaller fuel `|S↾U.keys|+1`) — have identical
-- membership. `⊇` is unconditional fuel monotonicity (`rewriteClosureAux_mono` via the `stepN`
-- layer algebra); `⊆` is saturation of the `S↾U`-closure, whose `RewriteRanked (S↾U)` is built
-- from `RewriteRanked S` by rank COMPRESSION (`rewriteRanked_restrict`, counting `S↾U`-keys ranked
-- below `k`), given the faithful side condition `RewriteMatchDeclared` (every rewrite's match key
-- is a declared untainted relation, confining each step to the kept cone). Standard axioms only:
#print axioms rewriteRanked_restrict
#print axioms rewriteClosure_restrict_mem_iff

-- **The state transfer (2026-07-11).** From an admitted rule-routed state `σ0` over the MIXED
-- schema `S`, `exists_admitted_restrict` builds a canonical `ReachedByRulesAdmitted σ' (S↾U) T`
-- with identical edge membership. Both edge sets are exactly the materialised rewrite closures
-- (`reachedByRules_edge_sound` / `reachedByRulesAdmitted_edge_complete`), which agree by the fuel
-- bridge; the admissions transfer because they depend only on the acyclicity of the shared target
-- relation `σ0.edges` (`foldAdmits_of_acyclic` — a `writeDirect` fold admits when every
-- materialised edge lands in an acyclic relation containing the running edges). Standard axioms:
#print axioms foldAdmits_of_acyclic
#print axioms exists_admitted_restrict

-- **The base `hag` equation (2026-07-11) — Step A closed.** `graphRec_base_eq`: on an admitted
-- rule-routed state `σ0` over the MIXED schema `S`, the operand read `graphRec σ0 s dt on r'`
-- (for an untainted operand `r'`) equals `sem S T ⟨s, r', ⟨dt,on⟩⟩`. Composes the state transfer
-- with `graph_correct_rules` over `S↾U`: `graphRec σ0 = probeNonDerived σ0 = probeNonDerived σ'`
-- (edge agreement) `= check σ' = sem (S↾U) T q'` `= sem S T q'` (`semAux_restrict` at `fuelBound S`
-- + fuel stability over the untainted `S↾U`). Fragment premises: `ComputedOnly`-derived defs (⇒
-- stored relations untainted, ⇒ the W2 restriction hypotheses transfer), `RewriteMatchDeclared`,
-- and the W2 conditions on the base. This discharges the W3a correspondence blocker `hag` on an
-- admitted base. Standard axioms only:
#print axioms graphRec_base_eq

-- **The `check_fn` ↔ `sem` bridge (2026-07-11) — Step B increment 1.** `checkFn_eq_sem`: on a
-- W3a-*admitted* state `σ`, the compiled `check_fn` for a bare subject `s` at a `ComputedOnly`
-- derived key `(dt, R)` (untainted computed leaves) equals `sem S T ⟨s, R, ⟨dt,on⟩⟩`. Composes
-- `graphRec_reduce_base_adm` (operand reads reduce to the admitted base — the admitted analog of
-- `graphRec_reduce_base`), `graphRec_base_eq` (base read = `sem`), `semAux_qirrel` (`sem` never
-- reads the query except through `instances`, which discards it — so the operand `sem` at query
-- `⟨s,r',o⟩` feeds `checkFn_eq_semStep`'s enclosing query `⟨s,R,o⟩`), and T0a fuel stability.
-- Standard axioms only:
#print axioms semAux_qirrel
#print axioms graphRec_reduce_base_adm
#print axioms checkFn_eq_sem

-- **Derived-edge soundness (2026-07-11) — Step B forward half.** `reachedByW3aAdmitted_derived_edge_
-- sound`: on a W3a-admitted state a materialised derived edge `subjNode s → objNode ⟨dt,on⟩ R`
-- (bare star-free `s`) witnesses `sem S T ⟨s,R,⟨dt,on⟩⟩ = true`. The base leg cannot feed the
-- derived R-node (`reachedByRules_derived_no_inedge`); a reconcile leg either inherits the
-- edge (IH) or wrote it, and the guard at a W3a-admitted prefix mid-state (`reconcileKey_edge_guard`)
-- becomes `sem` via `checkFn_eq_sem`. Standard axioms only:
#print axioms reconcileKey_edge_guard
#print axioms reachedByW3aAdmitted_derived_edge_sound

-- **Candidate completeness + the W3a assembly (2026-07-11) — Step B closed.** `w3aComplete_derived_
-- edge`: on a coverage-complete W3a state a `sem`-true bare subject's derived edge is materialised
-- (the covering job enumerates it; guard = sem via `checkFn_eq_sem`; admitted terminal write;
-- persists — `reconcileKey_edge_present` + `reconcileJobs_edges_mono`). `graph_correct_w3a`: on a
-- W3a-complete state `check = sem` for every BARE-subject star-free query — untainted via the base
-- reduction, derived via the residue-empty edge probe glued by soundness/completeness. Scope is
-- bare-subject (attack-first: a userset on a derived key can be sem-true while the residue-empty
-- read is false — W3b's `upos`). Standard axioms only:
#print axioms w3aComplete_derived_edge
#print axioms graph_correct_w3a

-- **T3/T6 at W3a scope (2026-07-11) — Step C.** The backend-equivalence / deny-propagation /
-- no-ghost-grant corollaries at the star-free bare-subject derived-boolean fragment (T1 ∘
-- `graph_correct_w3a`); T6a carries the first real exclusion content. Standard axioms only:
#print axioms backend_equivalence_w3a
#print axioms exclusion_effective_w3a
#print axioms no_ghost_grant_w3a

-- **ROADMAP W3b — the userset `upos` residue (GraphIndex/ReconcileUpos.lean, 2026-07-11).**
-- The write model `reconcileUposKey` (per-candidate insert/remove on the `upos` list, faithful to
-- `DeltaProcessor._reconcile_subject`'s userset branch — edge-free, blind-audit P4), the congruence spine (`checkFn`
-- reads only the edge/node core, hence is constant across the upos fold), the whole-fold membership
-- characterization, and the W3b read collapse (`probeDerived` on a `upos`-only residue table:
-- star ⇒ false, userset ⇒ `upos` membership, bare ⇒ the W3a edge probe). Standard axioms only:
#print axioms checkFn_congr
#print axioms reconcileUposKey_upos_mem
#print axioms GraphModel.probeDerived_uposOnly
#print axioms GraphModel.check_derived_uposOnly

-- **W3b closure + shadow projection + T2a (GraphIndex/ReconcileUposComplete.lean, 2026-07-11).**
-- `ReachedByW3b` (admitted base + interleaved bare-edge and userset-upos passes); the SHADOW
-- PROJECTION `reachedByW3b_shadow` (every W3b state has a W3a-admitted shadow with identical core,
-- so all W3a edge/reach facts transfer); residue provenance; `reachedByW3b_inv` — the full `Inv`
-- with CONTENTFUL I6 (`uposEdgeFree` proved for real: a upos member is userset-shaped while every
-- path onto the derived R-node is a single bare-sourced edge). Standard axioms only:
#print axioms reachedByW3b_shadow
#print axioms reachedByW3b_residue_provenance
#print axioms reachedByW3b_inv

-- **W3b correspondence + assembly (2026-07-11).** `checkFn_eq_sem_w3b` (subject-generic, via the
-- shadow); `upos` soundness (an entry witnesses `sem`, the fold-constant guard at the W3b pass-start
-- state); `upos` persistence + userset completeness (`w3bComplete_derived_upos`: the covering upos
-- job writes the entry, later jobs keep it — a same-key re-reconcile re-evaluates the guard, which
-- is `sem = true`); bare completeness through the covering edge job; and the W3b assembly
-- `graph_correct_w3b`: `check = sem` on EVERY star-free query — the W3a bare-subject scope
-- restriction is lifted, userset subjects on derived keys are answered by `upos`. Standard axioms
-- only:
#print axioms checkFn_eq_sem_w3b
#print axioms reachedByW3b_upos_sound
#print axioms reconcileJobsB_upos_persist
#print axioms w3bComplete_derived_edge
#print axioms w3bComplete_derived_upos
#print axioms graph_correct_w3b

-- **T3/T6 at W3b scope (2026-07-11).** The backend-equivalence / deny-propagation / no-ghost-grant
-- corollaries with the bare-subject hypothesis GONE — T6a now covers a userset subject excluded by
-- a derived `but not` (the P4 non-leak, both directions). Standard axioms only:
#print axioms backend_equivalence_w3b
#print axioms exclusion_effective_w3b
#print axioms no_ghost_grant_w3b

-- **ROADMAP W3c — star coverage and the `stars`/`neg` residue, write half + T2a
-- (GraphIndex/ReconcileStars.lean, 2026-07-11).** The wholesale residue recompute
-- `reconcileResidueKey` (stars = the star-subject `checkFn` filter — the pointwise form of the
-- compiled star fold `plan.stars_fn`; `neg` = covered ∧ expr-false; `upos` gains its ¬covered
-- guard) and the covered-guarded edge fold (`want_edge = should ∧ ¬covered`). Three structural
-- devices: the COVERED-FILTER COLLAPSE `reconcileKeyC_eq_filter` (the covered guard is
-- fold-constant, so the W3c edge fold IS a W3a `reconcileKey` on the filtered candidates — all
-- W3a fold lemmas transfer); the shadow projection `reachedByW3c_shadow`; and STAR-GENERAL
-- operand-read inertness `graphRec_reconcileKey_inert` (NO `StarFreeStore` — all four probe
-- targets of an untainted-key read differ from the terminal R-node), which pins every persisted
-- `stars` row to the canonical star set of the chain base (`reachedByW3c_master`) — and, via
-- `reconcileKey_edge_guard` + prefix-mid-state inertness, pins GUARD CANONICITY: every `neg`
-- member is canonically expr-false, every `upos` member canonically expr-true, every reconcile
-- edge source canonically expr-true and uncovered (the graph-internal half of the W3c read
-- correspondence; composing with a star-relaxed base equation `checkFn = sem` is what remains). T2a
-- `reachedByW3c_inv`: the full `Inv` with ALL FOUR I6 clauses contentful for the first time —
-- `negStarCovered` (write-time filter), `uposNegDisjoint` (covered vs ¬covered, same row),
-- `uposEdgeFree` (userset member vs bare-sourced single edge), and `negEdgeFree` (the space rule
-- cross-pass: a `neg` member is canonically covered, every reconcile edge source canonically
-- uncovered) — with no `StarFreeStore` hypothesis anywhere. Standard axioms only:
#print axioms reconcileKeyC_eq_filter
#print axioms reachedByW3c_shadow
#print axioms graphRec_reconcileKey_inert
#print axioms reachedByW3c_master
#print axioms reachedByW3c_inv

-- **ROADMAP W3c read half, step 1 — the untainted correspondence over BARE-STAR stores
-- (GraphIndex/RulesBareStar.lean, 2026-07-11).** `graph_correct_rulesBS`: W2's `check = sem`
-- re-proved with `StarFreeStore` weakened to `BareStarStore` + `TtuStarFree` (no wildcard TTU
-- parents — attack-CONFIRMED necessary: a star tupleset tuple needs the W1c in-bridges the
-- rule-routed write model does not materialise), and the query scope widened to STAR-BARE
-- subjects (probe 1 at the `wAny` source) — the star-subject instance the W3c `stars ↔ sem`
-- correspondence consumes. Machinery: closure star-characterisation
-- (`rewriteClosure_star_subject`: no ttu arm ever fires on a star-subject closure member, so it
-- carries the seed's full subject — bare), subject-generic per-hop soundness
-- (`semAux_of_rewriteClosure_bs`) + userset lift (`semAux_lift_untainted_bs`) + chain composition
-- (`semAux_of_ruleChain_bs`, via global `subjNode` injectivity), the star→concrete coverage
-- transfer `semAux_star_to_bare` (probe-2 glue: a `wAny`-source chain IS a star-subject chain),
-- and completeness `nreaches_of_semAux_rulesBS` (probe-1 ∨ probe-2 disjunction). Standard axioms
-- only:
#print axioms rewriteClosure_star_subject
#print axioms semAux_of_rewriteClosure_bs
#print axioms semAux_lift_untainted_bs
#print axioms semAux_of_ruleChain_bs
#print axioms semAux_star_to_bare
#print axioms nreaches_of_semAux_rulesBS
#print axioms rulesAdmitted_edge_endpoints_bs
#print axioms graph_correct_rulesBS

-- **ROADMAP W3c read half, step 1 CLOSED — the star-relaxed base equation
-- (RestrictBase.lean + ReconcileComplete.lean, 2026-07-11).** `graphRec_base_eq_bs`: the
-- admitted mixed-schema base's operand read = `sem` over `BareStarStore` + `TtuStarFree`
-- stores, subject-generic up to star-BARE subjects (the schema-restriction route with
-- `graph_correct_rulesBS` as the untainted black box; `TtuStarFree` transfers to `S↾U`
-- because the restriction preserves `schemaRewrites`). `graphRec_reduce_base_adm_bs`: the
-- W3a-admitted state's operand read reduces to the base with NO `StarFreeStore` — the
-- plain-edges probe-killing shortcut is replaced by transferring ALL FOUR probes (both
-- probe targets carry the untainted key `(dt, r')`, so the reach-inertness applies to each
-- verbatim). `checkFn_eq_sem_bs`: the composed star-relaxed `checkFn ↔ sem` bridge — the
-- form the W3c `coveredFn`/`stars ↔ sem` correspondence consumes. Standard axioms only:
#print axioms graphRec_base_eq_bs
#print axioms graphRec_reduce_base_adm_bs
#print axioms checkFn_eq_sem_of_base_bs
#print axioms checkFn_eq_sem_bs

-- **ROADMAP W3c read half CLOSED — the linchpin + the assembly
-- (GraphIndex/ReconcileStarsComplete.lean + Equiv.lean, 2026-07-11).**
-- `checkFn_eq_sem_w3c`: the star-relaxed `checkFn = sem` on ANY W3c state (through the
-- W3a-admitted shadow). `coveredFn_declared` — THE LINCHPIN, no ghost star coverage: a
-- `sem`-covered shape is DECLARED (true computed leaf → wAny-sourced probe → first edge →
-- materialised closure tuple → the star seed carries its subject → `restrictionMatches`'
-- wildcard flag names a `declaredWildcardShapes` entry — PASS 1, and since 2026-09-14h the
-- conclusion says so: the trace has always ended at a literal wildcard restriction, and
-- stating it over the corrected two-pass `wildcardShapes` was throwing that away).
-- `w3c_row_char`: every persisted row reads
-- at `sem` level (master provenance + the star-relaxed bridge). Batch completeness for the
-- WHOLESALE residue recompute: `reconcileJobsC_row_isSome` (row existence),
-- `reconcileJobsC_neg_complete` / `reconcileJobsC_upos_complete` (an attack-first `#eval`
-- confirmed the ∀-targeting-jobs enumeration form is NECESSARY — a second same-key pass
-- with an incomplete `negCands` drops the exclusion), `w3cComplete_derived_edge` (the
-- covered-filter survival + prefix-mid-state inertness + terminal admitted write).
-- **T2b `graph_correct_w3c`**: `check = sem` on star-CARRYING stores (`BareStarStore` +
-- `TtuStarFree`; `hWSbare` = decision-15 bare-only declared shapes) for bare, star-BARE,
-- and userset subjects — all three `probeDerived` branches: star ⇒ `stars`, bare ⇒ edge ∨
-- (`stars` ∖ `neg`), userset ⇒ `upos`. T3/T6 `*_w3c`: `backend_equivalence_w3c`,
-- `exclusion_effective_w3c` (a concrete subject excluded from UNDER a `T:*` grant — the
-- space rule's `neg` actually excludes), `no_ghost_grant_w3c`. Standard axioms only:
#print axioms checkFn_eq_sem_w3c
#print axioms coveredFn_declared
#print axioms w3c_row_char
#print axioms reconcileJobsC_neg_complete
#print axioms reconcileJobsC_upos_complete
#print axioms w3cComplete_derived_edge
#print axioms graph_correct_w3c
#print axioms backend_equivalence_w3c
#print axioms exclusion_effective_w3c
#print axioms no_ghost_grant_w3c

-- **ROADMAP W3d-1a — the cascade scheduling layer (GraphIndex/Cascade.lean,
-- 2026-07-11e).** The scheduler is now IN the model: logged writes emit one outbox
-- row per accepted routed edge (`writeLoggedRules`), `affectedKeys` maps a frontier
-- row to the derived keys reading its reach cone (`_map_deltas_to_keys` + `_fan_out`
-- `via='computed'`, fragment-restricted), and `runCascade` reconciles the mapped keys
-- then models Python's final quiescence check (the leftover `raise
-- InvariantViolation` at the tail of
-- `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade`) as a reject branch. The
-- interleaved closure `ReachedByW3d`
-- admits writes AFTER cascades (the W3a–W3c chains could not). **T5, contentful and
-- justified**: `runCascade_no_abort` — the reject branch never fires at one stratum
-- (every pass-emitted row sits at a terminal derived R-node whose predicate no
-- derived def reads as an operand, so it maps to no keys); `cascade_drains` — the
-- post-cascade state is `Quiescent`, with the watermark advance EARNED by no-abort,
-- never asserted (the fix for the deleted vacuous `cascade_converges` shape).
-- R-node terminality re-proved over the interleaved closure
-- (`reachedByW3d_edge_source_ne_R`). Standard axioms only:
#print axioms writeLoggedRules_evalEq
#print axioms reconcileJobsL_evalEq
#print axioms reconcileJobsL_outbox_sound
#print axioms reachedByW3d_edge_source_ne_R
#print axioms reachedByW3d_Rnode_not_source
#print axioms runCascade_no_abort
#print axioms cascade_drains

-- **ROADMAP W3d decision 7 — the DIFFING edge audit (GraphIndex/ReconcileDiff.lean,
-- 2026-07-11f).** Attack-first `#eval` REFUTED the naive W3d-1b read statement over
-- the add-only pass: on `viewer := member ∖ banned` (no star grants), a post-cascade
-- `banned` add flips the derived guard down and the second cascade cannot retract the
-- stale derived edge — `check = true ≠ sem = false` at a fully-drained state. Python
-- retracts it (the `_write_derived(..., add=False)` arm of
-- `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subject`). The W3d pass is now the
-- diffing audit `reconcileStarsKeyD` (add when `want`, remove ALL copies of the pair
-- when `¬want`); T5 above is re-earned over it. Removal is path-inert off the pass's
-- terminal R-node (`nreaches_remove_terminal`), giving BOTH inertness directions —
-- the foundation for W3d-1b settledness. Standard axioms only:
#print axioms nreaches_remove_terminal
#print axioms reconcileKeyD_edge_sound
#print axioms reconcileKeyD_Rnode_terminal
#print axioms reconcileKeyD_reach_inert
#print axioms reconcileKeyD_reach_pres

-- **W3d-1b groundwork — per-key edge EXACTNESS of the diffing pass.** The guard
-- `wantEdge = checkFn ∧ ¬covered` is fold-invariant (operand-read inertness), so one
-- full-object diffing pass makes the key's derived edge set EXACTLY the wanted
-- candidates plus untouched non-candidates — candidate history is erased
-- (`reconcileStarsKeyD_edge_char`, the cascade-leg heart of settledness):
#print axioms graphRec_reconcileKeyD_inert
#print axioms wantEdge_reconcileKeyD_inert
#print axioms reconcileKeyD_edge_char
#print axioms reconcileStarsKeyD_edge_char

-- **W3d-1b — FAN-OUT COMPLETENESS (GraphIndex/CascadeStable.lean, 2026-07-11g).**
-- The cross-key re-reconcile hazard as a theorem, contrapositive form: a derived key
-- NOT in `cascadeKeys` after a logged write leg has its operand `graphRec` — hence
-- the pass guard `checkFn`/`coveredFn` — unchanged by the leg. Route: a changed
-- probe's new path factors through a routed edge (`nreaches_factor`) whose emitted
-- frontier row (`writeLoggedRules_edge_delta`) has the operand node in its reach
-- cone, putting the key in `affectedKeys` (`mem_affectedKeys`). Probes 3–4 stay dead
-- on plain edge targets (`reachedByW3d_edges_target_plain` — the fence the attack
-- found load-bearing: an OUT-of-fragment object-star write flips probe 3 at every
-- object while mapping no keys —
-- `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` dirties no derived
-- own-key from a star-named object end). Plus `cascadeKeys` write-leg
-- monotonicity (dirty keys stay dirty until a cascade) and endpoint closure over the
-- whole interleaved chain. Standard axioms only:
#print axioms nreaches_factor
#print axioms writeLoggedRules_edge_delta
#print axioms reachedByW3d_edgesClosed
#print axioms reachedByW3d_edges_target_plain
#print axioms mem_affectedKeys
#print axioms writeLeg_reach_stable
#print axioms writeLeg_graphRec_stable
#print axioms writeLeg_checkFn_stable
#print axioms cascadeKeys_writeLeg_mono

-- **W3d-1b — the UNTAINTED-CORE SHADOW and the W3d read bridge
-- (GraphIndex/CascadeStable.lean, 2026-07-11g).** The W3a shadow does not extend
-- over diffing passes, so W3d gets a weaker projection: every W3d state differs
-- from a rules-ADMITTED state on the CURRENT store only in edges into terminal
-- derived R-nodes (`UntaintedShadow`), which no untainted probe traverses
-- (`shadow_reach_agree`). New content vs the W3c `CoreEq` shadow: the write-leg
-- ADMISSION transfer (`shadow_admitEdge_agree` — the cycle probe's back-reach
-- target is a closure subject node, never a `DerNode` on the fragment), so the
-- logged fold and the shadow's `writeRules` fold accept the same edges. Corollary:
-- **`checkFn_eq_sem_w3d`** — the pass guard equals `sem` at EVERY W3d state,
-- cascaded or not (attack `#eval`: guard = sem across a 6-write chain with three
-- deliberately uncascaded mid-transaction states; the DERIVED read is what goes
-- stale, not the guard). Standard axioms only:
#print axioms shadow_reach_agree
#print axioms shadow_admitEdge_agree
#print axioms untaintedShadow_foldAdmits
#print axioms untaintedShadow_applyD
#print axioms untaintedShadow_reconcileJobsD
#print axioms untaintedShadow_cascade
#print axioms reachedByW3d_shadow
#print axioms shadow_graphRec_agree
#print axioms checkFn_eq_sem_w3d

-- **W3d-1b — SETTLEDNESS TRANSPORT (GraphIndex/CascadeStable.lean, 2026-07-11g).**
-- Write legs cannot touch ANY derived key's representation: rows are write-inert
-- (`writeLoggedRules_residue`) and no rule-routed edge lands on a derived
-- R-node (`writeLeg_derived_inedges_eq` — model-level I5 exclusivity). The semantic
-- complement `writeLeg_sem_stable`: at an UNMAPPED key the write does not change
-- `sem` either — guard = `sem` on BOTH sides of the leg (the read bridge at both
-- stores) and the guard is stable (fan-out completeness) — the cross-key hazard's
-- absence, semantically. `SettledKey` (the soundness-side per-key predicate: row
-- members carry their `sem` verdicts, derived edges witness `sem`-true subjects)
-- transports across write legs at unmapped keys (`settledKey_writeLeg`) and across
-- cascades at untargeted keys (`settledKey_cascade_untargeted` — passes touch only
-- their own keys' rows/in-edges, store unchanged). Standard axioms only:
#print axioms writeLoggedRules_residue
#print axioms writeLeg_derived_inedges_eq
#print axioms writeLeg_sem_stable
#print axioms settledKey_writeLeg
#print axioms reconcileJobsD_other_key_fixed
#print axioms settledKey_cascade_untargeted

-- **W3d-1b CLOSED — TARGETED RE-SETTLEMENT, THE INVARIANT, `graph_correct_w3d`
-- (GraphIndex/CascadeSettle.lean, 2026-07-11h).** The coverage chain `ReachedByW3dC`
-- carries, per cascade job, the audit-enumeration coverage clauses (`W3dJobCoverage`
-- — `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile` steps (2)/(2b); the
-- edge-holder clause is attack-confirmed load-bearing:
-- a pre-leg STALE edge holder missing from `cands` survives the diff audit and
-- breaks `check = sem` at a fully-drained state). `settledComplete_cascade_targeted`:
-- a cascade leg RE-SETTLES every targeted key — the last targeting job wholesale-
-- rewrites the row and diff-audits the edges, guards read at mid-batch states where
-- `checkFn = sem`. `reachedByW3dC_settled`: at EVERY chain state, every declared
-- derived key is dirty (`∈ cascadeKeys`) or `SettledKey ∧ CompleteKey`. At a
-- fully-drained state (`cascadeKeys = []` — what every accepted cascade produces,
-- `cascade_drains` + `cascadeKeys_nil_of_quiescent`) all keys are settled, giving
-- **`graph_correct_w3d`**: `check = sem` for bare/star-BARE/userset subjects at any
-- state of the interleaved scheduler chain — writes, outbox fan-out, cascades, and
-- stale-edge retraction all inside the verified perimeter. T3/T6 corollaries
-- restated at W3d scope. Standard axioms only:
#print axioms reachedByW3d_schema
#print axioms reachedByW3d_reach_collapse_root
#print axioms reachedByW3dC_toW3d
#print axioms completeKey_writeLeg
#print axioms completeKey_cascade_untargeted
#print axioms reconcileJobsD_key_edge_sem
#print axioms settledComplete_cascade_targeted
#print axioms sem_nil_derived_false
#print axioms reachedByW3dC_settled
#print axioms cascadeKeys_nil_of_quiescent
#print axioms graph_correct_w3d
#print axioms backend_equivalence_w3d
#print axioms exclusion_effective_w3d
#print axioms no_ghost_grant_w3d

-- **W3d-1c (part 3a) — the STRUCTURAL invariant over the interleaved chain
-- (GraphIndex/CascadeInv.lean).** The structural half of the deferred T2a carry
-- `reachedByW3d_inv`: every W3d state satisfies `StructInv` (schema fixity, node
-- encoding, edge endpoint-closure, ACYCLICITY) with NO fragment hypotheses.
-- Acyclicity is free on the chain — every added edge is a cycle-rejecting `writeDirect`,
-- every removed edge only shrinks reach (`removeEdgePair`/`NReaches.mono_subset`). The
-- four I6 residue-hygiene clauses (which need the `ComputedOnly`/terminality fragment)
-- remain the open half of `reachedByW3d_inv`. Standard axioms only:
#print axioms structInv_reconcileStarsKeyD
#print axioms structInv_runCascade
#print axioms reachedByW3d_structInv
#print axioms reachedByW3dC_structInv

-- **W3d-1c (part 3b) — the edge-free I6 residue-hygiene clauses
-- (GraphIndex/CascadeInv.lean).** `reachedByW3d_residueHygienic`: at every W3d state,
-- every persisted residue row has `neg ⊆ stars-covered` (`negStarCovered`) and
-- `upos ∩ neg = ∅` (`uposNegDisjoint`) — the two `Inv` clauses that read only the row,
-- not the edges — with NO fragment hypotheses. `reconcileResidueKey` writes
-- `neg = negCands.filter (stars.contains ∧ ¬checkFn)` and `upos = uposCands.filter
-- (¬stars.contains ∧ checkFn)` (`src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile`
-- steps (2) and (2c)), so both clauses hold of every
-- written row by construction; writes/pushes are residue-inert. This leaves only the
-- two EDGE-referencing I6 clauses (`negEdgeFree`/`uposEdgeFree`, which need R-node
-- terminality) open for the full `reachedByW3d_inv`. Standard axioms only:
#print axioms residueHygienic_reconcileStarsKeyD
#print axioms reachedByW3d_residueHygienic

-- **W3d-1c (part 3c) — the edge-referencing I6 clauses + the FULL W3d T2a
-- (GraphIndex/CascadeInv.lean).** Attack-first REFUTED the plain-chain statement
-- (`#eval`, CascadeInv header): without the coverage clauses a stale non-candidate
-- edge survives the diff audit while a later pass writes its holder into `neg` —
-- `negEdgeFree` is FALSE over `ReachedByW3d`, so the invariant lives on the coverage
-- chain. `reachedByW3d_residueDeclared`: every persisted row names a declared derived
-- key at a concrete object (no fragment hyps). `reachedByW3dC_edgeHygienic`: at every
-- COVERAGE-chain state no `neg`/`upos` member reaches its key's R-node — write legs
-- keep rows and derived in-edges (model-level I5) with the reach collapse turning any
-- path into a single edge; targeted cascade keys land `SettledKey`, whose row verdicts
-- contradict its edge verdicts (`neg` member `sem`-false vs edge holder `sem`-true;
-- `upos` member userset-shaped vs edge source bare); untargeted keys keep row and
-- in-edges verbatim. **`reachedByW3dC_inv`**: the full 8-clause `Inv` at EVERY state
-- of the coverage chain — dirty keys and mid-drain states included — completing the
-- deferred W3d T2a carry. Standard axioms only:
#print axioms reachedByW3d_residueDeclared
#print axioms reachedByW3dC_edgeHygienic
#print axioms reachedByW3dC_inv

-- **W3d-1c piece B — the audit enumeration + `W3dJobCoverage` DISCHARGED.** The
-- coverage clauses were carried as chain-side hypotheses; here they are proved of a
-- state-derived enumeration. The spine: for a star-free subject each operand leaf read
-- decomposes pointwise as its shape-star's read OR a concrete-specific reach probe
-- (`probeNonDerived_concrete_decomp`), so a subject triggering neither probe reads
-- exactly like its star (`checkFn_eq_coveredFn_of_no_extra`, `evalE` congruence,
-- exclusion-safe). `leafConcretes` reads the enumeration off the state (plain star-free
-- nodes hitting a computed-leaf target); `w3d_leg_context` reconstructs the read bridge
-- (`checkFn = sem`) and coverage-declaredness at any W3d state through the shadow. Each
-- `W3dJobCoverage` clause is then a contrapositive of the bridge fed through the
-- collapse (`cands_complete_uncovered`, `negCands_complete`, `uposCands_complete`,
-- `mem_edgeHolders`), assembled into **`w3dJobCoverage_enumJob`**: the enumerated job
-- for a declared derived key satisfies all four clauses. Standard axioms only:
#print axioms checkFn_eq_coveredFn_of_no_extra
#print axioms w3d_leg_context
#print axioms w3dJobCoverage_enumJob

-- **W3d-1c piece B TAIL — the enumerated-cascade restatement (GraphIndex/CascadeEnum
-- .lean, 2026-07-12).** `enumJobs` builds the canonical per-key cascade job list off
-- the state; `enumJobs_valid`/`_cover`/`_scope`/`_covg` discharge the four constructor
-- hypotheses of `ReachedByW3dC.cascade` (validity via `w3cJobValid_enumJob` +
-- `reachedByW3d_Rnode_source_name_ne_star`, coverage via `w3dJobCoverage_enumJob`).
-- `ReachedByW3dE` is the FULLY-OPERATIONAL scheduler closure (cascade legs run
-- `enumJobs`, no coverage hypotheses); `reachedByW3dE_toC` projects it to
-- `ReachedByW3dC`. The payoff: **`graph_correct_w3dE`** (`check = sem`) and
-- **`reachedByW3dE_inv`** (the full 8-clause `Inv`) hold UNCONDITIONALLY over the
-- operational chain — `W3dJobCoverage` is a theorem, not a hypothesis. Standard axioms
-- only:
#print axioms reachedByW3d_Rnode_source_name_ne_star
#print axioms w3cJobValid_enumJob
#print axioms reachedByW3dE_toC
#print axioms graph_correct_w3dE
#print axioms reachedByW3dE_inv

-- **W3d-2 opening — the ROUTED leaf dispatch + the two-round scheduler (GraphIndex/
-- CascadeStrata.lean, 2026-07-12c).** The W3d-2 model extension: `graphRecR` reads
-- every operand leaf through the graph's own `check`, routing an untainted key to
-- `probeNonDerived` (`leaf_check` -> `widx._check_internal`, below the public
-- leaf-name fence -- `BL-2`) and a derived key to `probeDerived`
-- (`derived_check` -> `widx._check_derived`; `derived_stars` = residue stars pointwise)
-- -- `src/zanzibar/graphindex/processor.py::_EvalContext` and `::DeltaProcessor.member_check`.
-- Conservativity: on computed-only defs with
-- untainted operands (the W3d-1 `hLU` fragment) the routed read IS the W3d read
-- (`checkFnR_eq_checkFn`), and the routed diffing pass / logged batch collapse to
-- their W3d counterparts (`reconcileStarsKeyDR_eq`, `reconcileJobsLR_eq`) -- W3d-1 is
-- the single-stratum image of the routed scheduler. `checkFnR_evalEq`: the routed
-- read consults exactly the `EvalEq` core (schema/edges/nodes/residue). `runCascade2`
-- models `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade` at
-- `rounds = len(self.compiled.strata) = 2` (per-round frontier cursor,
-- round 2 on round 1's emissions, final leftover reject); `ReachedByW3d2` is the
-- two-stratum interleaved closure (C-style job batches, two-sided per-round
-- coverage); `reachedByW3d2_schema` anchors the routed dispatch. Attack-first
-- (2026-07-12c `#eval`): fully-drained `check = sem` SURVIVED cross-stratum union /
-- exclusion / stars / userset-upos under both within-round orders and sync/async
-- batching; mid-drain staleness is real (read theorem stays fully-drained-scoped).
-- Standard axioms only:
#print axioms checkFnR_eq_checkFn
#print axioms checkFnR_evalEq
#print axioms reconcileStarsKeyDR_eq
#print axioms reconcileJobsLR_eq
#print axioms reachedByW3d2_schema

-- **W3d-2 structural layer + T5 at two strata (GraphIndex/CascadeStrata.lean,
-- 2026-07-12d).** The W3d-1a scheduler layer re-earned over the ROUTED two-round
-- scheduler: `reconcileJobsLR_outbox_sound` (every row original or a pass emission
-- at a job's derived key, id above the pre-batch frontier), routed edge soundness
-- (`reconcileJobsLR_edge_sound`), R-node terminality over the two-round closure
-- (`reachedByW3d2_Rnode_not_source` + the batch-transported, round-stackable
-- `reconcileJobsLR_Rnode_not_source`), and the cursor arithmetic
-- (`outbox_le_frontierMax`: a round's read is exhaustive). **T5 at two strata**:
-- `runCascade2_no_abort` -- under `hLU2` (every computed operand of a derived def
-- untainted OR a derived key with all-untainted operands; the `len(strata) == 2`
-- condition stated dependency-wise, strictly wider than W3d-1's `hLU` by
-- `hLU2_of_hLU`) the leftover check always passes: round-2 rows above the round-2
-- cursor are jobs2 emissions at derived R-nodes whose pred no derived def may read
-- (a reader would force the emitting key's operands all-untainted, contradicting
-- `hscope2`'s round-1 dirtying operand). `cascade2_drains`: the two-round watermark
-- advance is justified, never asserted. Attack-first (2026-07-12d `#eval`): on the
-- 3-stratum schema `a := b ∨ y, b := c ∨ x, c := x ∖ y` `hLU2` is FALSE and the
-- reject FIRES (round-2 emission at `b` maps to key `a`); on the 2-stratum
-- truncation `hLU2` TRUE / W3d-1 `hLU` FALSE, accept, fully-drained `check = sem`.
-- Standard axioms only:
#print axioms reconcileJobsLR_outbox_sound
#print axioms reconcileJobsLR_edge_sound
#print axioms reachedByW3d2_Rnode_not_source
#print axioms hLU2_of_hLU
#print axioms runCascade2_no_abort
#print axioms cascade2_drains

-- **W3d-2 per-stratum operand-read inertness (GraphIndex/CascadeStrata.lean,
-- 2026-07-12d, same session).** A routed pass at key `(dt, R, on)` writes the
-- residue only at its own R-node under `R` and touches edges only AT that terminal
-- R-node, so every read anchored at any OTHER key is constant across the pass:
-- the untainted <=4-probe read (`graphRec_reconcileStarsKeyDR_inert`), the derived
-- edge+residue read (`probeDerived_reconcileStarsKeyDR_other` -- node inequality
-- from key inequality via `objNode` injectivity), hence the routed leaf read
-- (`check_reconcileStarsKeyDR_other`, both strata in one statement) and the routed
-- compiled guard of every other key (`checkFnR_reconcileStarsKeyDR_other`, via
-- `evalE_computedOnly`). Mirrors of the W3d-1b `ReconcileDiff.lean` layer with
-- routed guards (reach inertness/preservation both directions off the R-node,
-- endpoint closure, R-node terminality along the fold, residue-other). This is the
-- model-level reason a round settles keys in ANY order, and the base fact for the
-- stratum-staged settledness transport (next). Standard axioms only:
#print axioms reconcileStarsKeyDR_residue_other
#print axioms graphRec_reconcileStarsKeyDR_inert
#print axioms probeDerived_reconcileStarsKeyDR_other
#print axioms check_reconcileStarsKeyDR_other
#print axioms checkFnR_reconcileStarsKeyDR_other

-- **W3d-2 stratum-staged shadow + the routed read bridge
-- (GraphIndex/CascadeStrataSettle.lean, 2026-07-12e).** The two-round chain's
-- structural facts (endpoint closure, non-BARE/plain edge targets, bare R-node
-- in-edge sources, the reach collapse at derived R-nodes) and the
-- untainted-core shadow at EVERY `ReachedByW3d2` state (`reachedByW3d2_shadow`,
-- transported through routed logged batches -- `untaintedShadow_reconcileJobsLR`
-- gives it at every MID-ROUND prefix state too). On top:
-- `probeDerived_eq_sem_settled` (the settled-key derived read, factored out of
-- `graph_correct_w3d`'s derived branch as a pure per-key lemma) and
-- **`checkFnR_eq_sem_settled`** -- the stratum-staged read bridge: the ROUTED
-- compiled guard of a derived def equals `sem` at any shadowed state whose derived
-- operand keys (same object) are `SettledKey ∧ CompleteKey` and reach-collapsed;
-- untainted leaves read through the shadow (W2), derived leaves read
-- `probeDerived` at the settled operand key, `evalE` computes one `sem` step,
-- fuel stability closes. Attack-first (2026-07-12e `#eval`, scratch deleted): the
-- W3d-1-shaped invariant "dirty ∨ settled" is REFUTED at W3d-2 post-write states
-- (on `c := x ∖ y, b := c ∨ z`, `write y` dirties only `(doc, c, 1)` while `b` is
-- stale -- a write row can never reach the stratum-1 R-node, whose in-edge sources
-- are bare and in-edge-free), so the W3d-2 settledness invariant must carry the
-- third disjunct "some derived operand key dirty"; the bridge SURVIVED
-- (post-round-1: `checkFnR = sem` while the stored representation is still stale;
-- pre-round-1 the settledness hypothesis is load-bearing, `checkFnR ≠ sem`).
-- Standard axioms only:
#print axioms reachedByW3d2_edgesClosed
#print axioms reachedByW3d2_edge_target_ne_bare
#print axioms reachedByW3d2_reach_collapse_root
#print axioms reachedByW3d2_shadow
#print axioms probeDerived_eq_sem_settled
#print axioms checkFnR_eq_sem_settled

-- **W3d-2 settledness transports (GraphIndex/CascadeStrataSettle.lean, 2026-07-12e,
-- same session).** The per-ROUND transport layer for the stratum-staged settledness
-- induction: routed other-key fixity (`applyLoggedR_other_key_fixed` /
-- `reconcileJobsLR_other_key_fixed` -- a routed logged batch touches no residue row
-- and no in-edge at any untargeted concrete key) with the batch-level
-- `SettledKey`/`CompleteKey` transports (`settledKey_jobsLR_untargeted` /
-- `completeKey_jobsLR_untargeted`); the STRATUM FENCE `round2_key_reads_derived`
-- (a key in round-2 scope reads a derived operand -- the (A)-half of the no-abort
-- analysis factored out: round 2 never targets a stratum-1 key, so round-1
-- settlements survive round 2); and the WRITE-LEG layer at both strata:
-- `writeLeg_probeDerived_stable` (the derived read is write-inert: residue fixed,
-- reach into the R-node single-edge on both sides with the in-edge set fixed by
-- I5), `writeLeg_checkFnR_stable` (the routed guard of an unmapped key is stable --
-- untainted leaves by fan-out completeness, derived leaves by the above),
-- `writeLeg_sem_stable_sh` (stratum-1 `sem` stability, chain-agnostic restatement
-- consumable at W3d-2 states), `settledKey_writeLeg_sem`/`completeKey_writeLeg_sem`
-- (representation transports given `sem` stability, stratum-generic), and
-- **`writeLeg_sem_stable2`** -- at a derived-reading key unmapped both directly and
-- through every derived operand key (the attack-confirmed third disjunct), `sem`
-- is unchanged: the stratum-staged bridge at both ends of the leg (operand
-- settledness transported by the stratum-1 half), the routed guard stable in the
-- middle, store-irrelevance joining. Standard axioms only:
#print axioms reconcileJobsLR_other_key_fixed
#print axioms settledKey_jobsLR_untargeted
#print axioms completeKey_jobsLR_untargeted
#print axioms round2_key_reads_derived
#print axioms writeLeg_checkFnR_stable
#print axioms writeLeg_sem_stable_sh
#print axioms writeLeg_sem_stable2

-- **W3d-2 invariant groundwork + the coverage chain
-- (GraphIndex/CascadeStrataSettle.lean, 2026-07-12e, same session).** Every job of
-- a routed logged batch EMITS a persistent frontier row
-- (`reconcileJobsLR_emits`, the introduction dual of outbox soundness), so a
-- round-1 pass at a stratum-1 key provably RE-DIRTIES its stratum-2 readers for
-- round 2 (**`round1_emission_dirties`** -- the hinge of the stratum-staged case
-- analysis: a stale round-1 recompute of a stratum-2 key is re-settled in round 2
-- BECAUSE the operand pass's emission maps back to it, 12c finding (b) as a
-- theorem). Edge discipline is batch-stable (`reconcileJobsLR_target_ne_bare` /
-- `_source_bare`), giving the reach collapse at every MID-BATCH prefix state
-- (`reconcileJobsLR_reach_collapse`) -- where the coming re-settlement lemma reads
-- its guards. **`ReachedByW3d2C`**: the two-round coverage chain (per-round
-- `W3dJobCoverage`; round 2 relative to the MID state) with the projection
-- `reachedByW3d2C_toW3d2`. Standard axioms only:
#print axioms reconcileJobsLR_emits
#print axioms round1_emission_dirties
#print axioms reconcileJobsLR_reach_collapse
#print axioms reachedByW3d2C_toW3d2

-- **W3d-2 ENDGAME — the two-round targeted re-settlement, the stratum-staged
-- invariant, and `graph_correct_w3d2` (GraphIndex/CascadeStrataResettle.lean,
-- Equiv.lean, 2026-07-12f).** The ROUTED per-key edge characterisation
-- (`reconcileStarsKeyDR_edge_char` -- guard fold-invariance now rests on
-- NO-SELF-REFERENCE under `hLU2`, `computedRefs_ne_self`: the pass's edge edits at
-- its own R-node are invisible to every leaf its guard consults, whatever the
-- leaf's stratum); the routed batch edge origin with the stratum-staged bridge at
-- every prefix state (`reconcileJobsLR_key_edge_sem`, operand settledness threaded
-- stepwise); the batch-level re-settlement `settledComplete_jobsLR_targeted`
-- (per-round instantiable: coverage baseline = batch start); the two-round
-- assembly **`settledComplete_cascade2_targeted`** (Case A: last targeting job in
-- round 2, operands re-settled/transported AT MID, coverage baseline MID; Case B:
-- round-1-only targeting forces untargeted operands -- a round-1 operand pass's
-- emission would re-dirty the key for round 2 and `hcover2` would produce a
-- round-2 targeting job); `sem_nil_derived_false2` (both strata over the empty
-- store, via the bridge at the empty chain state); the THREE-disjunct invariant
-- **`reachedByW3d2C_settled`** (dirty ∨ some-derived-operand-key-dirty ∨
-- settled+complete -- the 12e attack-shaped form -- at EVERY W3d-2 coverage-chain
-- state); no-ghost-star-coverage at ANY stratum (`graphRec_star_declared`, the
-- factored linchpin core, fed by the drained-state ROUTED bridge); and T2b
-- **`graph_correct_w3d2`**: `check = sem` at every fully-drained state of the
-- TWO-STRATUM scheduler chain, with T3/T6 corollaries. Standard axioms only:
#print axioms computedRefs_ne_self
#print axioms reconcileStarsKeyDR_edge_char
#print axioms reconcileJobsLR_key_edge_sem
#print axioms settledComplete_jobsLR_targeted
#print axioms settledComplete_cascade2_targeted
#print axioms sem_nil_derived_false2
#print axioms reachedByW3d2C_settled
#print axioms graphRec_star_declared
#print axioms graph_correct_w3d2
#print axioms backend_equivalence_w3d2
#print axioms exclusion_effective_w3d2
#print axioms no_ghost_grant_w3d2

-- W3d-2 E-chain tail (in progress): the coverage-discharge core over the two-round
-- chain. The DERIVED-leaf concrete decomposition (`probeDerived_concrete_off_named`)
-- + the residue-named candidates (finding (c)); the routed reads-as-star lemma
-- (`checkFnR_eq_star_of_not_enum`); `enumJob2`'s W3dJobCoverage from the routed leg
-- context (`w3dJobCoverage_enumJob2`); the routed leg context itself
-- (`checkFnR_star_declared` / `w3d2_leg_context`); and the state-level combining
-- lemma (`w3dJobCoverage_enumJob2_state`) — coverage over any ReachedByW3d2 state
-- given only operand settledness. Standard axioms only:
#print axioms probeDerived_concrete_off_named
#print axioms checkFnR_eq_star_of_not_enum
#print axioms w3dJobCoverage_enumJob2
#print axioms checkFnR_star_declared
#print axioms w3d2_leg_context
#print axioms w3dJobCoverage_enumJob2_state

-- W3d-2 E-chain tail CLOSED — the closure ASSEMBLY (GraphIndex/CascadeStrataAssemble
-- .lean). Attack-first (2026-07-12h, scratch deleted): the ROADMAP's round-1
-- discharge ("round-1 keys are stratum-1") is REFUTED — a write to a DIRECT
-- untainted leaf of a stratum-2 def dirties the stratum-2 key at the watermark, and
-- the state-derived enumeration at leg start is NOT coverage-complete there; hence
-- `ReachedByW3d2C` carries CONDITIONAL coverage (`W3dJobOpsSettled`), discharged
-- from state per round. `ReachedByW3d2E`: the fully-operational two-round scheduler
-- chain (cascade legs run the state-derived `enumJobs2R1`/`enumJobs2R2`, NO
-- chain-side hypotheses); `reachedByW3d2E_toC` projects onto the coverage chain
-- (validity via the residue star-freeness invariant + R-node source discipline;
-- round-1 coverage via `w3dJobCoverage_enumJob2_state`, round-2 via the routed leg
-- context at the transported MID state). **`graph_correct_w3d2E`**: `check = sem`
-- at every fully-drained state of the operational two-stratum chain. Standard
-- axioms only:
#print axioms reachedByW3d2_residueStarFree
#print axioms w3cJobValid_enumJob2
#print axioms reachedByW3d2E_toC
#print axioms graph_correct_w3d2E
-- W4 full-scope restatement (FullScope.lean): the operational closure by name
-- (`ReachedBy := ReachedByW3d2E`), the admission/fragment hypothesis split
-- (`GraphAccepts` / `W4Fragment`), the FINAL unsuffixed T2b/T3/T6a/T6b, the W2
-- subsumption lemmas, and the non-vacuity witnesses (both bundles inhabited by a
-- concrete compiled boolean schema + store). Standard axioms only:
#print axioms w4_within_scope
#print axioms graph_correct
-- The PUBLIC read (`BL-2` fence, 2026-08-28): `graph_correct` is stated over
-- `GraphModel.check` = `_check_internal`, BELOW the fence; `graph_correct_public` is
-- stated over `GraphModel.checkPublic` = the public `WildcardIndex.check`, and is the
-- one to read as "the graph index computes the spec". Audited for the same reason the
-- others are -- a `: True := trivial` restatement would report no axioms.
#print axioms graph_correct_public
#print axioms backend_equivalence
#print axioms exclusion_effective
#print axioms no_ghost_grant
#print axioms drained_of_untainted
#print axioms w4Fragment_of_computedOnly
#print axioms w4Fragment_of_untainted
#print axioms W4Witness.accepts
#print axioms W4Witness.fragment
#print axioms W4Witness.within_scope
-- `TK68` (2026-09-13e): `GraphAdmission.usWild`, the SUBJECT-wildcard twin of `objWild`
-- -- Python refuses a wildcard userset over a derived relation
-- (`src/zanzibar/schema/boolean.py::_build_plan_tree:1881-1886` for a literal `[T:*#p]`;
-- `::_reject_object_wildcard_scope:1484-1492` for a star-tupleset through-shape) and the
-- Lean admission bundle did not, so it was strictly WEAKER than the shipped compiler.
-- The four below are the field's evidence, and they are audited for the reason the
-- header gives: a new admission field that is a TAUTOLOGY would build, discharge `by
-- decide` at all seven construction sites, and mirror nothing. `sxUsWild_usWild_false`
-- is the negative half, `sxUsPlain_usWild` the one-bit control that attributes it to the
-- `wildcard` flag (Python's own branch), and `sxUsWild_other_admission_fields_hold` the
-- independence half. `noBridgedDerived` turns the decidable FIELD into the ∀-over-strings
-- CARRY that `P6` step 3b threads (`UsStarWrite.lean::NoBridgedDerived`, whose docstring
-- carries the type-index trap making the general predicate-string claim unsaveable).
-- Standard axioms only:
#print axioms GraphAdmission.noBridgedDerived
#print axioms W4Witness.sxUsWild_usWild_false
#print axioms W4Witness.sxUsPlain_usWild
#print axioms W4Witness.sxUsWild_r_is_derived_and_bridged
#print axioms W4Witness.sxUsWild_other_admission_fields_hold
-- ★ The SHARP half of the same argument, and the one that makes the field non-trivial
-- where the HEADLINES stand. `W4Fragment.wsBare` forces every literal wildcard shape
-- BARE, which makes disjunct (a) of `isSubjectWildcardUserset` identically false on the
-- whole W4 fragment -- so the `SxUsWild` pair above (a non-bare wildcard restriction)
-- shows independence from the other ADMISSION fields but NOT from the fragment.
-- `sxThruDerived_wsBare_holds_but_usWild_fails` closes that: `wsBare` HOLDS at
-- `SxThruDerived` and `usWild` fails anyway, via the star-tupleset THROUGH-shape
-- (disjunct (b), purely schematic, untouched by `wsBare` or by store-indexed
-- `ttuStarFree`). `sxThruPlain_usWild` is the one-axis control -- dropping `but not
-- banned` re-admits the schema -- and `sx_noBridgedDerived_applies` is the behavioural
-- arm on the CARRY, routed through the bundle rather than through `decide`, so a broken
-- bridge reddens a claim and not just a proof. Standard axioms only:
#print axioms W4Witness.sxThruDerived_wsBare_holds_but_usWild_fails
#print axioms W4Witness.sxThruPlain_usWild
#print axioms W4Witness.sxThru_shape_present_in_both
#print axioms W4Witness.sxThru_literal_disjunct_is_false
#print axioms W4Witness.sxThruDerived_other_admission_fields_hold
#print axioms W4Witness.sx_noBridgedDerived_applies
-- (!) THE SWEEP CHANGED THE DELIVERABLE, and these four are what it added. On the first
-- run the two mutations that matter most -- re-ranging `usWild` over `S.objectWildcards`
-- (a plausible copy-paste slip from the field beside it) and over `[]` (vacuous on EVERY
-- schema) -- reddened `GraphAdmission.noBridgedDerived` and NOTHING else: a broken PROOF,
-- not a broken claim, which is `P6` step 3a's lesson recurring. The cause was structural:
-- every pin above RE-SPELLS the predicate, so none of them observes the FIELD, and a
-- mutation of the field could not move them by construction. These four claim something
-- about `GraphAdmission` itself -- it REFUSES the two schemas Python refuses and ACCEPTS
-- their one-bit-away controls -- so a tautological field makes the refusals FALSE rather
-- than merely unproved. The `_admitted` pair is also the sharpest non-vacuity statement
-- here: the bundle is inhabited one `wildcard` flag / one boolean operator away from each
-- refusal, so neither can be dismissed as the bundle rejecting the neighbourhood.
-- Standard axioms only:
#print axioms W4Witness.sxUsWild_not_admitted
#print axioms W4Witness.sxThruDerived_not_admitted
#print axioms W4Witness.sxUsPlain_admitted
#print axioms W4Witness.sxThruPlain_admitted
-- The UNION-ROOTED non-vacuity witness (FullScope.lean, 2026-07-17): the exact
-- scope Legs 1-2 widened — a union-rooted derived def (`approver := viewer or
-- admin`) over a boolean `viewer`, both bundles inhabited. Standard axioms only:
#print axioms W4WitnessUnion.accepts
#print axioms W4WitnessUnion.fragment
#print axioms W4WitnessUnion.within_scope
-- W4 T2a groundwork (GraphIndex/CascadeStrataInv.lean): the three fragment-free
-- Inv layers ported to the TWO-ROUND chains — StructInv / edge-free I6 residue
-- hygiene / row-key declaredness, each at every ReachedByW3d2 / W3d2C / W3d2E
-- state; the E-chain versions are HYPOTHESIS-FREE (enumerated jobs carry their
-- key facts by construction). Standard axioms only:
#print axioms reachedByW3d2_structInv
#print axioms reachedByW3d2E_structInv
#print axioms reachedByW3d2_residueHygienic
#print axioms reachedByW3d2E_residueHygienic
#print axioms reachedByW3d2_residueDeclared
#print axioms reachedByW3d2E_residueDeclared
-- W4 T2a pass-local I6 (CascadeStrataInv.lean): the routed pass's own row is
-- edge-consistent with its own audit — no settled verdicts needed, so it holds
-- at re-dirtied (stale) keys too; the E-chain discharges the candidate
-- discipline by construction (enumJob2_negCands_subset). Standard axioms only:
#print axioms reconcileStarsKeyDR_row_edge_consistent
#print axioms enumJob2_negCands_subset
-- W4 T2a ASSEMBLY (GraphIndex/CascadeStrataEdge.lean): the edge-referencing I6
-- clauses over the OPERATIONAL two-round chain, assembled from the pass-local core
-- WITHOUT settled verdicts (the W3d-1 coverage route is unavailable at re-dirtied
-- round-1 stratum-2 keys, 12h). `EdgeHyg1` (the direct-edge form) is preserved by a
-- routed logged pass (`edgeHyg1_applyLoggedR`: pass-local at the job's key,
-- other-key fixedness elsewhere), hence by a batch of ENUMERATED jobs
-- (`edgeHyg1_reconcileJobsLR`, the candidate discipline from
-- `enumJobs2At_negCands_subset`) and a whole `runCascade2`
-- (`edgeHyg1_runCascade2`); write legs transport it via `writeLeg_derived_inedges_eq`
-- — so `reachedByW3d2E_edgeHyg1` holds at every operational state.
-- `reachedByW3d2E_edgeHygienic` lifts it to the `Inv` clauses' ¬NReaches form via
-- the reach collapse, and **`reachedByW3d2E_inv`** is the full 8-clause `Inv` at
-- every state. **`graph_reached_inv`** (FullScope.lean) is the final T2a restatement
-- over `ReachedBy` with the provenance-split bundles. ★ `P5` (2026-09-23): the whole
-- chain runs on the Direct-arm `_d` fragment (write/remove legs via
-- `writeLeg_derived_inedges_eq_d` / `removeLeg_derived_inedges_eq_d`, whose node-inequality
-- premise is `objNode_ne_derived_of_untainted`), so `graph_reached_inv` takes only
-- `GraphAdmission` + `W4Fragment`. Standard axioms only:
#print axioms objNode_ne_derived_of_untainted
#print axioms edgeHyg1_applyLoggedR
#print axioms edgeHyg1_reconcileJobsLR
#print axioms edgeHyg1_runCascade2
#print axioms reachedByW3d2E_edgeHyg1
#print axioms reachedByW3d2E_edgeHygienic
#print axioms reachedByW3d2E_inv
#print axioms graph_reached_inv
-- Phase 6 — the executable graph-model driver (GraphIndex/Exec.lean): the zcli
-- graph mode is a fold of the CHAIN'S OWN constructors, and that is a theorem.
-- `foldAdmitsB_iff` (the runtime admission check decides `FoldAdmits`),
-- `graphRun_reached` (every driver output is a `ReachedBy` state),
-- `graphRun_store` (the chain store is the input writes), `drainedB_iff` (the
-- runtime drain gate decides `Drained`), and the capstone
-- `graphRun_check_eq_sem` (under the W4 bundles, every verdict the CLI prints
-- for an in-scope query IS `sem` — `graph_correct` applied to the driver, no
-- analogy). Standard axioms only:
#print axioms foldAdmitsB_iff
#print axioms graphRun_reached
#print axioms graphRun_store
#print axioms drainedB_iff
#print axioms graphRun_check_eq_sem
-- ...and its vector form over the query list, which is the definition `Cli.lean`
-- calls (`graphModeAnswers`). Audited separately because the pin it carries is what
-- keeps the driver and the capstone describing the SAME read (2026-08-28c).
#print axioms graphModeAnswers_eq_sem
-- Exec-driver remove hardening (GraphIndex/Exec.lean): the op-stream driver
-- exercises the completed Lean remove leg end-to-end. The remove constructor's
-- store-discipline guard is DECIDED at runtime by Bool mirrors, each pinned to
-- its `Prop` by an iff (`storeValidRulesB_iff` / `bareStarStoreB_iff` /
-- `ttuStarFreeB_iff` / `noStoreSubjectRB_iff` / `noTtuTargetB_iff` / `htermB_iff`),
-- bundled into `removeGateB_gate`; the honesty theorems `graphRunOps_reached`
-- (every op-driver output — remove ops included — is a `ReachedBy` state),
-- `graphRunOps_store` (the chain store is the op stream's accepted fold), and the
-- capstone `graphRunOps_check_eq_sem` (under the W4 bundles every printed verdict
-- IS `sem`) extend the add-only trio to the widened stream. Standard axioms only:
#print axioms storeValidRulesB_iff
#print axioms bareStarStoreB_iff
#print axioms ttuStarFreeB_iff
#print axioms noStoreSubjectRB_iff
#print axioms noTtuTargetB_iff
#print axioms htermB_iff
#print axioms removeGateB_gate
#print axioms graphRunOps_reached
#print axioms graphRunOps_store
#print axioms graphRunOps_check_eq_sem
-- ★ 2026-09-06 — T3 `backend_equivalence` at a DRIVER-BUILT state: `graphRunOps` on the
-- `W4WitnessDirect` pair yields a concrete `σ` (reached + drained by the run itself) at
-- which the set-engine model's answer equals the graph's public answer, and that answer
-- is a GRANT. The first executable instance of the headline theorem; see
-- `W4WitnessDirect.equivalence_applies` for why none existed before. Standard axioms only:
#print axioms graphRunOps_directArm_backend_equivalence
-- #1 Leaf widening (Direct arm) leg 4 — the base-equation WALL discharged
-- (GraphIndex/RestrictBase.lean, 2026-07-19). The WIDENED base `hag` equations:
-- on an admitted rule-routed base over a `StoreValidRulesD` store — stored BARE
-- Direct-arm tuples on DERIVED keys now admitted — the untainted operand read
-- equals `sem`, with NO `ComputedOnly` hypothesis. Route: restrict the STORE to
-- its untainted-key tuples; a derived-key tuple's rewrite closure is the seed
-- alone (`rewriteClosure_derived_eq_seed`, match keys are untainted), so the
-- graph transport drops only dead-end seed edges — never a path source under
-- `hterm`'s `NoTtuTarget`/`NoStoreSubjectR` (`probeNonDerived_untaintedFilter`;
-- attack-first: FALSE without `NoStoreSubjectR`, the leg-3 userset-over-derived
-- kill reproduced at lemma level) — and `sem` is store-filter-invariant on
-- untainted reads (`sem_untaintedFilter`, via the untainted schema restriction +
-- T0a fuel stability; attack-first: needs NO terminality hypothesis, and a
-- derived query genuinely diverges, so the untainted scope is load-bearing).
-- The audited W3a/W3c statements `graphRec_base_eq`/`_bs` are UNCHANGED — they
-- now delegate to the hypothesis-factored cores `graphRec_base_eq_unt`/`_bs_unt`.
-- Standard axioms only:
#print axioms rewriteClosure_derived_eq_seed
#print axioms probeNonDerived_untaintedFilter
#print axioms sem_untaintedFilter
#print axioms storeDeclared_of_validRulesD
#print axioms graphRec_base_eq_d
#print axioms graphRec_base_eq_bs_d

-- #1 Leaf widening (Direct arm) leg 5 sub-step 1 — the leaf-widened READ bridge
-- (GraphIndex/ReconcileCorrect.lean + ReconcileComplete.lean, 2026-07-19). The
-- `ComputedOrDirect` + `DirectArmsBare` analogs of the `checkFn = sem` read
-- spine, routing the operand read through `graphRec_base_eq_d`: on a derived key
-- whose def is a boolean tree of `computed` refs and BARE `Direct` arms, the
-- compiled `check_fn` coincides with one `sem` step (`checkFn_eq_semStep_cd`, via
-- `evalE_computedOrDirect` — bare arms are `rec`/query-independent, so no extra
-- agreement at the arm), and hence equals `sem` on a W3a-admitted state for a
-- CONCRETE bare subject (`checkFn_eq_sem_of_base_d`/`checkFn_eq_sem_d`, over
-- `StoreValidRulesD` + the `hterm` bundle). Scope: the read half only — the
-- write-half derived-edge soundness/completeness (`graph_correct_w3a`) does NOT
-- widen (attack-first: a stored bare Direct-arm seed on a BANNED subject leaves a
-- reach-true edge in the raw reconcile state where `sem = false`; retraction only
-- runs in the W3d diffing pass, so the widening must thread through the W3d2
-- DRAINED state — see optional-widening-2026-07.md Target #1 RESUME). Standard
-- axioms only:
#print axioms checkFn_eq_semStep_cd
#print axioms checkFn_eq_sem_of_base_d
#print axioms checkFn_eq_sem_d

-- #1 Leaf widening (Direct arm) leg 5 sub-step 1 cont. — the STAR-RELAXED + ROUTED
-- read spine (GraphIndex/ReconcileComplete.lean + CascadeStrataSettle.lean,
-- 2026-07-19). The `_bs_d` variants (`checkFn_eq_sem_of_base_bs_d`/`checkFn_eq_sem_bs_d`)
-- are the `BareStarStore`+`TtuStarFree` star-relaxed analogs of the concrete-subject
-- `_d` bridges, routing the untainted operand read through `graphRec_base_eq_bs_d`
-- (leg 4) + `checkFn_eq_semStep_cd`; the W3c/W3d star-relaxed read-half consumers of
-- `graphRec_base_eq_bs`/`checkFn_eq_sem_bs` migrate onto these under `StoreValidRulesD`.
-- `checkFnR_eq_semStep_cd` is the ROUTED (`graphRecR`) `cd` step bridge (via
-- `evalE_computedOrDirect`), the foundation for the W3d2 settled read bridge. Read half
-- only — same write-half wall as leg 5a (retraction lives in the W3d diffing pass).
-- Standard axioms only:
#print axioms checkFn_eq_sem_of_base_bs_d
#print axioms checkFn_eq_sem_bs_d
#print axioms checkFnR_eq_semStep_cd

-- #1 Leaf widening (Direct arm) leg 5 sub-step 2 — the coveredFn star/concrete SPLIT
-- (GraphIndex/ReconcileStars.lean + CascadeEnum.lean + CascadeStrataEnum.lean,
-- 2026-07-19). ATTACK-FIRST (`#eval` KILL, house rule 2): the naive widening of
-- `checkFn_eq_coveredFn_of_no_extra` under `ComputedOrDirect`/`DirectArmsBare` is
-- FALSE — a bare subject with its OWN concrete `[user]` grant reads the `Direct` arm
-- `true` where its shape-star reads `false` (schema `approver := excl (direct [user])
-- banned`, store `{(alice,approver,doc)}`: `checkFn alice = true ≠ coveredFn * =
-- false`). The FIX (probe-confirmed both ways): gate the split on `NoConcDirect` —
-- the subject has NO concrete Direct-arm grant — under which `directLeaf` at the
-- subject reduces to the SAME `[user:*]`-coverage read as at the star
-- (`directLeaf_star_of_noConc`), so `evalE_star_of_noConc` transports the tree.
-- `checkFn_eq_coveredFn_of_no_extra_cd` (unrouted, `CascadeEnum`) +
-- `checkFnR_eq_star_of_not_enum_cd` (routed, `CascadeStrataEnum`) are the split at the
-- W3d-1/W3d-2 coverage sites; the concrete-grant subjects are exactly those the
-- coverage enumeration must enumerate explicitly (sub-step 2's second half, not landed
-- this leg). Standard axioms only:
#print axioms directLeaf_star_of_noConc
#print axioms evalE_star_of_noConc
#print axioms checkFn_eq_coveredFn_of_no_extra_cd
#print axioms checkFnR_eq_star_of_not_enum_cd

-- #1 Leaf widening (Direct arm) leg 5 FINAL SLICE — the ENUM half + the read-bridge `_d`
-- clones (GraphIndex/ReconcileStarsComplete.lean + CascadeStrataSettle.lean +
-- CascadeStrataEnum.lean, 2026-07-19). ATTACK-FIRST (`#eval`, house rule 2 — NO KILL): a
-- stored BARE Direct-arm subject lives in the FIXED store `T` (`grantsOf T rs dt on R`),
-- NOT in any mutating operand residue, so — unlike the 12h kill (a fresh grant appearing
-- only in a dirty operand's FUTURE residue) — it is enumerable at EVERY cascade state
-- directly from `T`; the `NoConcDirect`-failing subject IS its own grant's subject, hence
-- in `storedDirectSubjects`. **`coveredFn_declared_d`** — the linchpin no-ghost-coverage
-- widened to `StoreValidRulesD` + a `ComputedOrDirect`/`DirectArmsBare` def: a true COMPUTED
-- leaf traces to a wildcard-flagged restriction (seed classification takes the
-- `StoreValidRulesD` disjunction, `exprDirects`∨`exprDirectsAll`), a true `Direct` arm at the
-- star subject is a stored bare-STAR grant whose STAR-only-matches-wildcard restriction is a
-- declared shape (`directArm_star_declared`). **`checkFnR_eq_sem_settled_d`** — the routed
-- stratum-staged read bridge over a Direct-arm def (`checkFnR_eq_semStep_cd` for the arm;
-- `graphRec_base_eq_bs_d`/`coveredFn_declared_d`/`checkFn_eq_sem_bs_d` for the operands, still
-- `ComputedOnly`). **`checkFnR_star_declared_d`** — routed no-ghost-coverage (untainted leaf via
-- `graphRec_star_declared_d`, derived leaf via the settled `stars` row, `Direct` arm via
-- `directArm_star_declared`). **`w3dJobCoverage_enumJob2D`** — the coverage of the widened job
-- `enumJob2D` (base = `enum2Base` ∪ `storedDirectSubjects`): a `NoConcDirect` subject reads as
-- its star (`checkFnR_eq_star_of_not_baseD` via `evalE_star_bareArms`, both subject kinds), the
-- concrete-grant subjects are enumerated directly; **`w3d2_leg_context_d`** packages the routed
-- bridge + declaredness. All hypothesis-factored (take the shadow `h0`/`hsh` as inputs) so they
-- need NO `_d` chain — the state-level `_d` clones (`w3c_row_char`/`graph_correct_w3d2`, which
-- DERIVE the shadow from `reachedByW3c_master`/`reachedByW3d2_shadow`, both gated on `ComputedOnly`
-- + `StoreValidRules`) await the `_d` chain/master/shadow (sub-step 3). Standard axioms only:
#print axioms coveredFn_declared_d
#print axioms checkFnR_star_declared_d
#print axioms w3dJobCoverage_enumJob2D

-- ============================================================================
-- ★ HONESTY ANNOTATION (zero-trust review ZT-P3-2, 2026-07-26) — the TWO audit
-- lines immediately below are RETAINED BUT VACUOUS AS WRITTEN. They are green,
-- they carry standard axioms only, and they count toward the headline audit
-- total — but nothing in the live proof can discharge them, so they are a
-- POLICY count, not a COVERAGE count. Read the total accordingly.
--
-- WHY. Both `checkFnR_eq_sem_settled_d` (CascadeStrataSettle.lean) and
-- `w3d2_leg_context_d` (CascadeStrataEnum.lean) are hypothesis-factored over the
-- PAIR
--     h0  : ReachedByRulesAdmitted σ0 S T        -- σ0 rebuilt over the FULL store
--     hsh : UntaintedShadow S σ σ0               -- and σ0 ⊆ the drained σ
-- and that pair is UNSATISFIABLE at exactly the states the Direct-arm leg
-- targets. The 2026-07-20b attack-first `#eval` (PROOF_STATUS.md:308, house rule
-- 2 — the kill is recorded, not the success): with
-- `approver := excl (direct [user]) (computed banned)` and the store
-- `{(alice, approver, doc), (alice, banned, doc)}`, the full-store admitted σ0
-- CONTAINS the base seed edge `subjNode alice → objNode (doc, approver)`
-- (`rewriteClosure = [t]`), while the W3d diffing pass RETRACTS that edge from
-- the drained σ (`reconcileKeyD_retracts_excluded`; drained `σ.edges` was
-- `#eval`-confirmed to be `[(alice → banned)]` only). So `UntaintedShadow.sub`
-- (σ0 ⊆ σ) fails, and no real `_d` chain can ever supply both hypotheses at an
-- excluded-Direct-arm drained state. The theorems are TRUE — they are just true
-- with an inhabitable-nowhere antecedent on the fragment they were written for.
--
-- The lines are kept deliberately, NOT deleted: the statements are still the
-- honest historical record of how leg 5c was staged, deleting them would lower
-- the audited count (and `verify.sh`'s `EXPECTED_MIN_AUDITS` floor exists
-- precisely to make a silent shrink impossible), and a superseded-but-green
-- theorem is worth keeping visible next to its replacement.
-- ============================================================================
#print axioms checkFnR_eq_sem_settled_d
#print axioms w3d2_leg_context_d

-- ★ THE SUPERSEDING `_filt` VARIANTS — what the LIVE proof actually uses, and
-- what the audit above was silently NOT covering (ZT-P3-2 fix, 2026-07-26).
-- `checkFnR_eq_sem_settled_d_filt` (CascadeStrataSettle.lean) and
-- `w3d2_leg_context_d_filt` (CascadeStrataEnum.lean) restate the two theorems
-- above with the base witness σ0 admitted over the UNTAINTED FILTER `T↾U` —
-- the pair `reachedByW3d2_shadow_d` actually produces — instead of over the full
-- store. Same conclusions over the full store `T`; a SATISFIABLE antecedent.
-- These are the versions the Direct-arm C-chain T2b consumes: see
-- `CascadeStrataResettle.lean:1886` (inside `graph_correct_w3d2_d`'s derived-query
-- branch), plus :1990 and :2625. Auditing them means the standard-axioms claim
-- now covers the theorems that are load-bearing, not only their vacuous
-- predecessors. Standard axioms only:
#print axioms checkFnR_eq_sem_settled_d_filt
#print axioms w3d2_leg_context_d_filt

-- #1 Leaf widening (Direct arm) leg 5d — the `_d` CHAIN, PARTIAL (GraphIndex/ReconcileStars.lean
-- + ReconcileStarsComplete.lean, 2026-07-19). The W3c-branch `_d` clones (they DERIVE their base
-- from `reachedByW3c_master`, which has NO `StoreValidRules`/`UntaintedShadow` dependency, so they
-- widen cleanly). **`reachedByW3c_master_d`** — the canonical-base provenance over a
-- `ComputedOrDirect`/`DirectArmsBare` derived def: the ONLY `hCO`-consuming site is the pass-start
-- `checkFn` agreement, which swaps to the leg-2 `checkFn_agree_of_graphRec_cd` (relocated UP from
-- `ReconcileDiff` to `ReconcileStars` so the master core can consume it; via `evalE_computedOrDirect`,
-- the bare `Direct` arm reads the store subject-independently). `reachedByW3c_master` is now a
-- byte-identical wrapper deriving `ComputedOrDirect`/`DirectArmsBare` from `ComputedOnly`.
-- **`w3c_row_char_d`** — every persisted W3c row reads at `sem` level under `StoreValidRulesD` + a
-- Direct-arm def (master_d base + the star-relaxed Direct-arm bridge `checkFn_eq_sem_bs_d`);
-- `w3c_row_char` is now a byte-identical wrapper (`storeValidRulesD_of_storeValidRules` +
-- `computedOnly_*`). **★ ATTACK-FIRST KILL (house rule 2) — the naive `reachedByW3d2_shadow_d` is
-- FALSE.** The `_d` shadow cannot produce `∃ σ0, ReachedByRulesAdmitted σ0 S T ∧ UntaintedShadow S σ σ0`
-- over the FULL store: a stored BARE Direct-arm tuple on a derived key that is ALSO excluded
-- (`{(alice,approver,doc),(alice,banned,doc)}`, `approver := excl (direct [user]) (computed banned)`)
-- materialises a base seed edge in the full-store admitted σ0 (`rewriteClosure` = `[t]` ⇒
-- `subjNode alice → objNode(doc,approver)`), which the W3d diffing pass RETRACTS from the drained σ
-- (`reconcileKeyD_retracts_excluded`; `#eval`-confirmed drained σ.edges = `[(alice→banned)]` only),
-- so `UntaintedShadow.sub` (σ0 ⊆ σ) FAILS. The W3d2 chain-clone (`reachedByW3d2_shadow_d`/
-- `reachedByW3d2C_settled_d`/`graph_correct_w3d2_d`) needs σ0 = the UNTAINTED-FILTER rebuild (over
-- `T↾U`), which then requires `T↾U`-store variants of the leg-5c bridges — see design file RESUME.
-- Standard axioms only:
#print axioms reachedByW3c_master_d
#print axioms w3c_row_char_d

-- #1 Leaf widening (Direct arm) leg 5d steps 2–3 — the `_d` SETTLEDNESS CHAIN CLOSED
-- (GraphIndex/CascadeStrataSettle.lean + CascadeStrataResettle.lean, 2026-07-20d). The
-- 2026-07-20b KILL was repaired by the 2026-07-20c `affectedKeys` LeafFamily own-key model fix
-- (`Delta.leaf`), and the drained-state correspondence now PROVES over the widened fragment:
-- schema-wide `ComputedOrDirect ∧ DirectArmsBare` derived defs (derived OPERAND defs
-- `ComputedOnly` — the two-strata `hLU2` scope), stores admitted by `StoreValidRulesD` (BARE
-- Direct-arm seeds on derived keys STORED), plus `hNoUD` (`exprDirects e = []` on derived defs:
-- Direct arms only under `inter`/`excl`, the canonical `but not` shape) scoping the `remove` leg
-- (a union-reachable Direct-arm erase at a covered retracted-edge state needs a star→concrete
-- `sem` monotonicity lemma this leg does not build — recorded follow-up).
-- **`reachedByW3d2C_settled_d`** — the THREE-disjunct settledness invariant (dirty ∨
-- operand-dirty ∨ settled+complete) at EVERY `ReachedByW3d2C` state on the Direct-arm fragment.
-- The `empty` case is discharged by the new hypothesis-free `sem_nil_false`; the `write` case
-- consumes `writeLeg_sem_stable2_d` (filtered-σ0 shadows from `reachedByW3d2_shadow_d`, store
-- steps through the CD grant-window congruence `checkFnR_cons_irrel_cd`, in-edge preservation
-- from OWN-KEY DIRTINESS `writeLeg_own_key_dirty` — the model-fix branch made load-bearing); the
-- `remove` case its dual under the constructor's plain pre-store guard + `hNoUD`; the `cascade`
-- case `settledComplete_cascade2_targeted_d` (both rounds through
-- `settledComplete_jobsLR_targeted_d` / `reconcileJobsLR_key_edge_sem_d` /
-- `reconcileStarsKeyDR_edge_char_d`, guard fold-invariance via `evalE_computedOrDirect`).
-- **`graph_correct_w3d2_d`** — the Direct-arm T2b: `check = sem` at every FULLY-DRAINED
-- `ReachedByW3d2C` state on the widened fragment. Derived queries via the settled invariant +
-- `checkFnR_eq_sem_settled_d_filt` + `probeDerived_eq_sem_settled`, star declaredness through
-- `graphRec_star_declared_d`/`directArm_star_declared`; untainted queries via the filtered
-- shadow + `graphRec_base_eq_bs_unt` + `sem_untaintedFilter`. ★ Attack-first: the 2026-07-20b
-- kill state (`banned := direct[user]`, `approver := excl(direct[user], computed banned)`,
-- ban+approve alice) was `#eval`-driven to its drained state BEFORE proving — the seed IS
-- retracted, `check = false = sem` (order-reversed ops and a non-banned subject confirmed too).
-- Standard axioms only:
#print axioms reachedByW3d2C_settled_d
#print axioms graph_correct_w3d2_d

-- #1 Leaf widening (Direct arm) task step 4 — the NON-VACUITY WITNESS `W4WitnessDirect`
-- (FullScope.lean, 2026-07-20e). `Sd`/`Td` = the conformance corpus `direct_arm_exclusion`
-- in compiled form (`approver := excl (direct [user]) (computed banned)`, `banned :=
-- direct [user]`, a store granting `user:alice` THROUGH the Direct arm) — the hypothesis
-- bundle of the C-chain T2b `graph_correct_w3d2_d` is machine-checked satisfiable by a real
-- compiled Direct-arm boolean schema. **`outside_old_admission`** — the store is provably
-- REJECTED by plain `StoreValidRules` (the Direct arm sits under `excl` ⇒ `exprDirects = []`),
-- so the `StoreValidRulesD` widening is contentful, not a relabeling. **`accepts`** /
-- **`fragment`** — the admission side (with `StoreValidRulesD`) and the full `_d` fragment
-- carries (`ComputedOrDirect`/`DirectArmsBare`/operand-`ComputedOnly`/`hLU2`/`hWSbare`/
-- `hNoUD`/store disciplines) inhabited. **`within_scope`** — `GraphAccepts Sd` (decision 15).
-- **`correct_applies`** — the bundle is JOINTLY dischargeable: `graph_correct_w3d2_d`
-- instantiates at `(Sd, Td)` with every schema/store hypothesis closed. ★ HONEST SCOPE: this
-- witnesses the C-CHAIN theorem; the final unsuffixed `graph_correct`/`graph_reached_inv`
-- (E-chain, `ReachedByW3d2E`) and `W4Fragment` remain `ComputedOnly`-scoped — the E-chain
-- widening (operational enumeration `enumJob2` → `enumJob2D` + a `_d` projection of
-- `reachedByW3d2E_toC`) is the recorded remaining gap (HANDOFF). ★ Attack-run 2026-07-20e
-- (scratch deleted): the Exec driver over the 4-tuple corpus store drains with `check = sem`
-- on the full truth table (alice T / bob F / carol F / ghost F); REMOVE ops on stores holding
-- a Direct-arm grant are `removeGateB`-REJECTED (fail-closed — the constructor's plain
-- `StoreValidRules` pre-store guard, the `hNoUD` scoping made operational). Standard axioms only:
#print axioms W4WitnessDirect.outside_old_admission
#print axioms W4WitnessDirect.accepts
#print axioms W4WitnessDirect.fragment
#print axioms W4WitnessDirect.within_scope
#print axioms W4WitnessDirect.correct_applies

-- **The CONDITION-2 instruments (2026-09-01).** The Class-B repair restated
-- `correct_applies` and `w3d2E_correct_applies` over `GraphModel.checkPublic`, because
-- after the 4c-ii re-point the unfenced shape is FALSE at a minted leaf name; the `hql`
-- binder taken by `graph_correct` was REFUSED on these two, since a schema-dependent
-- hypothesis on a SATISFIABILITY witness is this repo's house failure mode. A `checkPublic`
-- equation has two branches, and `fence_changes_answer` pins only that the fenced one
-- fires — so these recover the original unfenced statement at a query the fence provably
-- does not touch, which is red unless the non-fence branch really does discharge the
-- audited core. Sabotage evidence: their docstrings. Standard axioms only:
#print axioms W4WitnessDirect.correct_applies_nonfence
#print axioms W4WitnessDirect.w3d2E_correct_applies_nonfence

-- E-chain Direct-arm widening, LEG 1 (2026-07-28) — the star-freeness prerequisites the
-- E-chain's `w3cJobValid_enumJob2D` needs, landed FULLY ADDITIVELY (no existing declaration's
-- meaning changed; headline statement pin 26/26 and definition pin 139/139 unmoved).
-- The design decision behind them is `history/echain-widening-plan-2026-07-28.md` §B: the
-- star-freeness hole has TWO independent instances (`storedDirectSubjects` AND `edgeHolders`),
-- so a filter alone cannot close it — the fix is a new fragment clause `DirectArmsConcrete`
-- (a derived def's `Direct` arms carry no wildcard-flagged restriction) PLUS the faithfulness
-- star-filter on `storedDirectSubjects` (Python's `src/zanzibar/graphindex/processor.py:268`
-- `_incoming_concretes` `n.wildcard == ''`, and the `:670` upos `n.wildcard != ''` skip).
-- ★ HONEST SCOPE CARRY: **Python ADMITS the shape `DirectArmsConcrete` excludes** —
-- `define approver: [user, user:*] but not banned` compiles (1 stratum,
-- `subject_wildcard_shapes={('user','...')}`) and oracle == set engine == real graph index
-- over the full query grid. It is a PROOF-SIDE carry and a VACUITY boundary (on such schemas
-- `W3cJobValid` fails for every enumerated job at the key, so the operational chain has no
-- cascade constructor there at all), NOT an unsoundness one.
-- **`storeValidRulesD_derived_subject_ne_star`** — under the clause, a `StoreValidRulesD`-
-- admitted DERIVED-key tuple has a non-STAR subject (the `isDerived` fields partition the
-- admission disjuncts; `restrictionMatches`' third conjunct `((subject.name == STAR) == r.2.2)`
-- turns `r.2.2 = false` into star-freeness). **`reachedByW3d2_Rnode_source_name_ne_star_d`** —
-- the `_d` induction: every in-edge source at a derived R-node is star-free on the widened
-- admission. This is the one genuinely missing prerequisite of the E-chain widening (the old
-- design file never named it): the existing `…_name_ne_star` is `ComputedOnly`-powered through
-- `writeLeg_derived_inedges_eq` ("a write leg never changes a derived key's in-edges"), which
-- is exactly what `StoreValidRulesD` makes FALSE. The `_d` write case instead admits the seed
-- edge at the R-node and pins it star-free from the store.
-- ★ Attack-first (house rule 2, both probes NO-KILL, scratch deleted): (i) the step-2 core —
-- 0 counterexamples over all ≤2-restriction lists × 12 subjects (control: 64 hits with a
-- wildcard-flagged restriction), and 0 over generated (S,T) with 8 admitted derived-key tuples
-- (control: 3); (ii) the `_d` induction — 262 (schema, store) runs of the `Exec` driver over
-- both objects and EVERY intermediate state (each prefix's drained state AND its post-write
-- pre-cascade state), 824 observed in-edges at derived R-nodes, **0** STAR-sourced. Control
-- with the clause DROPPED: 122 stores DO produce a STAR source — e.g.
-- `approver := excl (direct [("user", BARE, true)]) (computed banned)` with
-- `user:* ∈ approver@doc:d1` lands the edge `(user,*,...,wAny) → (doc,d1,approver,plain)`.
-- So the clause is machine-confirmed LOAD-BEARING, not decorative.
-- **`exprDirects_ne_nil_of_directsOnly`** — the Leg-0 probe-D.5 free win: the HYPOTHESIS-FREE
-- form (19,280 depth-3 `Expr`s enumerated, 0 countermodels with OR without the
-- `ComputedOrDirect` premise), the replacement `w4_within_scope` clause 3 will consume once
-- `W4Fragment.computedOnly` widens. Standard axioms only:
#print axioms storeValidRulesD_derived_subject_ne_star
#print axioms reachedByW3d2_Rnode_source_name_ne_star_d
#print axioms exprDirects_ne_nil_of_directsOnly

-- E-chain Direct-arm widening, LEG 2 (2026-08-04) — THE ENUMERATION MODEL CHANGE.
-- `enumJobs2At` (hence `enumJobs2R1`/`enumJobs2R2`, `ReachedByW3d2E.cascade` and the Exec
-- driver's `cascadeLeg`) now enumerates the Direct-arm-widened **`enumJob2D`** and therefore
-- takes the `Store` — a stored Direct-arm grant on a derived key is a candidate that lives in
-- the FIXED store, not in a mutating operand residue. **This leg moves the DEFINITION pin
-- while every headline STATEMENT stays byte-identical** — precisely the attack that pin
-- exists for (`history/echain-widening-plan-2026-07-28.md` §A.5).
-- **`enumJob2D_eq_enumJob2`** is what makes the change safe to land ahead of the `_d` chain:
-- on the `ComputedOnly` scope the two jobs are EQUAL (via `exprDirectsAll_computedOnly`, the
-- `exprDirectsAll` analogue of `exprDirects_computedOnly` and strictly stronger than it), so
-- `reachedByW3d2E_toC` — which is `hCO`-scoped — rewrites back to the landed coverage
-- discharges unchanged, and the graph-state conformance goldens cannot move on any
-- in-fragment corpus. "Behaviourally identical on the CO scope" is now a theorem, not a
-- comment.
-- **`w3cJobValid_enumJob2D`** takes EXACTLY the hypotheses `w3cJobValid_enumJob2` takes —
-- no `StoreValidRulesD`, no `DirectArmsConcrete`. That is leg 1's star-filter paying off: the
-- `storedDirectSubjects` half of the Board-B1 star-freeness hole is closed unconditionally,
-- and the `edgeHolders` half stays where it belongs, at the call sites' `hsns`.
-- ★ THE DE-DUP OBLIGATION (Leg-0 probe D.1) is discharged by **`freshDirectCands`**, a
-- presence diff on the Direct-arm contribution to `cands` (mirroring Python's id-keyed
-- `candidates` dict), NOT by making `admitEdge` reject a present edge — that global version
-- would break the untainted arm, whose multiplicity is load-bearing (`untOccCount`,
-- erase-one removal) and is now compared exactly (`CORRESPONDENCE.md` §7.2). Reproduced
-- before fixing (`graphRun` on the `W4WitnessDirect` pair): `cands = [alice, alice]`, 3 edges
-- at the R-node against the baseline's 2; after, byte-identical to baseline; with the filter
-- defeated as a control, `n ↦ 2n+1` returns (2↦3, 4↦7). Full evidence in
-- `freshDirectCands`'s docstring — and note it is pinned by MEASUREMENT, not by the type
-- checker: the tree still compiles with the filter defeated.
-- ⚠ **Do not read the sentence above as forbidding the 2026-08-08 `rewriteClosure` dedup.**
-- There are two different dedups here and only one of them is destructive:
--   * **PER-CLOSURE** (`RulesWrite.lean::rewriteClosure = (rewriteClosureRaw …).dedup`) —
--     mirrors `RuleSet.apply`'s `processed` worklist, one stored tuple at a time. Genuine
--     cross-tuple multiplicity is untouched: `nary_union` routes `alice -> any_of` from
--     three separate tuples and stays at 3 (measured, before and after).
--   * **GLOBAL** (an `admitEdge` presence test, or a dedup over the assembled edge list) —
--     the version this paragraph rejects. It cannot tell the two cases apart and collapses
--     `nary_union` 3 -> 1 (measured, `#eval`).
-- `untOccCount` is load-bearing against the SECOND, not the first. The per-closure dedup
-- needed no proof rework at all, because the count stack is list-generic
-- (`count_removeLoggedRules` opens `generalize rewriteClosure S t = us`).
-- **`mem_enumJob2D_cands`** is the presence diff's soundness core (nothing is lost: a BARE
-- member of the unfiltered widened base reaches `cands` through whichever segment already
-- holds it), used forwards for `enumJob2D_negCands_subset` and contrapositively for
-- `W3dJobCoverage` clause 2. Standard axioms only:
#print axioms exprDirectsAll_computedOnly
#print axioms enumJob2D_eq_enumJob2
#print axioms w3cJobValid_enumJob2D
#print axioms mem_enumJob2D_cands
#print axioms enumJob2D_negCands_subset

-- E-chain Direct-arm widening, LEG 3 (2026-08-05) — the coverage PACKAGING at a chain state.
-- **`w3dJobCoverage_enumJob2D_state`** is the `_d` twin of `w3dJobCoverage_enumJob2_state`:
-- over any `ReachedByW3d2` state on the Direct-arm fragment, `enumJob2D`'s coverage holds
-- given only that the derived operand keys are settled+complete. Additive — a theorem, not a
-- definition edit, so the definition pin stays at 142 and the headline statements at 26/26.
-- Three substitutions carry the widening, and the middle one is the leg's whole content:
-- the shadow is `reachedByW3d2_shadow_d`, whose σ0 is admitted over the FILTERED store `T↾U`,
-- so the leg context must be `w3d2_leg_context_d_filt` and NOT `w3d2_leg_context_d` (the
-- full-store `_d` pair is jointly unsatisfiable on this fragment — the 2026-07-20b kill);
-- schema-wide `ComputedOnly` is replaced by `ComputedOrDirect` + `DirectArmsBare` PLUS the
-- per-key operand-only `hCOop`, the asymmetry that lets the queried expression carry a Direct
-- arm while its operands stay untainted; and the per-operand reach collapse is
-- `reachedByW3d2_reach_collapse_root_d`, which needs neither the operand's `hlk'` nor
-- `ComputedOnly e'` — so unlike the untainted twin this proof never looks the operand
-- declaration up at all.
-- ★ NON-VACUITY IS THE GATE HERE, AND IT IS NOT THE TYPE CHECKER. A packaging clone is a
-- chain of `_d`/`_filt` forms; the failure mode of record is a hypothesis pair no store can
-- satisfy, which compiles green and audits clean (`formal/conformance/statement_pin.py` says
-- so outright: "a definition that is vacuous on its own terms … passes this pin with its text
-- intact"). So the leg lands with **`W4WitnessDirect.coverage_applies`**, the `correct_applies`-
-- style instantiation at the real compiled Direct-arm pair `(Sd, Td)` — and it assumes LESS
-- than `correct_applies` does, since `hsettledOps` is discharged (vacuously: `approver`'s only
-- computed ref is `banned`, untainted). The widening is contentful, not a relabeling: the
-- untainted twin demands `StoreValidRules Sd Td`, machine-checked FALSE by
-- `outside_old_admission`, so the base theorem cannot be instantiated here and this one can.
-- ★ CONTROLLED (house rule 2; full observed output in `coverage_applies`'s docstring): adding
-- one unused premise `(_hSABOTAGE : StoreValidRules S T)` to `w3dJobCoverage_enumJob2D_state`
-- — false at every store the theorem is about — leaves `CascadeStrataEnum` GREEN ("Build
-- completed successfully (1061 jobs)") and turns `FullScope` RED with an application type
-- mismatch at `coverage_applies`. The witness is the only thing in the repo that sees it.
-- Standard axioms only:
#print axioms w3dJobCoverage_enumJob2D_state
#print axioms W4WitnessDirect.coverage_applies

-- E-chain Direct-arm widening, LEG 4 (2026-08-05) — the CHAIN PROJECTION and the E-chain
-- final, both `_d`. **`reachedByW3d2E_toC_d`** projects the fully-operational two-round
-- scheduler closure `ReachedByW3d2E` onto the coverage chain `ReachedByW3d2C` on the
-- Direct-arm fragment; **`graph_correct_w3d2E_d`** composes it with `graph_correct_w3d2_d`
-- for `check = sem` at every drained state of that chain. Four substitutions carry the
-- widening: schema-wide `ComputedOnly` → `ComputedOrDirect` + `DirectArmsBare` + the per-key
-- operand-only `hCOop`; `StoreValidRules` → `StoreValidRulesD`; the new fragment carry
-- `DirectArmsConcrete` (leg 1), needed here — and ONLY here — by
-- `reachedByW3d2_Rnode_source_name_ne_star_d`, which is what keeps `enumJob2D`'s extra
-- candidates star-free; and the round-1 coverage discharge becomes leg 3's
-- `w3dJobCoverage_enumJob2D_state` with the `enumJob2D_eq_enumJob2` rewrite DELETED — this is
-- the chain where the widened enumeration's extra candidates are covered on their own terms
-- rather than collapsed back onto `enumJob2`. Round 2 routes through `w3d2_leg_context_d_filt`
-- (filtered σ0; the full-store `_d` pair is the 2026-07-20b kill). The `remove` case is
-- unchanged in strength: `ReachedByW3d2E.remove` carries PLAIN `StoreValidRules` for its
-- pre-store, converted by `storeValidRulesD_of_storeValidRules_directArmsBare`.
-- The audited `reachedByW3d2E_toC` and `graph_correct_w3d2E` were BYTE-IDENTICAL wrappers
-- over these cores (verified against HEAD), deriving every widened carry from `hCO`/`hSV`.
-- ⚠ **4c-ii (2026-09-02d) broke that, deliberately and asymmetrically**: both gained
-- `ComputedRefsNotLeaf S`, but only `graph_correct_w3d2E` gained the query guard
-- `hql : publicOfLeaf S q.object.type q.relation = none` — `reachedByW3d2E_toC` has no
-- query to guard. The two are no longer byte-identical and must not be re-merged.
-- ★ NON-VACUITY, AGAIN NOT THE TYPE CHECKER, and leg 4 is a far bigger packaging than leg 3 —
-- so it gets its own instruments rather than riding leg 3's: **`W4WitnessDirect.toC_applies`**
-- and **`W4WitnessDirect.w3d2E_correct_applies`** instantiate both cores at the real compiled
-- Direct-arm pair `(Sd, Td)`, with every schema/store hypothesis closed by `accepts` +
-- `fragment` + the new `W4WitnessDirect.directArmsConcrete`. Stated precisely, because the
-- tempting summary is backwards: `w3d2E_correct_applies` is a WEAKER STATEMENT than the
-- existing `correct_applies` (`ReachedByW3d2E` projects INTO `ReachedByW3d2C`, so assuming
-- the operational chain assumes more, and it follows from `correct_applies` ∘ `toC_applies`)
-- but a STRICTLY STRONGER INSTRUMENT — it discharges the whole leg-4 bundle, `DirectArmsConcrete`
-- included, which no earlier witness touches. Contentful: the untainted twins demand
-- `StoreValidRules Sd Td`, machine-checked FALSE by `outside_old_admission`.
-- ★ CONTROLLED (house rule 2; full observed output in `toC_applies`'s docstring): one unused
-- premise `(_hSABOTAGE : StoreValidRules S T)` on BOTH cores, threaded between them and
-- supplied from `hSV` by the wrappers, leaves `CascadeStrataAssemble` GREEN ("Build completed
-- successfully (1062 jobs)") and turns only `FullScope` RED, at both new witnesses.
-- ⚠ This does NOT widen the headline `graph_correct`: `GraphAdmission.storeValid` is still
-- plain `StoreValidRules`. That rebase is leg 5.
-- ★ 2026-12-25 (`TK-349`): the scheduler is scoped, so each round's coverage is discharged by
-- `w3dJobCovered_restrict_enumJob2D` (in scope) and `OffScopeOK` (outside it), not by
-- `w3dJobCoverage_enumJob2D_state`, which left the headline closure; and `reachedByW3d2E_toC_d`
-- takes `hNoUD` (the existing `W4Fragment.noUnionDirects`), so no headline assumes more.
-- Standard axioms only:
#print axioms reachedByW3d2E_toC_d
#print axioms graph_correct_w3d2E_d
#print axioms W4WitnessDirect.toC_applies
#print axioms W4WitnessDirect.w3d2E_correct_applies

-- E-chain Direct-arm widening, LEG 5 (2026-08-05) — THE CLAIM-CHANGING ONE. The headline
-- bundles are rebased: `GraphAdmission.storeValid` widens `StoreValidRules` →
-- `StoreValidRulesD`, `W4Fragment`'s single `computedOnly` field becomes five derived-def
-- clauses (`computedOrDirect` / `directArmsBare` / `directArmsConcrete` /
-- `computedOnlyOperands` / `noUnionDirects`), and `graph_correct` routes through
-- `graph_correct_w3d2E_d`. So T2b/T3/T6a/T6b and `Exec.graphRun{,Ops}_check_eq_sem` are
-- **no longer VACUOUS on `can_view: [user] but not blocked`** — `W4WitnessDirect
-- .final_applies` instantiates the unsuffixed `graph_correct` at exactly that store.
-- `w4Fragment_of_computedOnly` is the machine-checked "nothing that held before stopped
-- holding" (the pre-leg-5 six fields imply all ten).
-- T2a history: from leg 5 until `P5` (2026-09-23) `graph_reached_inv` took a third bundle
-- `W4NarrowT2a` (schema-wide `ComputedOnly` + narrow `StoreValidRules`), and a pinned
-- `outside_narrow_t2a` machine-checked that `Td` failed it. Probe D.3 (2026-07-28) had shown
-- `Inv.negEdgeFree` FALSE on the `_d` fragment; leg 7's flip (2026-09-05) removed that
-- mechanism; `P5` re-ran the T2a chain on the `_d` fragment and DELETED both declarations —
-- the two audited names removed (`W4WitnessDirect.outside_narrow_t2a`, `w4NarrowT2a_of_untainted`)
-- go because the structure they concluded about no longer exists; the replacement is
-- `reached_inv_applies` below.
-- ★ CONTROLLED (house rule 2; full observed output in `final_applies`'s docstring): the
-- sabotage is the plausible HALF-DONE leg — widen `W4Fragment` but leave
-- `GraphAdmission.storeValid` narrow and convert with
-- `storeValidRulesD_of_storeValidRules_directArmsBare`, which typechecks. Result: ONE error
-- in the whole tree, at `admission.storeValid`; delete the four witness declarations and it
-- is "Build completed successfully (1084 jobs)" — every pinned subject green, both goldens
-- regenerable to a self-consistent pair. The witnesses are the only thing that sees it.
-- Standard axioms only:
#print axioms W4WitnessDirect.admission
#print axioms W4WitnessDirect.w4fragment
#print axioms W4WitnessDirect.final_applies
-- ★ `P5` (2026-09-23) — T2a's witnesses. SCOPE: `reached_inv_applies{,4}` instantiate
-- `graph_reached_inv` at the Direct-arm store and the corpus store (where `neg = []` at
-- every state, so `negEdgeFree` is not exercised). CONTENT: `P5Witness` (Exec.lean), at
-- D.3's own store `LeafWitness.Sw` — from one drained prefix state, the leaf-routed write
-- reaches a chain state satisfying `Inv` with `bob` in the `approver` row's `neg`, and the
-- pre-flip bare write from the same state violates `Inv`. Controlled 2026-09-23 (literal
-- output in `docs/p5-negedgefree-under-leaf-routing-2026-09-23.md`): dropping the `user:*`
-- grant, or claiming the routed write lands `bob → approver`, each reddens
-- `P5Witness.prefix_facts`; weakening `Inv.negEdgeFree` itself dies upstream at
-- `State.lean::inv_putResidue`, so it never reaches the witness. Standard axioms only:
#print axioms W4WitnessDirect.reached_inv_applies
#print axioms W4WitnessDirect.reached_inv_applies4
#print axioms P5Witness.admission
#print axioms P5Witness.w4fragment
#print axioms P5Witness.prefix_facts
#print axioms P5Witness.leafRouted_inv_preflip_not
-- ★ 2026-09-06 — the headline `backend_equivalence` (T3) INSTANTIATED, for the first
-- time. T3 used to carry `(hValid : AllValid T)` over an `opaque` `ValidIdent`, which no
-- proof used and no concrete store could discharge, so every witness above stopped at T2b
-- and T3's inhabitation was a comment. `hValid`, `AllValid` and the opaque were deleted
-- (T3/T6a now take exactly T2b's hypotheses; T1 is stated unconditionally), and
-- `equivalence_applies` applies T3 at `Sd`/`Td` under the same reached-state hypotheses as
-- `final_applies`. Its driver-built companion is audited with the `graphRunOps` trio.
-- Standard axioms only:
#print axioms W4WitnessDirect.equivalence_applies

-- E-chain Direct-arm widening, LEG 6 (2026-08-05) — the conformance payoff. `Td4` is the
-- `direct_arm_exclusion` corpus store VERBATIM (four tuples, the full truth table), not the
-- one-tuple minimal store `Td` that `outside_old_admission` uses. Both bundles are
-- store-indexed, so `test_conformance_graph._THEOREM_BACKED` — which asserts the corpus
-- satisfies them AT THE STORE THE DRIVER RUNS — is licensed by `final_applies4` and by
-- nothing weaker. `outside_old_admission4` is kept so the reclassification cannot be
-- misread as "it was always in scope": the corpus store was genuinely outside the
-- pre-leg-5 bundle, and leg 5 moved it.
-- Standard axioms only:
#print axioms W4WitnessDirect.outside_old_admission4
#print axioms W4WitnessDirect.admission4
#print axioms W4WitnessDirect.w4fragment4
#print axioms W4WitnessDirect.final_applies4

-- LEG 7 (leaf-family split / retire projection P6 — ★ THE LEG LANDED 2026-09-05 and P6 IS
-- RETIRED; T2a's "P6 modelling limit" justification went with it, but T2a itself did not
-- widen — see the leg-5 block above), STEP 3 (2026-08-09) — ADDITIVE leaf
-- ADDRESSING. `GraphIndex/Leaf.lean` introduces `leafPred`/`isLeafPred`/`leafNode` plus the
-- distinctness linchpin `leafPred_ne_relName` — which needs NO new sentinel axiom alongside
-- `STAR`/`BARE`: `Core/Schema.lean`'s `relNameOK` already forbids `'.'` in a declared
-- relation name, so a leaf node is provably distinct from every bare R-node for free.
-- Nothing is wired into the write path yet (that is step 4c), so no caller-level
-- definition, statement or proof changed and both goldens stay byte-identical.
-- Per scope doc §9.3 the witness deliberately does NOT use `W4WitnessDirect`'s `Sd`/`Td`
-- (no wildcard there ⇒ vacuous), but D.3's schema.
-- Standard axioms only:
#print axioms leafPred_ne_relName
#print axioms leafNode_ne_objNode
#print axioms rawWriteNode_ne_objNode
#print axioms LeafWitness.approver_isDerived
#print axioms LeafWitness.routes_away
#print axioms LeafWitness.untainted_unmoved

-- LEG 7 STEP 4a (2026-08-09, REWORKED 2026-08-15) — the FORK, addressing half. Python does
-- not fork its write path at all — `RuleSet.apply` does
-- `replace_relation(triple, f.rewrite_relation)` (`src/zanzibar/schema/rules.py::RuleSet.apply`)
-- once per matching storage filter and the ordinary `add_tuple` path runs per expanded
-- triple. So `rawWriteTuples` re-addresses (a LIST since 2026-08-15 — the fan-out is
-- measured, see the 4c-pre block below) and `writeDirect` is BYTE-IDENTICAL: definition pin
-- unmoved, and `RulesWrite.lean`'s `∀ (ts : List Tuple)` fold family applies to the
-- re-addressed list verbatim (`structInv_writeDirectRaw` / `inv_writeDirectRaw` are
-- one-liners, no clones). The caller re-pointing is step 4c.
-- Standard axioms only:
#print axioms rawWriteTuples_untainted
#print axioms GraphState.writeDirectRaw
#print axioms writeDirectRaw_untainted
#print axioms inv_writeDirectRaw
#print axioms LeafWitness.writeDirectRaw_edges_ne
-- The lemma that makes step 4c's fold half cheap: ONE bridge discharges all five raw-fold
-- obligations of the list-generic fold family with no clone.
#print axioms foldl_writeDirectRaw_eq

-- LEG 7 STEP 4c-PRE (2026-08-15) — the MEASURED allocation model, the INDEX-AGNOSTIC
-- `publicOfLeaf`, and the fan-out routing. Three measurements re-founded this layer
-- (PROOF_STATUS 2026-08-15; scope doc §11.6): (1) enumerating the 76 P6-dropped edge rows
-- (★ those 76 rows are COMPARED, not dropped, since P6 was retired 2026-09-05)
-- across all 25 GRAPH_FRAGMENT corpora shows leaf indices > 0 IN THE GATE (index >= 1 in 17/25
-- corpora, index 2 in 5 of them -- re-measured 2026-08-16; the earlier "1 and 2 in 17/25"
-- overstated the index-2 breadth 3.4x), so the previous hardcoded index 0 could never meet
-- leg 7's landing criterion;
-- (2) `_build_plan_tree` allocates pre-order over persisted-leaf positions, where derived
-- computed references and non-pure TTU arms consume NO index (`persistedLeaves`);
-- (3) `RuleSet.apply` fans a raw write out onto EVERY matching storage leaf
-- (`rawWriteRels`), so the single-target model was wrong in arity too. `publicOfLeaf` is
-- the (α)-fork leaf→public map (scope doc §11.5): index-agnostic by construction
-- (`leafPublic` takes the dot-free prefix; §11.5's control C2 measured the `".0"`-stripper
-- returning `none` on `approver.2`, a name Python really mints). `publicOfLeaf_rawWriteRels`
-- is the round trip `affectedKeys`' own-key branch will consume at 4c.
-- ★ FIVE SABOTAGES, each reddening exactly its own pin with named controls green — literal
-- outputs in the `LeafWitness` section docstring (S1 derived-skip dropped → `swX_skip`;
-- S2 TTU purity dropped → `stD_leaves`; S3 `".0"`-stripper → `pol_idx2`; S4 match guard
-- dropped → `swF_second_only`; S5 first-match-only → `swF_fanout`).
-- Standard axioms only:
#print axioms leafPublic_leafPred
#print axioms publicOfLeaf_leafPred
#print axioms publicOfLeaf_not_leaf
#print axioms publicOfLeaf_untainted
#print axioms mem_rawWriteRels_derived
#print axioms publicOfLeaf_rawWriteRels
#print axioms rawWriteRels_untainted
#print axioms LeafWitness.sw_leaves
#print axioms LeafWitness.routes_to_leaf
#print axioms LeafWitness.swU_routes
#print axioms LeafWitness.pol_idx2
#print axioms LeafWitness.pol_nv7
#print axioms LeafWitness.pol_nv8
#print axioms LeafWitness.pol_untainted
#print axioms LeafWitness.swF_fanout
#print axioms LeafWitness.swF_second_only
#print axioms LeafWitness.stP_leaves
#print axioms LeafWitness.stD_leaves
#print axioms LeafWitness.swX_skip

-- LEG 7 4c-PRE, CORRECTED (2026-08-16) — the ALLOCATION ORDER was measured wrong twice.
-- Attack-first before building 4c-i on it (house rule 2): `persistedLeaves` was transcribed
-- into Python and diffed against the compiled `LeafFamily` table over every corpus dict in
-- `formal/conformance/corpus.py` and every `tests/fga_schemas/*.fga`. Two structural defects:
-- (1) Python MERGES a maximal PURE subtree — `_build_plan_tree`'s `build` stops at the first
--     `_is_pure` node and `_split_pure` yields at most TWO leaves (all Direct restrictions
--     merged into one storage leaf, allocated FIRST, then all other members merged into one
--     closure leaf). Measured: `(a or b) but not banned` compiles to `r.0 = {a,b}` / `r.1 =
--     banned`, where the pre-order model predicted three leaves with `banned` at index 2;
--     `(a or [user]) but not banned` puts the storage leaf at index 0 AHEAD of `a`.
-- (2) A tainted USERSET restriction gets its OWN storage leaf (`PDerivedUserset`), where the
--     model gave one leaf per Direct block. ⚠ REACHABLE FROM A LIVE FIXTURE —
--     `tests/fga_schemas/userset_over_derived.fga::doc#editor`.
-- Corrected model validated by MEASUREMENT: 82/82 derived keys agree on index → kind →
-- storage; `rawWriteRels` matches `RuleSet.apply`'s real seed set on 744/744 subject ×
-- derived-key comparisons, with three positive controls reddening it (4 / 1 / 4 mismatches).
-- ★ THREE SABOTAGES, literal outputs in the `Leaf.lean` section docstring (S6 merge dropped →
-- the six `smA`/`smB`/`smC` pins; S7 userset split dropped → the two `smU` pins; S8 storage
-- allocated last → `sw_leaves`/`routes_to_leaf`/`smB_*`). ★ THE LESSON, and it is S3's
-- recurring: under S6 EVERY pre-2026-08-16 witness stays GREEN — on `Sw`'s shape the merged
-- and unmerged allocations coincide — so the whole prior witness set was VACUOUS for the
-- merge. The A/B/C/U shapes are the ones that earn their keep.
#print axioms isPure
#print axioms splitPure
#print axioms persistedLeaves
#print axioms LeafWitness.smA_merges
#print axioms LeafWitness.smA_banned_is_index_1
#print axioms LeafWitness.smB_storage_first
#print axioms LeafWitness.smB_routes_to_zero
#print axioms LeafWitness.smC_one_storage_leaf
#print axioms LeafWitness.smC_both_route_to_zero
#print axioms LeafWitness.smU_userset_splits
#print axioms LeafWitness.smU_routes_split
#print axioms LeafWitness.smU_active_member_isDerived

-- LEG 7 4c-PRE, CORRECTION 2026-08-16b — A THIRD ALLOCATION DEFECT, and the INSTRUMENT that
-- missed it is the transferable finding. The 2026-08-16 fix was validated by transcribing
-- `persistedLeaves` into Python and diffing it — "82/82 derived keys agree". That instrument
-- consumed Python's N-ARY `Union` AST. Lean never sees that tree:
-- `formal/conformance/encode.py::_fold_binary` LEFT-FOLDS, so the model receives
-- `((m1 U m2) U ...) U mk`, whose left spine holds sub-unions that are pure BY ACCIDENT OF THE
-- FOLDING. Re-run over the BINARIZED AST: 1 disagreement, on `nary_union_derived4` — which is
-- IN `GRAPH_FRAGMENT`. Python allocates `a/b/c` to three leaves; the binary-recursing model
-- merged them into ONE. Fixed by `unionSpineLeaves` (flatten the spine, never merge inside an
-- impure union); re-diffed over the binarized AST: 0 disagreements.
-- ★ THE METHOD LESSON: transcribing a rule into the other language is only HALF an instrument —
-- what you FEED it is the other half. A transcription consuming the SOURCE representation
-- rather than the one the model receives shares its subject's blind spot exactly as a mirror
-- instrument does, and reports a confident 82/82. The companion instrument could not have
-- caught it either, structurally: `rawWriteRels` maps `.closure _ => none` and `any_of4` has no
-- storage leaf, so no closure-leaf allocation error can move the 744/744 number. Two green
-- instruments, one shared blind spot.
-- ★★ AND A LIMIT OF THE BINARY `Expr` NO FIX HERE CAN CLOSE. `Core/Schema.lean` justifies
-- left-folding n-ary unions by associativity+commutativity — true of `sem`, FALSE of the leaf
-- allocation. Measured: `a or b or safe` -> 2 leaves, `(a or b) or safe` -> 1 leaf, and
-- `_fold_binary` maps both to the SAME `Expr`. This model is faithful to the FLAT form
-- (`smN_models_the_flat_form` states the choice as a theorem); the other shape is refused
-- MECHANICALLY, not by a doc warning, at
-- `formal/conformance/test_conformance_state.py::test_no_corpus_nests_a_pure_union_inside_an_impure_one`
-- (sabotage-verified S15: rewriting the corpus schema as `(a or b) or c or safe` makes it fail).
-- ★ SABOTAGE S14 (binary recursion restored): the three `smN_*` pins redden and EVERY other
-- witness in the file stays green — `SmN` is the only shape that distinguishes it, which is why
-- it is drawn from an in-fragment corpus rather than constructed.
#print axioms atomLeaves
#print axioms unionSpineLeaves
#print axioms LeafWitness.smN_safe_isDerived
#print axioms LeafWitness.smN_left_spine_is_pure
#print axioms LeafWitness.smN_nary_spine
#print axioms LeafWitness.smN_three_leaves
#print axioms LeafWitness.smN_models_the_flat_form

-- LEG 7 STEP 4c-i (2026-08-16) — LEAF-PROVENANCE RULES. `GraphIndex/LeafRules.lean`.
-- `schemaRewrites` routes every DERIVED key off the rewrite fanout (its taint filter), which
-- is only HALF of what Python does with one: `_build_plan_tree` → `_emit_leaf_expr` compiles
-- each closure leaf into ordinary `Rule`s whose target is the MINTED LEAF NAME. This module
-- supplies exactly that missing half. It is why scope doc §11.6 refuted "4c re-points the
-- callers": for `viewer: editor but not banned` the `editor`-arm and `banned`-arm members are
-- SHAPE-IDENTICAL tuples, yet Python routes them to `viewer.0` vs `viewer.1`, so no
-- re-addressing function of the tuple alone can produce Python's leaf edges — the provenance
-- must live in the RULE, as it does in Python (`RewriteFilter.rewrite_relation`).
-- ★ §11.6's COST ESTIMATE IS REFUTED: it sized 4c-i as "the full GraphIndex tree, roughly
-- double the 19-module Cascade cone". That holds only if `schemaRewrites` is EDITED. As an
-- EXTENSION in a module downstream of `RulesWrite` the cone is ONE FILE, and the
-- `Cascade → LeafRules` import that 4c-ii needs is cycle-free (verified: `Cascade` imports
-- `ReconcileDiff`, far downstream of `RulesWrite`). The cone is paid once, at 4c-ii.
-- ★ ADDITIVITY IS PROVED, NOT OBSERVED: `schemaRewrites_leafRewrites_disjoint` — every
-- untainted rule targets a DECLARED (dot-free, by `WF`) name and every leaf rule targets a
-- minted (dot-carrying) one — so the two halves are a provably disjoint set rather than
-- "we checked and nothing broke". `writeRulesRaw_untaintedSchema` closes the same claim at
-- the write level: on a schema with no derived key the forked write IS `writeRules`.
-- ★ DIFFERENTIAL-CHECKED, NOT TRANSCRIBED (`TK119`, 2026-10-14): `zcli mode="leaf-rules"`
-- (`Cli.lean::leafRulesJson`) prints `schemaRewrites` / `leafRewrites` from THIS
-- definition, and `formal/conformance/test_conformance_leaf_rules.py` diffs each half
-- against the `Rule`s `compile_ruleset` emits over every corpus, fixture and constructed
-- witness, with its non-vacuity floor and shape witnesses pinned there. The one known
-- disagreement, the `TK132` TTU-arm purity shape, is positively pinned there too. (This
-- comment used to quote a dated count from a one-off 2026-08-16 transcription probe that
-- no test re-ran.)
-- ★ THREE SABOTAGES (literal outputs in the module docstring): S9 leaf index dropped → four
-- rule pins + the payoff pin + the disjointness theorem stops being true; S10 taint filter
-- inverted → eight errors incl. BOTH untainted subsumption controls; S11 merged closure leaf
-- half-walked → `lrA_rules` ALONE, because it is the only witness with a merged leaf.
-- Standard axioms only:
#print axioms keyLeafRewrites
#print axioms leafRewrites
#print axioms schemaRewritesL
#print axioms isLeafPred_outRel_of_mem_leafRewrites
#print axioms not_isLeafPred_outRel_of_mem_schemaRewrites
#print axioms schemaRewrites_leafRewrites_disjoint
#print axioms leafRewrites_eq_nil
#print axioms schemaRewritesL_eq
#print axioms rewriteClosureL
#print axioms rewriteClosureRawL_singleton
#print axioms GraphState.writeRulesRaw
#print axioms writeRulesRaw_untaintedSchema
#print axioms inv_writeRulesRaw
#print axioms quiescent_writeRulesRaw
#print axioms LeafRuleWitness.slV_derived
#print axioms LeafRuleWitness.lrV_rules
#print axioms LeafRuleWitness.lrV_untainted_layer_silent
#print axioms LeafRuleWitness.lrSw_rules
#print axioms LeafRuleWitness.lrStP_rules
#print axioms LeafRuleWitness.lrA_rules
#print axioms LeafRuleWitness.lrN_rules
#print axioms LeafRuleWitness.lrUnt_no_leaf_rules
#print axioms LeafRuleWitness.lrUnt_subsumed
#print axioms LeafRuleWitness.lrUnt_nonempty
#print axioms LeafRuleWitness.lrV_closure_reaches_leaf
#print axioms LeafRuleWitness.lrV_closure_today_misses_leaf
#print axioms LeafRuleWitness.lrV_writeRulesRaw_edges_ne

-- `TK132` (2026-10-14): `isPure`'s `.ttu` arm asks over the tupleset's parent types
-- (`Leaf.lean::ttuParentTypes`), the twin of `boolean.py::_is_pure`. The leaf-layer fact the
-- cascade termination proofs consumed is now the explicit schema carry
-- `LeafRules.lean::LeafTtuTargetsUnderived`, discharged on `W4Fragment` (with `NodupKeys`).
-- Pins: the faithful `SlXt` allocation, the carry's load-bearing refutation, the mixed-parent
-- `.all` pin, the merged-leaf twin of TK119's `W3`, and the `NodupKeys` necessity witness.
-- Standard axioms only:
#print axioms ttuParentTypes
#print axioms LeafTtuTargetsUnderived
#print axioms ttuTargetsSatL_ne_of_noTtuTarget
#print axioms rewriteClosureL_subject_pred_ne_of_noTtuTarget
#print axioms leafTtuTargetsUnderived_of_computedOrDirect
#print axioms leafTtuTargetsUnderived_of_computedOnly
#print axioms LeafRuleWitness.lrXt_cross_type_kept
#print axioms LeafRuleWitness.hLTU_load_bearing
#print axioms LeafRuleWitness.slXt_not_leafTtuTargetsUnderived
#print axioms LeafRuleWitness.lrMix_mixed_parent_drop
#print axioms LeafRuleWitness.lrW3_merged_computed_ttu
#print axioms LeafRuleWitness.leafTtuTargetsUnderived_snlBoth
#print axioms LeafRuleWitness.leafTtuTargetsUnderived_needs_nodup

-- ttuStarFree LIFT, PART (i) (2026-08-14) — the star-tupleset TTU through-shape folded into
-- `Schema.isSubjectWildcardUserset`, so it is now the disjunction of BOTH loops of
-- `src/zanzibar/schema/compiler.py::derive_schema_info`, as Python has always been. Before this, Lean's
-- in-bridge test keyed on a LITERAL `[t:*#p]` restriction only, and its own docstring declared
-- the through-shape out of scope — that declaration WAS the hole that makes `graph_correct`
-- machine-checked FALSE without `W4Fragment.ttuStarFree`.
-- ★ THE HONEST LIMIT: part (i) is INERT on every live chain. `writeRules`/`writeLoggedRules`
-- are bridge-free folds that never call `ensureInBridges`, so no edge is materialized until
-- part (ii). The predicate is right; nothing consumes it yet. Do not read these as closing
-- the counterexample.
-- ★ SABOTAGE-VERIFIED, and the sabotage is the reason the witnesses exist at all: because
-- part (i) is inert, short-circuiting `isStarTuplesetThrough` to `false` reddens NOTHING
-- else in the tree. It reddens exactly `through_shape_is_bridged_in` and
-- `concrete_node_is_bridged` (literal `decide` output in the section docstring), while all
-- four controls stay GREEN — so the red is attributable to disjunct (b), not to breakage.
#print axioms Schema.isStarTuplesetThrough
#print axioms ThroughShapeWitness.through_shape_is_bridged_in
-- ★ 2026-09-14h — `derive_schema_info`'s SECOND loop had TWO independent Lean
-- transcriptions, four weeks and several modules apart, and they DISAGREED for a day:
-- `Schema.isStarTuplesetThrough` (the decision procedure, part (i), 2026-08-14) modelled it
-- while `ReconcileStars.lean::wildcardShapes` -- the list the cascade's star fold actually
-- enumerates, and whose docstring named the same Python function -- did not. The cost was a
-- phantom userset subject answering wrongly at `P6`'s divergence store, because
-- `CascadeStrata.lean::GraphState.reconcileResidueKeyR` is `stars := shapes.filter …` and a
-- filter cannot mint a shape its input never held. `::throughShapes` is the corrected
-- enumeration and `mem_throughShapes_iff_isStarTuplesetThrough` makes the redundancy
-- MECHANICAL rather than hopeful: break either transcription and it goes red, so the pair
-- cannot silently drift apart again. That is the durable half of the fix -- the enumeration
-- itself is a one-line correction, and nothing in the tree could previously see it wrong.
#print axioms declaredWildcardShapes
#print axioms throughShapes
#print axioms wildcardShapes
#print axioms mem_wildcardShapes_of_mem_declared
#print axioms mem_wildcardShapes_of_mem_through
#print axioms mem_wildcardShapes_iff
#print axioms mem_throughShapes_iff_isStarTuplesetThrough
-- ⚠ The iff above is a `Prop`, so a mutation to `throughShapes` reddens it as a TACTIC
-- failure -- and step 3a's rule is that a red on a proof is not a pin. Measured: sabotage
-- `S2` (2026-09-14h) dropped the `BARE` gate from `throughShapes`' filter and produced
-- exactly that, with `FullScope` GREEN throughout, because no schema in the tree exhibited
-- the countermodel. `WideWitness.SwNB` is that schema -- a tupleset carrying a wildcard
-- USERSET restriction `[folder:*#viewer]` instead of a bare `[folder:*]` -- and re-running
-- the same mutation against it (`S2b`) gives a CLAIM red: "`decide` proved that the
-- proposition `throughShapes SwNB = []` is false". The pin below is what makes the `BARE`
-- gate pinned rather than merely coupled.
#print axioms WideWitness.SwNB
#print axioms WideWitness.nonBareTupleset_declines_through_shape
-- The split's own guard rails. `sxThruDerived_wsBare_over_full_list_fails` asserts BOTH
-- halves positively: the corrected list really does mint the through-shape here `(1)`, and
-- `W4Fragment.wsBare` over that full list is therefore FALSE `(2)` -- so collapsing
-- `wildcardShapes` back to one pass reddens the first, and restating `wsBare` over the full
-- list is refused by the second. `(3)` attributes the flip to pass 2 rather than to some
-- other newly enumerated shape, and `sxThruPlain_gains_same_through_shape` is the one-axis
-- control showing the UNTAINTED sibling gains the same shape (so the fact is about the star
-- tupleset, not about the taint). ⚠ The load-bearing measurement is not in Lean at all:
-- `formal/probes/p6_stage1_python_shapes_2026-09-14.py` shows the shipped compiler ADMITS
-- `SxThruPlain` while `derive_schema_info` gives it the non-bare shape `('folder','viewer')`
-- -- i.e. the full-list `wsBare` is false on a schema the index RUNS, which is what makes
-- re-pointing the field mandatory rather than tidy.
#print axioms W4Witness.sxThruDerived_wsBare_over_full_list_fails
#print axioms W4Witness.sxThruPlain_gains_same_through_shape
-- The two-and-two helpers the re-point needed: since a row's candidate may now be non-BARE,
-- bareness is recovered from COVERAGE via the linchpin instead of from row membership. The
-- `_w3c` pair transports through `reachedByW3c_master`'s leafwise agreement; the `_shadow`
-- pair through `UntaintedShadow`. Both are deliberately SUBJECT-GENERIC -- they take no
-- bareness hypothesis and produce one -- which is exactly what breaks the circularity the
-- read bridge alone cannot (`checkFn_eq_sem_*` will not speak below `s.name = STAR →
-- s.predicate = BARE`).
#print axioms coveredFn_declared_w3c
#print axioms coveredFn_bare_w3c
#print axioms coveredFn_declared_shadow
#print axioms coveredFn_bare_shadow
#print axioms ThroughShapeWitness.literal_disjunct_is_false
#print axioms ThroughShapeWitness.control_one_char_delta_is_not_bridged_in
#print axioms ThroughShapeWitness.concrete_node_is_bridged
#print axioms ThroughShapeWitness.concrete_node_control
-- The two lemmas that carry a LIVE `CORRESPONDENCE.md` claim rather than a scope note. The
-- `ZT-P5-NEW` entry argues Python's `_reject_star_self_edge` guard is inert on every modeled
-- fragment because `bridged_in ∩ bridged_out` is unsatisfiable; one of its three legs was
-- "`isSubjectWildcardUserset` explicitly scopes out the through-shape", which part (i) made
-- FALSE. These replace that prose with a machine-checked fragment property: on W1c,
-- `PureDirect` leaves no `.ttu` arm for `exprTtus`, so the new disjunct cannot fire.
-- ⚠ W1c ONLY — W4 admits TTUs and must be re-derived when part (ii) lands.
#print axioms isStarTuplesetThrough_of_pureDirect
#print axioms isSubjectWildcardUserset_of_pureDirect

-- ttuStarFree LIFT, PART (iv)'s BLOCKING QUESTION — ANSWERED (2026-08-16).
-- `GraphIndex/TtuStarWide.lean`. The board has carried since 2026-08-14: "(iv) has an
-- unanswered question that could block it outright: `removeGateB` is a runtime decision
-- procedure that must decide the guard fail-closed, so the widened predicate has to stay
-- DECIDABLE BY A BOOLEAN FUNCTION. If it is not, the remove leg cannot widen at all."
-- ★ THE ANSWER IS **NO-BLOCK**, and it is machine-checked rather than argued.
-- `TtuStarFree` is a bounded quantification over two FINITE LISTS (the store and
-- `schemaRewrites S`), which is why `Exec.lean::ttuStarFreeB` exists. The widening only
-- weakens the BODY, from `¬(match)` to `match → bridged`, and the new conjunct
-- `Schema.isSubjectWildcardUserset` is ALREADY `Bool`-valued and kernel-computable
-- (`UsStarWrite.lean`; disjunct (b) is part (i)'s `isStarTuplesetThrough`). So
-- `ttuStarFreeWB` decides `TtuStarFreeW` (`ttuStarFreeWB_iff`), and `removeGateB` widens
-- by the same textual edit — `removeGateBW_gate` still supplies every hypothesis.
-- ⚠ **`W4Fragment.ttuStarFree` IS NOT CHANGED HERE, AND MUST NOT BE UNTIL PART (ii).**
-- The 2026-08-10 refutation stands: `writeRules`/`writeLoggedRules` are bridge-free folds
-- that never call `ensureInBridges`, so the in-bridge the widened predicate ASSUMES EXISTS
-- is not materialized. This file is the specification and the decidability answer, not the
-- lift.
-- ★ It is proved a genuine WEAKENING (`ttuStarFreeW_of_ttuStarFree`, `removeGateBW_of_
-- removeGateB` — nothing driven today stops being driven) and STRICTLY wider at a store
-- (`narrow_rejects` false / `wide_admits` true on the same pair).
-- ★ TWO SABOTAGES with disjoint attributable reds (literal outputs in the module
-- docstring): S12 exemption dropped → `wide_admits` alone (proves strictness);
-- S13 exemption made UNCONDITIONAL → `unbridged_still_rejected` alone (proves SOUNDNESS —
-- an unconditional exemption satisfies `wide_admits` perfectly and admits stores whose
-- bridge Python never builds).
#print axioms TtuStarFreeW
#print axioms ttuStarFreeWB
#print axioms ttuStarFreeWB_iff
#print axioms ttuStarFreeW_of_ttuStarFree
#print axioms ttuStarFreeWB_of_ttuStarFreeB
#print axioms removeGateBW
#print axioms removeGateBW_gate
#print axioms removeGateBW_of_removeGateB
#print axioms WideWitness.through_shape_declared
#print axioms WideWitness.ttu_arm_present
#print axioms WideWitness.narrow_rejects
#print axioms WideWitness.wide_admits
#print axioms WideWitness.control_no_through_shape
#print axioms WideWitness.unbridged_still_rejected
#print axioms WideWitness.gate_conjunct_widens

-- ★ `P4` / leg 7 step 4b (2026-09-23) — the leaf-probe ↔ `directLeaf` bridge, at three
-- allocations. These are WITNESS pins, not the theorem: §8.1's bridge was owed for the day
-- `checkFn` would read a leaf NODE, and that day never came inside this model — every route
-- by which a name reaches `rec` is closed against leaf names by a `GraphAdmission` field, so
-- the tree took the REFUSAL route and `evalE`'s `.direct` arm still reads the STORE at the
-- PUBLIC relation. The bridge survives as a Lean↔Python obligation instead: Python's compiled
-- plan really does probe the minted leaf name (`src/zanzibar/schema/boolean.py::_compile_check_fn` →
-- `src/zanzibar/graphindex/processor.py::_EvalContext.leaf_check`), and `CORRESPONDENCE.md` §7.3 records that
-- whole layer as netted by the differential matrix and by no theorem at all.
-- ★ NON-VACUITY IS IN THE STATEMENT: each tally pins `bothTrue`, the number of rows where BOTH
-- sides answered `true`, so agreement-by-universal-denial cannot pass. TWO DISCRIMINATING
-- CONTROLS are permanent pins rather than prose — `bridge_needs_the_leaf_name_*` re-points the
-- probe at the public relation (agreement 5 → 3, `bothTrue` → 0) and `bridge_is_per_leaf_SwF`
-- cross-pairs leaf i's name with leaf j's restrictions (10 → 8).
-- ⚠ SABOTAGE RECORD, 2026-09-23 — the attribution control passed and BOTH write-leg mutations
-- were caught UPSTREAM, so these pins are evidence about the READ side only. M0 (flip
-- `bridge_holds_Sw`'s own `rows` 5 → 4) reddened exactly one declaration, `Exec.lean:1445`.
-- M1 (un-flip the logged write leg: seed `writeLoggedRules` with `[t]` instead of
-- `rawWriteTuples S t`) never reached this file — `Cascade.lean:757` fails first on the
-- logged/unlogged `EvalEq` coupling to `writeRulesRaw`. M2 (hardcode the leaf index at 0 in
-- `rawWriteRels`) also never reached it — six declarations inside `Leaf.lean` fail first
-- (`:743`, `:746`, `:1034`, `:1067`, `:1074`, `:1216`), three of them after their own pins were
-- re-stated to match. An attribution list means "at least these", never "only these"
-- (`P6` step 3a, 2026-09-13d).
-- Standard axioms only:
#print axioms P4Bridge.bridge_holds_Sw
#print axioms P4Bridge.bridge_holds_SwU
#print axioms P4Bridge.bridge_holds_SwF
#print axioms P4Bridge.bridge_needs_the_leaf_name_Sw
#print axioms P4Bridge.bridge_needs_the_leaf_name_SwU
#print axioms P4Bridge.bridge_is_per_leaf_SwF

-- ★ `P4` (2026-10-03) — THE LEAF-PROBE BRIDGE AS A THEOREM (`GraphIndex/LeafBridge.lean`).
-- `leaf_probe_bridge`: at every `ReachedBy` state under the two headline bundles, the probe at a
-- storage leaf's minted node equals `directLeaf` over the leaf's merged restrictions at the
-- public relation (every subject, every `rec`/`q`, no drain). Its six `P4Bridge` instances above
-- stay. `no_userset_leaf_in_fragment` is the scope fact: no `.userset` leaf exists in-fragment.
-- Witnesses at `Sd`/`Td4`: `leafBridge_applies4` (premises inhabited) and `leafBridge_corpus`
-- (decided off the primitives; its public-name row refutes the "probe at `R`" mis-statement).
-- Standard axioms only:
#print axioms leaf_probe_bridge
#print axioms LeafBridge.mem_edges_storageLeaf_iff
#print axioms storageLeaf_restr_bare
#print axioms no_userset_leaf_in_fragment
#print axioms LeafBridge.no_rule_targets_storageLeaf
#print axioms LeafBridge.storageLeaf_member
#print axioms LeafBridge.leafPred_inj
#print axioms LeafBridgeWitness.sd_storageLeaves
#print axioms LeafBridgeWitness.leafBridge_applies4
#print axioms LeafBridgeWitness.leafBridge_corpus
#print axioms LeafBridgeWitness.leafBridge_corpus_spec

-- ★ `DW-1` (2026-09-23d) — `W4Fragment` IS DECIDABLE (`GraphIndex/FragmentDecide.lean`).
-- `w4FragmentB_iff` is EXACT in both directions: soundness ("accepted ⇒ the headline
-- theorems' `W4Fragment` premise holds") and completeness ("no in-scope input is refused").
-- The six lookup-quantified fields are decided over `taintedKeys S` with a `match` on
-- `S.lookup`, so no `NodupKeys` premise is needed (a `∀ p ∈ S.defs` form would be strictly
-- stronger under duplicate keys and would have lost completeness). `GraphAdmission` is NOT
-- decided — `RewriteRanked` is an existential over rank functions; out of `DW-1`'s scope.
-- ★ NON-VACUITY: two positives (`W4Witness.Sx`/`Tx`, D.3's `LeafWitness.Sw`) and ten per-field
-- controls, each pinning the EXACT failure list, so a decider stuck at either Bool, or one that
-- confuses two fields, fails. ⚠ SABOTAGE: a 14-mutation sweep of the module, recorded in its
-- own docstring; M0 (flip one pin's claim) reddened exactly that pin, every field mutation
-- reddened its `_iff` AND its own pin, and the one proof-only red (M13, `lookupAll`'s `none`
-- branch) is unobservable at any schema by construction.
-- Standard axioms only:
#print axioms computedOrDirectB_iff
#print axioms directArmsBareB_iff
#print axioms computedOnlyB_iff
#print axioms lookupAll_iff
#print axioms derivedDefsAll_iff
#print axioms fragComputedOrDirectB_iff
#print axioms fragDirectArmsBareB_iff
#print axioms fragDirectArmsConcreteB_iff
#print axioms fragComputedOnlyOperandsB_iff
#print axioms fragNoUnionDirectsB_iff
#print axioms fragTwoStrataB_iff
#print axioms fragWsBareB_iff
#print axioms w4FragmentB_iff
#print axioms w4FragmentFailures_nil_iff
#print axioms FragmentDecideWitness.accepts_Sx
#print axioms FragmentDecideWitness.accepts_Sw
#print axioms FragmentDecideWitness.fragment_Sx_by_decide
#print axioms FragmentDecideWitness.refutes_computedOrDirect
#print axioms FragmentDecideWitness.refutes_directArmsBare
#print axioms FragmentDecideWitness.refutes_directArmsConcrete
#print axioms FragmentDecideWitness.refutes_computedOnlyOperands
#print axioms FragmentDecideWitness.refutes_noUnionDirects
#print axioms FragmentDecideWitness.refutes_twoStrata
#print axioms FragmentDecideWitness.refutes_wsBare
#print axioms FragmentDecideWitness.refutes_bareStar
#print axioms FragmentDecideWitness.refutes_ttuStarFree
#print axioms FragmentDecideWitness.refutes_term
#print axioms FragmentDecideWitness.outside_S6_by_decide

-- ★ `TK104` (2026-09-25) — `GraphAdmission` IS DECIDABLE (`GraphIndex/AdmissionDecide.lean`),
-- so the WHOLE headline premise is: `headlinePremiseB_iff` decides `GraphAdmission ∧
-- W4Fragment`. `graphAdmissionB_iff` is EXACT in both directions. The one non-bounded field,
-- `RewriteRanked` (∃ a rank function), is decided by a canonical candidate: `rkF` (the longest
-- rule-walk ending at a key, iterated `|keys| + 1` times) is checked by `rankCheck`, and
-- `rankCheck_rkF_iff` is the existential's exact decision. Completeness rests on
-- `rkF_le_rank` / `rkF_mono` / `rkF_jump`. `lookD_rkL` ties the executable table to `rkF`.
-- ★ NON-VACUITY: seven positives (the six hand-proved admission witnesses plus `chainS`, the
-- tree's first admitted witness with a non-zero rank), fourteen per-field controls pinning
-- EXACT failure lists, `rank_tight` (a walk as long as the bound), and
-- `premise_reads_both_halves`. ⚠ SABOTAGE: a mutation sweep with an M0 control, recorded in
-- `docs/tk104-graphadmission-scope-2026-09-24.md`.
-- Standard axioms only:
#print axioms le_maxOf
#print axioms maxOf_le
#print axioms maxOf_cases
#print axioms rkF_le_rank
#print axioms rkF_mono
#print axioms rkF_jump
#print axioms rkF_eq_zero_or_outKey
#print axioms rankCheck_rkF_iff
#print axioms lookD_rkL
#print axioms rankedB_iff
#print axioms admWfB_iff
#print axioms admTtuNotLeafB_iff
#print axioms storeTupleOkB_iff
#print axioms admStoreValidB_iff
#print axioms graphAdmissionB_iff
#print axioms graphAdmissionFailures_nil_iff
#print axioms headlinePremiseB_iff
#print axioms AdmissionDecideWitness.accepts_Sx
#print axioms AdmissionDecideWitness.accepts_Sy
#print axioms AdmissionDecideWitness.accepts_Sd
#print axioms AdmissionDecideWitness.accepts_Sd4
#print axioms AdmissionDecideWitness.accepts_SlV
#print axioms AdmissionDecideWitness.accepts_Sw
#print axioms AdmissionDecideWitness.accepts_chainS
#print axioms AdmissionDecideWitness.premise_chainS
#print axioms AdmissionDecideWitness.rank_viewer_chainS
#print axioms AdmissionDecideWitness.rank_needs_iteration
#print axioms AdmissionDecideWitness.rank_tight
#print axioms AdmissionDecideWitness.admission_Sx_by_decide
#print axioms AdmissionDecideWitness.refutes_wf
#print axioms AdmissionDecideWitness.refutes_nodup
#print axioms AdmissionDecideWitness.refutes_strat
#print axioms AdmissionDecideWitness.refutes_ttuDirect
#print axioms AdmissionDecideWitness.refutes_matchDecl
#print axioms AdmissionDecideWitness.refutes_matchDecl_ttu
#print axioms AdmissionDecideWitness.refutes_ranked
#print axioms AdmissionDecideWitness.refutes_ranked_self
#print axioms AdmissionDecideWitness.refutes_objWild
#print axioms AdmissionDecideWitness.refutes_usWild
#print axioms AdmissionDecideWitness.refutes_storeValid
#print axioms AdmissionDecideWitness.refutes_storeValid_derived
#print axioms AdmissionDecideWitness.refutes_ttuNotLeaf
#print axioms AdmissionDecideWitness.refutes_directRestrNotLeaf
#print axioms AdmissionDecideWitness.refutes_computedRefsNotLeaf
#print axioms AdmissionDecideWitness.refutes_noLeafSubjects
#print axioms AdmissionDecideWitness.refutes_keysNonempty
#print axioms AdmissionDecideWitness.premise_reads_both_halves
#print axioms AdmissionDecideWitness.outside_S3_by_decide

/-! ## TK144 -- OpenFGA's implicit userset self-relation (`semR` and the reflexive reads) -/
#print axioms semR_fuel_stable
#print axioms semR_eq_sem_of_not_userset
#print axioms setEngine_correctR
#print axioms semR_untainted_userset
#print axioms graph_correctR
#print axioms graph_correct_publicR
#print axioms backend_equivalenceR
#print axioms exclusion_effectiveR
#print axioms no_ghost_grantR
#print axioms graphRun_check_eq_semR
#print axioms graphModeAnswersR_eq_semR
#print axioms graphRunOps_check_eq_semR
#print axioms SelfWitness.premise
#print axioms SelfWitness.spec_flip
#print axioms SelfWitness.driver_flip
#print axioms SelfWitness.correct_applies
#print axioms SelfWitness.vx_flip

/-! ## TK-149 -- the TTU-widened operational driver (`GraphIndex/TtuDriver.lean`): candidate and
    scheduling sources for a `.ttu` arm inside a derived def, the driver equalities to the proved
    chain on `ComputedOrDirect` schemas, and the three capstones `Cli.lean` now relies on -/
#print axioms exprTtus_nil_of_computedOrDirect
#print axioms ttuCands_nil_of_computedOrDirect
#print axioms ttuCands_name_ne_star
#print axioms enumJob2DT_eq_enumJob2D
#print axioms ttuKeysOf_nil
#print axioms affectedKeysT_eq_affectedKeys
#print axioms enumJob2DT_negCands_subset
#print axioms w3cJobValid_enumJob2DT
#print axioms cascadeKeysAboveT_eq
#print axioms enumJobs2AtT_eq_enumJobs2At
#print axioms enumJobs2R1T_eq
#print axioms enumJobs2R2T_eq
#print axioms runCascade2T_eq
#print axioms cascadeLegT_eq
#print axioms graphRunAuxT_eq
#print axioms graphRunOpsAuxT_eq
#print axioms drainedBT_eq
#print axioms graphRunT_check_eq_semR
#print axioms graphRunOpsT_check_eq_semR
#print axioms graphModeAnswersRT_eq_semR

/-! ## TK-349 -- the scoped cascade. Each round re-evaluates its changed subjects only
    (`CascadeStrata.lean::GraphState.roundScope`), and the headline chain runs on it: the scope
    holds everyone who could have changed (`scopeFor_roundScope`), a logged leg changes nothing
    outside it (`chgLogged_*`, `ChgLogged.offEq`), so everyone outside is still right
    (`OffScopeOK`, proved along the chain), which is what lets a scoped job be `covered`. The
    `ScopeWitness` rows are the two traps (one scope per key; no exception for a changed
    tupleset), each a decided stale ALLOW, and the fact that a scope is not everyone. -/
#print axioms scopeFor_roundScope
#print axioms mem_roundScope_reaches
#print axioms chgLogged_writeLoggedRules
#print axioms chgLogged_removeLoggedRules
#print axioms ChgLogged.offEq
#print axioms KeyOK.transfer
#print axioms offEq_reconcileJobsLR
#print axioms offScopeOK_write
#print axioms offScopeOK_remove
#print axioms offScopeOK_of_drained
#print axioms OffScopeOK.round2
#print axioms W3dJobCovered.restrict
#print axioms settledComplete_jobsLR_targeted_d
#print axioms reachedByW3d2E_toW3d2_d
#print axioms reachedByW3d2E_toC_offScope_d
#print axioms scopeOfT_eq
#print axioms ScopeWitness.round_scope_revokes
#print axioms ScopeWitness.per_key_is_unsound
#print axioms ScopeWitness.trap_in_fragment
#print axioms ScopeWitness.round_is_scoped
#print axioms ScopeWitness.tupleset_scope_revokes
#print axioms ScopeWitness.tupleset_needs_everyone

end Zanzibar
