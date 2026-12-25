# build-Lean (TK-349 Lean stage)
- copied .lake from main into wtglue
- PLAN (REASONED, cheaper than plan sec 9): keep C-chain spine; relax W3dJobCoverage to "s in cands OR recorded(K,s)=checkFnR(K,s) already" ; new invariant P: every s outside roundScope is a checkFnR-fixpoint at every derived key (no sem). One reach lemma: edge lists differing only at sources U, s not reaching U -> same reach from s. Covers add, remove, jobs.
- DESIGN: Delta.scope : Option (List NodeKey) := none (sources of changed edges); W3cJob.scope := none + restrict; roundScope = union + backward closure in the state, none if any star; residue patch keeps stars + entries out of scope. New C-chain coverage predicate (weaker), strict W3dJobCoverage untouched. Scoped-ness invariant "FixOff": s not in roundScope -> recorded = checkFnR.
- PROOF ROUTE: relation OffEq A σ σ' (A back-closed; edges with source off A same; residue entries off A same; stars same) -> checkFnR same off A. Use for raw write, raw remove, each scoped job. P(σ): off roundScope the record = checkFnR. drained C-state gives P for all. Scoped coverage W3dJobCovered (none = old W3dJobCoverage). C.cascade gains key-nodup premises. Non-_d Resettle theorems become wrappers of _d.
- (2nd context) DONE: Delta.scope, W3cJob.scope, residueRowR patch, sc threaded; CascadeStrata/Inv build. helper b.sh builds & filters errors.
- REFINED: P (OffScopeOK) quantifies over ALL valid A (ScopeFor σ n A: star-free, back-closed, holds every row's scope), so roundScope is just an algorithm with a closedness check falling back to none. KeyOK S σ dt on R v A (v = sem or checkFnR). OffEq A σ σ'. Files: roundScope in CascadeStrata, theory in new CascadeScope.lean; toC_d proved jointly with P, takes hNoUD.

## State after context 2 (RUN)
CascadeScope, Settle, Resettle, CascadeScopeLegs (new), Assemble, Inv, Edge all build rc=0 with scoped enumJobs2At.
Left: TtuDriver (scopeOfT, tuplesetRow, ScopeWitness), full build, Audit, CORRESPONDENCE, conformance shapes, sabotages.
## Context 3
- Audit block, pins (definitions, audited, closure), CORRESPONDENCE 5/6/7.1/7.7, plan note, 4 op-stream shapes + multiplicity-based scope test: written.
- RED, left: test_derived_arm_multiplicity_ledger (golden, not mine to edit): all 22 rows now [1,1].
- verify.sh lean log: build-Lean/lean.log
- verify.sh lean PASSED (787 audits). Next: conf tiles (conf-N.log), tests of formal readers, commit.
- committed 59d9b81292743c9a5a7debc93814133252a4b188
