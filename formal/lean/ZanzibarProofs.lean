-- Root aggregator for the ZanzibarProofs library.
-- Import every module so `lake build` checks the whole development.

-- Core domain
import ZanzibarProofs.Core.Ident
import ZanzibarProofs.Core.Refs
import ZanzibarProofs.Core.Schema
import ZanzibarProofs.Core.Store

-- Specification
import ZanzibarProofs.Spec.Semantics
import ZanzibarProofs.Spec.Stratify
import ZanzibarProofs.Spec.Confine
import ZanzibarProofs.Spec.FuelStable
import ZanzibarProofs.Spec.WellDef
import ZanzibarProofs.Spec.Counterexample
-- TK144: the spec with OpenFGA's implicit userset self-relation
import ZanzibarProofs.Spec.SelfRelation

-- Set-engine model + T1
import ZanzibarProofs.SetEngine.MemberSet
import ZanzibarProofs.SetEngine.Algebra
import ZanzibarProofs.SetEngine.Contains
import ZanzibarProofs.SetEngine.Eval
import ZanzibarProofs.SetEngine.Correct
import ZanzibarProofs.SetEngine.SelfRelation

-- Graph-index model + T2/T4/T5
import ZanzibarProofs.GraphIndex.Closure
import ZanzibarProofs.GraphIndex.State
import ZanzibarProofs.GraphIndex.Write
import ZanzibarProofs.GraphIndex.Leaf
import ZanzibarProofs.GraphIndex.LeafRules
import ZanzibarProofs.GraphIndex.DirectCorrect
import ZanzibarProofs.GraphIndex.BareStarCorrect
import ZanzibarProofs.GraphIndex.ObjStarWrite
import ZanzibarProofs.GraphIndex.ObjStarCorrect
import ZanzibarProofs.GraphIndex.ObjStarClosure
import ZanzibarProofs.GraphIndex.UsStarWrite
import ZanzibarProofs.GraphIndex.UsStarCorrect
import ZanzibarProofs.GraphIndex.UsStarClosure
import ZanzibarProofs.GraphIndex.RulesWrite
import ZanzibarProofs.GraphIndex.RulesCorrect
import ZanzibarProofs.GraphIndex.RulesSound
import ZanzibarProofs.GraphIndex.RulesChain
import ZanzibarProofs.GraphIndex.RulesSaturate
import ZanzibarProofs.GraphIndex.RulesComplete
import ZanzibarProofs.GraphIndex.RulesBareStar
import ZanzibarProofs.GraphIndex.ReconcileUpos
import ZanzibarProofs.GraphIndex.ReconcileUposComplete
import ZanzibarProofs.GraphIndex.ReconcileStars
import ZanzibarProofs.GraphIndex.ReconcileStarsComplete
import ZanzibarProofs.GraphIndex.ReconcileDiff
import ZanzibarProofs.GraphIndex.Cascade
import ZanzibarProofs.GraphIndex.CascadeStable
import ZanzibarProofs.GraphIndex.CascadeSettle
import ZanzibarProofs.GraphIndex.CascadeInv
import ZanzibarProofs.GraphIndex.CascadeEnum
import ZanzibarProofs.GraphIndex.CascadeStrata
import ZanzibarProofs.GraphIndex.CascadeStrataSettle
import ZanzibarProofs.GraphIndex.CascadeStrataResettle
import ZanzibarProofs.GraphIndex.CascadeStrataEnum
import ZanzibarProofs.GraphIndex.CascadeScope
import ZanzibarProofs.GraphIndex.CascadeScopeLegs
import ZanzibarProofs.GraphIndex.CascadeStrataAssemble
import ZanzibarProofs.GraphIndex.Correct

-- Equivalence T3 + security T6
import ZanzibarProofs.Equiv

-- W4 full-scope restatement (ReachedBy / GraphAccepts / final T-theorems)
import ZanzibarProofs.FullScope

-- W4 T2a groundwork over the two-round chain
import ZanzibarProofs.GraphIndex.CascadeStrataInv

-- Remove-leg R3: the untainted occurrence-count invariant (ref-count made concrete)
import ZanzibarProofs.GraphIndex.RemoveOccCount

-- Remove-leg R4 (untainted arm): the remove-then-drain confluence over T.erase t
import ZanzibarProofs.GraphIndex.RemoveConfluence

-- Phase 6: the executable graph-model driver + honesty theorems (zcli graph mode)
import ZanzibarProofs.GraphIndex.Exec

-- TK144: the reflexive graph read, its headline theorems and witnesses
import ZanzibarProofs.GraphIndex.SelfBridge
import ZanzibarProofs.GraphIndex.SelfRead
import ZanzibarProofs.GraphIndex.TtuDriver
import ZanzibarProofs.GraphIndex.ScopeWitness
import ZanzibarProofs.GraphIndex.SelfWitness

-- P4 (2026-10-03): the leaf-probe <-> directLeaf bridge as a general theorem
import ZanzibarProofs.GraphIndex.LeafBridge

-- ttuStarFree lift, part (iv) groundwork: the WIDENED predicate + its decision procedure
import ZanzibarProofs.GraphIndex.TtuStarWide

-- DW-1 (2026-09-23d): `W4Fragment` is decidable -- `w4FragmentB` + its exact `_iff`, the per-field
-- report a driver-side pre-check needs, and the discriminating pins.
import ZanzibarProofs.GraphIndex.FragmentDecide

-- TK104 (2026-09-25): `GraphAdmission` is decidable -- `graphAdmissionB` + its exact `_iff`
-- (`RewriteRanked` by a canonical longest-walk rank), the whole-premise Bool, and the pins.
import ZanzibarProofs.GraphIndex.AdmissionDecide

-- Leg 7 4c-ii adjudication battery (2026-08-20): the (★)/(★′) probe pins + controls.
-- Additive and zero-cone; kept on purpose (TK-54) as the UntaintedShadow regression battery.
import ZanzibarProofs.GraphIndex.ShadowBattery
