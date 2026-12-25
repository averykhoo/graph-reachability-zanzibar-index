import ZanzibarProofs.GraphIndex.CascadeScopeLegs

/-!
# W3d-2 E-chain tail — the closure ASSEMBLY (ROADMAP W3d-2)

The last mile of the two-stratum enumerated chain: cursor-parameterized per-round
job lists (`enumJobs2R1`/`enumJobs2R2`), their validity/cover/scope/coverage
discharges, the fully-operational two-round scheduler closure `ReachedByW3d2E`,
and its projection onto the coverage chain (`reachedByW3d2E_toC`) — payoff
**`graph_correct_w3d2E`**, the two-stratum read theorem with NO chain-side
coverage hypotheses.

## The attack-shaped design (2026-07-12h, scratch deleted)

The ROADMAP's hoped-for discharge — "round-1 keys are stratum-1, so operand
settledness is vacuous" — is FALSE: a write to a DIRECT untainted leaf of a
stratum-2 def (`r2 := r1 \ b`, tuple at pred `b`) lands the stratum-2 key in
`cascadeKeysAbove` at the watermark, and when a leaf of its derived operand is
dirtied in the same window the state-derived enumeration at leg start is NOT
coverage-complete (`#eval`: `sem`-true subject with `cands.contains = false`).
Python survives because such a round-1 pass is provably stale-and-re-dirtied
(`round1_emission_dirties`) and round 2 re-enumerates against the settled operand.
Hence `ReachedByW3d2C` hypothesises coverage CONDITIONALLY (`W3dJobOpsSettled`),
and this file discharges exactly that conditional form from state — round 1 via
`w3dJobCoverage_enumJob2_state` at the leg start, round 2 via the routed leg
context at the MID state.

**Since `TK-349` a round is scoped.** Each enumerated job is restricted to the round's scope
(`CascadeStrata.lean::GraphState.roundScope`), and its coverage obligation splits in two: the
candidates in scope are covered as above, and everyone else is already right, which is the
chain invariant `CascadeScopeLegs.lean::OffScopeOK`. So the projection onto the coverage chain
carries that invariant along.
-/

namespace Zanzibar

open GraphModel

/-! ## Cascade-key facts at an arbitrary cursor -/

/-- Every cursor-round key names a declared derived key at a star-free object
    (the cursor only filters WHICH outbox rows are read — `mem_affectedKeys_props`
    is per-delta). -/
theorem mem_cascadeKeysAbove_props {S : Schema} {σ : GraphState} {n : Nat}
    {k : String × String × String} (hk : k ∈ cascadeKeysAbove S σ n) :
    isDerived S (k.1, k.2.1) = true ∧ (∃ e, S.lookup (k.1, k.2.1) = some e) ∧
      k.2.2 ≠ STAR := by
  unfold cascadeKeysAbove at hk
  rw [List.mem_eraseDups] at hk
  obtain ⟨_, _, hkd⟩ := List.mem_flatMap.mp hk
  exact mem_affectedKeys_props hkd

/-! ## Star-free in-edge sources at derived R-nodes — W3d-2 chain + batch forms

Mirrors of `reachedByW3d_Rnode_source_name_ne_star` (`CascadeEnum.lean`) and
`reconcileJobsLR_source_bare` (`CascadeStrataSettle.lean`): cascade edges are
sourced at star-free candidates (`W3cJobValid`), write legs never land on a
derived R-node (model-level I5). -/

/-- Star-free in-edge sources at a FIXED derived R-node are batch-stable. -/
theorem reconcileJobsLR_source_name_ne_star {S : Schema} {T : Store}
    {jobs : List W3cJob} {σ : GraphState} {dt on R : String}
    (hjv : ∀ j ∈ jobs, W3cJobValid S j)
    (hbase : ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.name ≠ STAR) :
    ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ (reconcileJobsLR S T σ jobs).edges →
      x.name ≠ STAR := by
  intro x hx
  rcases reconcileJobsLR_edge_sound jobs σ x _ hx with hold | ⟨j, hj, c, hc, h1, _⟩
  · exact hbase x hold
  · obtain ⟨_, _, hcS, _⟩ := hjv j hj
    rw [h1, subjNode_plain (hcS c hc)]
    exact hcS c hc

/-- **Every in-edge source at a derived R-node is star-free** on a
    W3d-2 state (mirror of `reachedByW3d2_Rnode_source_bare`). -/
theorem reachedByW3d2_Rnode_source_name_ne_star {σ : GraphState} {S : Schema}
    {T : Store} {dt on R : String} {e : Expr}
    (h : ReachedByW3d2 σ S T) :
    WF S →
    S.lookup (dt, R) = some e → isDerived S (dt, R) = true → ComputedOnly e →
    StoreValidRules S T →
    ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.name ≠ STAR := by
  -- `WF S` is new (step 4c-ii): `writeLeg_derived_inedges_eq` needs it post-flip.
  induction h with
  | empty S =>
    intro _ _ _ _ _ x hx
    simp [emptyState] at hx
  | @write σp S T t hadm hprev ih =>
    intro hWF hlk hder hco hSV x hx
    rw [writeLeg_derived_inedges_eq hWF hSV hlk hder hco x] at hx
    exact ih hWF hlk hder hco (fun t' ht' => hSV t' (List.mem_cons_of_mem _ ht')) x hx
  | @remove σp S T t _ _ hSVT _ _ _ _ ih =>
    intro hWF hlk hder hco _ x hx
    exact ih hWF hlk hder hco hSVT x (mem_removeLoggedRules_edges hx)
  | @cascade σp S T jobs1 jobs2 hjv1 hjv2 _ _ _ _ _ ih =>
    intro hWF hlk hder hco hSV x hx
    unfold runCascade2 at hx
    split at hx
    · have hx' : (x, objNode ⟨dt, on⟩ R) ∈ (reconcileJobsLR S T
          (reconcileJobsLR S T σp jobs1) jobs2).edges := hx
      rcases reconcileJobsLR_edge_sound jobs2 _ x _ hx' with hmid | ⟨j, hj, c, hc, h1, _⟩
      · rcases reconcileJobsLR_edge_sound jobs1 σp x _ hmid
          with hold | ⟨j, hj, c, hc, h1, _⟩
        · exact ih hWF hlk hder hco hSV x hold
        · obtain ⟨_, _, hcS, _⟩ := hjv1 j hj
          rw [h1, subjNode_plain (hcS c hc)]
          exact hcS c hc
      · obtain ⟨_, _, hcS, _⟩ := hjv2 j hj
        rw [h1, subjNode_plain (hcS c hc)]
        exact hcS c hc
    · exact ih hWF hlk hder hco hSV x hx

/-! ## Residue members are star-free — the W3d-2 structural residue invariant

`enumJob2` folds residue-named subjects into the candidate lists, so `W3cJobValid`'s
star-freeness clauses need: every persisted `neg`/`upos` member is star-free. True
structurally — the only residue writer is the routed wholesale recompute, whose
`neg`/`upos` are filters of the job's `negCands`/`uposCands`, star-free by
`W3cJobValid` (`src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile` steps (2)/(2c) filter
the audit-enumerated candidates into `neg`/`upos`, and
enumeration sources — leaf reach, persisted residue ids, R-node edges — are
star-free by I6/write admission). -/

/-- Every persisted residue member is a star-free subject. -/
def ResidueSubjectsStarFree (σ : GraphState) : Prop :=
  ∀ k r res, σ.residue k r = some res →
    (∀ n ∈ res.neg, n.name ≠ STAR) ∧ (∀ u ∈ res.upos, u.name ≠ STAR)

theorem residueSubjectsStarFree_empty (S : Schema) :
    ResidueSubjectsStarFree (emptyState S) := by
  intro k r res hres
  simp [emptyState] at hres

/-- One routed logged pass preserves residue star-freeness (the written row's
    `neg`/`upos` are filters of the job's star-free candidate lists, plus, for a scoped
    pass, members the old row already had). -/
theorem residueSubjectsStarFree_applyLoggedR {S : Schema} {T : Store}
    {σ : GraphState} {j : W3cJob} (hjv : W3cJobValid S j)
    (h : ResidueSubjectsStarFree σ) :
    ResidueSubjectsStarFree (j.applyLoggedR S T σ) := by
  obtain ⟨_, _, _, hnegS, _, huS, _, _, _⟩ := hjv
  intro k r res hres
  unfold W3cJob.applyLoggedR at hres
  rw [pushDelta_residue] at hres
  unfold W3cJob.applyDR GraphState.reconcileStarsKeyDR at hres
  rw [reconcileKeyDR_residue] at hres
  by_cases hk : k = objNode ⟨j.dt, j.on⟩ j.R ∧ r = j.R
  · obtain ⟨hk1, hk2⟩ := hk
    subst hk1; subst hk2
    unfold GraphState.reconcileResidueKeyR at hres
    rw [putResidue_residue, if_pos ⟨rfl, rfl⟩] at hres
    obtain rfl := Option.some.inj hres
    cases hsc : j.scope with
    | none =>
      simp only [hsc, GraphState.residueRowR]
      exact ⟨fun n hn => hnegS n (List.mem_filter.mp hn).1,
        fun u hu => huS u (List.mem_filter.mp hu).1⟩
    | some A =>
      -- a scoped pass keeps the old row's members outside `A`
      have hold : (∀ n ∈ ((σ.residue (objNode ⟨j.dt, j.on⟩ j.R) j.R).getD
            Residue.empty).neg, n.name ≠ STAR) ∧
          (∀ u ∈ ((σ.residue (objNode ⟨j.dt, j.on⟩ j.R) j.R).getD
            Residue.empty).upos, u.name ≠ STAR) := by
        cases hrow : σ.residue (objNode ⟨j.dt, j.on⟩ j.R) j.R with
        | none => exact ⟨fun _ h => absurd h List.not_mem_nil, fun _ h => absurd h List.not_mem_nil⟩
        | some res => exact h _ _ _ hrow
      simp only [hsc, GraphState.residueRowR]
      refine ⟨fun n hn => ?_, fun u hu => ?_⟩
      · rcases List.mem_append.mp hn with hn | hn
        · exact hold.1 n (List.mem_filter.mp hn).1
        · exact hnegS n (List.mem_filter.mp hn).1
      · rcases List.mem_append.mp hu with hu | hu
        · exact hold.2 u (List.mem_filter.mp hu).1
        · exact huS u (List.mem_filter.mp hu).1
  · rw [reconcileResidueKeyR_residue_other hk] at hres
    exact h k r res hres

/-- The routed logged batch preserves residue star-freeness. -/
theorem residueSubjectsStarFree_reconcileJobsLR {S : Schema} {T : Store} :
    ∀ (jobs : List W3cJob) (σ : GraphState), (∀ j ∈ jobs, W3cJobValid S j) →
      ResidueSubjectsStarFree σ →
      ResidueSubjectsStarFree (reconcileJobsLR S T σ jobs) := by
  intro jobs
  induction jobs with
  | nil => intro σ _ h; exact h
  | cons j rest ih =>
    intro σ hjv h
    show ResidueSubjectsStarFree (reconcileJobsLR S T (j.applyLoggedR S T σ) rest)
    exact ih _ (fun j' hj' => hjv j' (List.mem_cons_of_mem _ hj'))
      (residueSubjectsStarFree_applyLoggedR (hjv j List.mem_cons_self) h)

/-- **Every W3d-2 state's residue members are star-free.** -/
theorem reachedByW3d2_residueStarFree {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2 σ S T) : ResidueSubjectsStarFree σ := by
  induction h with
  | empty S => exact residueSubjectsStarFree_empty S
  | @write σp S T t hadm hprev ih =>
    intro k r res hres
    rw [writeLoggedRules_residue] at hres
    exact ih k r res hres
  | @remove σp S T t _ _ _ _ _ _ _ ih =>
    intro k r res hres
    rw [removeLoggedRules_residue_eq] at hres
    exact ih k r res hres
  | @cascade σp S T jobs1 jobs2 hjv1 hjv2 _ _ _ _ _ ih =>
    rcases runCascade2_cases S T σp jobs1 jobs2 with hrc | hrc
    · rw [hrc]
      intro k r res hres
      exact residueSubjectsStarFree_reconcileJobsLR jobs2 _ hjv2
        (residueSubjectsStarFree_reconcileJobsLR jobs1 σp hjv1 ih) k r res hres
    · rw [hrc]; exact ih

/-! ## `enumJob2` is `W3cJobValid` -/

/-- Every `enum2Base` member is star-free: leaf concretes by construction,
    residue-named members by `ResidueSubjectsStarFree`. -/
theorem enum2Base_name_ne_star {σ : GraphState} {dt on : String} {e : Expr}
    {c : SubjectRef} (hres : ResidueSubjectsStarFree σ)
    (h : c ∈ enum2Base σ dt on e) : c.name ≠ STAR := by
  rw [enum2Base, List.mem_append] at h
  rcases h with hl | hr
  · exact leafConcretes_name_ne_star hl
  · obtain ⟨r', _, hc⟩ := List.mem_flatMap.mp hr
    rw [residueNamed, List.mem_append] at hc
    cases hrow : σ.residue (objNode ⟨dt, on⟩ r') r' with
    | none =>
      rw [hrow] at hc
      rcases hc with hcn | hcu
      · exact absurd hcn List.not_mem_nil
      · exact absurd hcu List.not_mem_nil
    | some res =>
      rw [hrow] at hc
      rcases hc with hcn | hcu
      · exact (hres _ _ _ hrow).1 c hcn
      · exact (hres _ _ _ hrow).2 c hcu

/-- **`enumJob2` is a valid W3c job**, from explicit per-key edge-source facts
    (bare + star-free in-edge sources at the R-node) and residue star-freeness —
    stated state-generically so the projection can instantiate it both at a chain
    state and at the MID state (via the batch transports). -/
theorem w3cJobValid_enumJob2 {S : Schema} {σ : GraphState}
    (hWF : WF S) {dt on R : String} {e : Expr}
    (hlk : S.lookup (dt, R) = some e) (hder : isDerived S (dt, R) = true)
    (hon : on ≠ STAR)
    (hsb : ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.pred = BARE)
    (hsns : ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.name ≠ STAR)
    (hres : ResidueSubjectsStarFree σ) :
    W3cJobValid S (enumJob2 σ dt on R e) := by
  unfold W3cJobValid
  refine ⟨lookup_rel_ne_bare hWF hlk, ?_, ?_, ?_, ?_, ?_, hder, hlk, hon⟩
  · -- cands are bare
    intro c hc
    simp only [enumJob2, List.mem_eraseDups, List.mem_append] at hc
    rcases hc with hcl | hcr
    · rw [List.mem_filter] at hcl; exact eq_of_beq hcl.2
    · rw [edgeHolders, List.mem_map] at hcr
      obtain ⟨ed, hed, hce⟩ := hcr
      rw [List.mem_filter] at hed
      obtain ⟨hedm, hedeq⟩ := hed
      have hb : ed.2 = objNode ⟨dt, on⟩ R := eq_of_beq hedeq
      have hmem : (ed.1, objNode ⟨dt, on⟩ R) ∈ σ.edges := by rw [← hb]; exact hedm
      rw [← hce]
      exact hsb ed.1 hmem
  · -- cands are star-free
    intro c hc
    simp only [enumJob2, List.mem_eraseDups, List.mem_append] at hc
    rcases hc with hcl | hcr
    · exact enum2Base_name_ne_star hres (List.mem_filter.mp hcl).1
    · rw [edgeHolders, List.mem_map] at hcr
      obtain ⟨ed, hed, hce⟩ := hcr
      rw [List.mem_filter] at hed
      obtain ⟨hedm, hedeq⟩ := hed
      have hb : ed.2 = objNode ⟨dt, on⟩ R := eq_of_beq hedeq
      have hmem : (ed.1, objNode ⟨dt, on⟩ R) ∈ σ.edges := by rw [← hb]; exact hedm
      rw [← hce]
      exact hsns ed.1 hmem
  · -- negCands are star-free
    intro c hc
    simp only [enumJob2] at hc
    exact enum2Base_name_ne_star hres (List.mem_filter.mp hc).1
  · -- uposCands are non-bare
    intro c hc
    simp only [enumJob2] at hc
    have hb := (List.mem_filter.mp hc).2
    intro heq; rw [heq] at hb; simp at hb
  · -- uposCands are star-free
    intro c hc
    simp only [enumJob2] at hc
    exact enum2Base_name_ne_star hres (List.mem_filter.mp hc).1

/-! ## `enumJob2D` is `W3cJobValid` — the Direct-arm-widened job (E-chain leg 2) -/

/-- Every `enum2BaseD` member is star-free. The `enum2Base` half is
    `enum2Base_name_ne_star` (residue star-freeness); the Direct-arm half is
    `storedDirectSubjects_name_ne_star`, which is UNCONDITIONAL — leg 1 put the
    faithfulness wildcard filter (Python's `_incoming_concretes` / upos-loop
    `n.wildcard != ''` skips) inside `storedDirectSubjects` itself. So the widened
    enumeration needs NO new hypothesis here. -/
theorem enum2BaseD_name_ne_star {σ : GraphState} {T : Store} {dt on R : String}
    {e : Expr} {c : SubjectRef} (hres : ResidueSubjectsStarFree σ)
    (h : c ∈ enum2BaseD σ T dt on R e) : c.name ≠ STAR := by
  rw [enum2BaseD, List.mem_append] at h
  rcases h with hl | hr
  · exact enum2Base_name_ne_star hres hl
  · exact storedDirectSubjects_name_ne_star hr

/-- **`enumJob2D` is a valid W3c job — under EXACTLY the hypotheses `w3cJobValid_enumJob2`
    takes.** This is the leg-2 payoff, and it is why the plan's step-2 decision
    (`ReconcileCorrect.lean::DirectArmsConcrete` *plus* the `storedDirectSubjects` star-filter)
    was the right one: the `storedDirectSubjects` half of the star-freeness hole
    (`HANDOFF.md` Board B1) is closed by the filter alone, with no fragment carry, so this
    lemma needs no `StoreValidRulesD`/`DirectArmsConcrete` premise at all.

    The `edgeHolders` half of the hole is NOT closed here — it is discharged at the call
    sites by `hsns`, which is where `DirectArmsConcrete` earns its keep
    (`CascadeStrataSettle.lean::reachedByW3d2_Rnode_source_name_ne_star_d`). -/
theorem w3cJobValid_enumJob2D {S : Schema} {σ : GraphState} {T : Store}
    (hWF : WF S) {dt on R : String} {e : Expr}
    (hlk : S.lookup (dt, R) = some e) (hder : isDerived S (dt, R) = true)
    (hon : on ≠ STAR)
    (hsb : ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.pred = BARE)
    (hsns : ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.name ≠ STAR)
    (hres : ResidueSubjectsStarFree σ) :
    W3cJobValid S (enumJob2D σ T dt on R e) := by
  -- the `edgeHolders` segment, shared by the bare and star-free cands clauses
  have hedge : ∀ c ∈ edgeHolders σ dt on R,
      ∃ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges ∧ c = nodeSubj x := by
    intro c hc
    rw [edgeHolders, List.mem_map] at hc
    obtain ⟨ed, hed, hce⟩ := hc
    rw [List.mem_filter] at hed
    obtain ⟨hedm, hedeq⟩ := hed
    have hb : ed.2 = objNode ⟨dt, on⟩ R := eq_of_beq hedeq
    exact ⟨ed.1, by rw [← hb]; exact hedm, hce.symm⟩
  -- the fresh-Direct segment sits inside `storedDirectSubjects`
  have hfresh : ∀ c ∈ freshDirectCands σ T dt on R e,
      c.predicate = BARE ∧ c ∈ storedDirectSubjects T dt on R e := by
    intro c hc
    rw [freshDirectCands, List.mem_filter] at hc
    exact ⟨(of_decide_eq_true hc.2).1, hc.1⟩
  unfold W3cJobValid
  refine ⟨lookup_rel_ne_bare hWF hlk, ?_, ?_, ?_, ?_, ?_, hder, hlk, hon⟩
  · -- cands are bare
    intro c hc
    simp only [enumJob2D, List.mem_eraseDups, List.mem_append] at hc
    rcases hc with (hcl | hcm) | hcr
    · rw [List.mem_filter] at hcl; exact eq_of_beq hcl.2
    · exact (hfresh c hcm).1
    · obtain ⟨x, hx, hce⟩ := hedge c hcr
      rw [hce]; exact hsb x hx
  · -- cands are star-free
    intro c hc
    simp only [enumJob2D, List.mem_eraseDups, List.mem_append] at hc
    rcases hc with (hcl | hcm) | hcr
    · exact enum2Base_name_ne_star hres (List.mem_filter.mp hcl).1
    · exact storedDirectSubjects_name_ne_star (hfresh c hcm).2
    · obtain ⟨x, hx, hce⟩ := hedge c hcr
      rw [hce]; exact hsns x hx
  · -- negCands are star-free
    intro c hc
    simp only [enumJob2D] at hc
    exact enum2BaseD_name_ne_star hres (List.mem_filter.mp hc).1
  · -- uposCands are non-bare
    intro c hc
    simp only [enumJob2D] at hc
    have hb := (List.mem_filter.mp hc).2
    intro heq; rw [heq] at hb; simp at hb
  · -- uposCands are star-free
    intro c hc
    simp only [enumJob2D] at hc
    exact enum2BaseD_name_ne_star hres (List.mem_filter.mp hc).1

/-! ## The per-round enumerated job lists -/

/-- The enumerated job list for a key set (jobs enumerated at `σe` — round 1 the
    leg start, round 2 the MID state).

    **E-chain leg 2 (2026-08-04): this now enumerates `enumJob2D`, and therefore takes the
    `Store`.** The Direct-arm-widened job needs `T` because a stored Direct-arm grant on a
    derived key is a candidate that lives in the FIXED store, not in any mutating operand
    residue (`CascadeStrataEnum.lean`'s leg-5c note). The change is **behaviourally
    identical on the `ComputedOnly` scope** — `enumJob2D_eq_enumJob2`, a theorem, not a
    comment — which is what keeps the graph-state conformance goldens honest across it.

    `sc` is the round's scope (`TK-349`): the enumeration itself is unchanged, and each job
    keeps the candidates in scope (`W3cJob.restrict`). It is ONE scope for the round, not one
    per key: with a scope per key, two edges removed in one transaction can each hide the
    path the other one's key needs, and a revoked subject keeps its access
    (`ScopeWitness.lean::per_key_is_unsound`). -/
def enumJobs2At (S : Schema) (T : Store) (σe : GraphState) (sc : Scope)
    (keys : List (String × String × String)) : List W3cJob :=
  keys.filterMap (fun k =>
    (S.lookup (k.1, k.2.1)).map (fun e => (enumJob2D σe T k.1 k.2.2 k.2.1 e).restrict sc))

/-- Every declared key has an enumerated job (coverage by construction). -/
theorem enumJobs2At_cover {S : Schema} {T : Store} {σe : GraphState} {sc : Scope}
    {keys : List (String × String × String)}
    (hk : ∀ k ∈ keys, ∃ e, S.lookup (k.1, k.2.1) = some e) :
    ∀ k ∈ keys, ∃ j ∈ enumJobs2At S T σe sc keys, j.key = k := by
  intro k hkm
  obtain ⟨e, hlk⟩ := hk k hkm
  refine ⟨(enumJob2D σe T k.1 k.2.2 k.2.1 e).restrict sc, ?_, W3cJob.restrict_key _ sc⟩
  refine List.mem_filterMap.mpr ⟨k, hkm, ?_⟩
  rw [hlk]; rfl

/-- Every enumerated job's key is in the key set (scope by construction). -/
theorem enumJobs2At_scope {S : Schema} {T : Store} {σe : GraphState} {sc : Scope}
    {keys : List (String × String × String)} :
    ∀ j ∈ enumJobs2At S T σe sc keys, j.key ∈ keys := by
  intro j hj
  rw [enumJobs2At, List.mem_filterMap] at hj
  obtain ⟨k, hk, hfk⟩ := hj
  obtain ⟨e, _, hje⟩ := Option.map_eq_some_iff.mp hfk
  rw [← hje, W3cJob.restrict_key]
  exact hk

/-- Every enumerated job carries the round's scope, and its candidates are in it. -/
theorem enumJobs2At_inScope {S : Schema} {T : Store} {σe : GraphState} {sc : Scope}
    {keys : List (String × String × String)} :
    ∀ j ∈ enumJobs2At S T σe sc keys, j.scope = sc ∧ j.InScope := by
  intro j hj
  rw [enumJobs2At, List.mem_filterMap] at hj
  obtain ⟨k, _, hfk⟩ := hj
  obtain ⟨e, _, hje⟩ := Option.map_eq_some_iff.mp hfk
  rw [← hje]
  exact ⟨W3cJob.restrict_scope rfl sc, W3cJob.restrict_inScope rfl sc⟩

theorem nodup_eraseDups_key : ∀ (n : Nat) (l : List (String × String × String)),
    l.length ≤ n → l.eraseDups.Nodup := by
  intro n
  induction n with
  | zero =>
    intro l hl
    rw [List.length_eq_zero_iff.mp (Nat.le_zero.mp hl)]
    simp
  | succ n ih =>
    intro l hl
    cases l with
    | nil => simp
    | cons a as =>
      rw [List.eraseDups_cons, List.nodup_cons]
      refine ⟨?_, ih _ ?_⟩
      · rw [List.mem_eraseDups, List.mem_filter]
        rintro ⟨_, h⟩
        simp at h
      · exact Nat.le_trans (List.length_filter_le _ as) (Nat.le_of_succ_le_succ hl)

/-- One job per key (`cascadeKeysAbove` is deduplicated, as Python's key set is). -/
theorem enumJobs2At_pairwise {S : Schema} {T : Store} {σe σk : GraphState} {sc : Scope}
    {n : Nat} : (enumJobs2At S T σe sc (cascadeKeysAbove S σk n)).Pairwise
      (fun j j' => j.key ≠ j'.key) := by
  rw [enumJobs2At, List.pairwise_filterMap]
  have hnd : (cascadeKeysAbove S σk n).Nodup := by
    unfold cascadeKeysAbove
    exact nodup_eraseDups_key _ _ (Nat.le_refl _)
  refine hnd.imp ?_
  intro k k' hne j hj j' hj'
  obtain ⟨e, _, hje⟩ := Option.map_eq_some_iff.mp hj
  obtain ⟨e', _, hje'⟩ := Option.map_eq_some_iff.mp hj'
  rw [← hje, ← hje', W3cJob.restrict_key, W3cJob.restrict_key]
  exact hne

/-- Every enumerated job is `W3cJobValid`, from per-key edge-source facts at the
    enumeration state. **Hypotheses UNCHANGED by the widening** — the widened
    candidate list's star-freeness is unconditional (leg 1's faithfulness filter inside
    `storedDirectSubjects`), so this needs no `StoreValidRulesD`/`DirectArmsConcrete`
    carry. -/
theorem enumJobs2At_valid {S : Schema} {T : Store} {σe : GraphState} {sc : Scope}
    {keys : List (String × String × String)} (hWF : WF S)
    (hprops : ∀ k ∈ keys, isDerived S (k.1, k.2.1) = true ∧ k.2.2 ≠ STAR)
    (hedge : ∀ k ∈ keys,
      (∀ x, (x, objNode ⟨k.1, k.2.2⟩ k.2.1) ∈ σe.edges → x.pred = BARE) ∧
      (∀ x, (x, objNode ⟨k.1, k.2.2⟩ k.2.1) ∈ σe.edges → x.name ≠ STAR))
    (hres : ResidueSubjectsStarFree σe) :
    ∀ j ∈ enumJobs2At S T σe sc keys, W3cJobValid S j := by
  intro j hj
  rw [enumJobs2At, List.mem_filterMap] at hj
  obtain ⟨k, hk, hfk⟩ := hj
  obtain ⟨e, hlk, hje⟩ := Option.map_eq_some_iff.mp hfk
  obtain ⟨hder, hon⟩ := hprops k hk
  obtain ⟨hsb, hsns⟩ := hedge k hk
  rw [← hje]
  exact (w3cJobValid_enumJob2D hWF hlk hder hon hsb hsns hres).restrict sc

/-- The ROUND-1 enumerated jobs: the frontier keys above the stored watermark,
    enumerated at the leg-start state, each scoped to the round's changed subjects (round 1 of
    `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade`'s `for _ in range(rounds)`
    loop). -/
def enumJobs2R1 (S : Schema) (T : Store) (σ : GraphState) : List W3cJob :=
  enumJobs2At S T σ (σ.roundScope σ.watermark) (cascadeKeysAbove S σ σ.watermark)

/-- The ROUND-2 enumerated jobs: the keys of the rows round 1 emitted, enumerated
    at the MID state (round 2 reads the graph as round 1 left it) and scoped by those rows,
    each of which carries the scope of the job that emitted it. -/
def enumJobs2R2 (S : Schema) (T : Store) (σ : GraphState) : List W3cJob :=
  enumJobs2At S T (reconcileJobsLR S T σ (enumJobs2R1 S T σ))
    ((reconcileJobsLR S T σ (enumJobs2R1 S T σ)).roundScope (σ.frontierMax σ.watermark))
    (cascadeKeysAbove S (reconcileJobsLR S T σ (enumJobs2R1 S T σ))
      (σ.frontierMax σ.watermark))

/-! ## The fully-operational two-round scheduler closure -/

/-- **`ReachedByW3d2E`** — the two-stratum interleaved scheduler closure with
    FULLY-OPERATIONAL cascade legs: each cascade runs the canonical per-round
    `enumJobs2R1`/`enumJobs2R2` lists read off the state. No `W3cJobValid` /
    cover / scope / coverage hypotheses — they are theorems of the enumeration. -/
inductive ReachedByW3d2E : GraphState → Schema → Store → Prop where
  | empty (S : Schema) : ReachedByW3d2E (emptyState S) S []
  | write {σ : GraphState} {S : Schema} {T : Store} (t : Tuple)
      (hadm : FoldAdmitsBridged σ (rewriteClosureL S (rawWriteTuples S t)))
      (hprev : ReachedByW3d2E σ S T) :
      ReachedByW3d2E (σ.writeLoggedRules S t) S (t :: T)
  | remove {σ : GraphState} {S : Schema} {T : Store} (t : Tuple)
      (hadm : RemoveAdmits σ T t) (hdrain : cascadeKeys S σ = [])
      (hSVT : StoreValidRules S T) (hBST : BareStarStore T) (hTST : TtuStarFree S T)
      (htermT : ∀ dt R, isDerived S (dt, R) = true → NoTtuTarget S R ∧ NoStoreSubjectR T R)
      (hprev : ReachedByW3d2E σ S T) :
      ReachedByW3d2E (σ.removeLoggedRules S t) S (T.erase t)
  -- hSVT/hBST/hTST/htermT: the pre-remove store T was validly built. FAITHFUL — Python's
  -- TupleSource.remove (src/zanzibar/connectedstore/source.py) only retracts admission-validated tuples
  -- (validate_write_identifiers + matching Direct arm = StoreValidRules); the star/ttu/term
  -- conditions are the W4Fragment carries graph_correct already assumes about the store.
  -- hdrain: Python drains the view between applied log rows (cascadeKeys non-monotone under
  -- retraction, so remove-from-undrained is unfaithful and would break reachedByW3d2C_settled).
  | cascade {σ : GraphState} {S : Schema} {T : Store}
      (hprev : ReachedByW3d2E σ S T) :
      ReachedByW3d2E (runCascade2 S T σ (enumJobs2R1 S T σ) (enumJobs2R2 S T σ)) S T

/-- **Every fully-operational W3d-2 state carries its schema.** The E-chain twin of
    `CascadeStrata.lean::reachedByW3d2_schema`; same four-constructor induction, and
    the cascade leg differs only in that the job lists are the canonical enumerations
    read off the state rather than arbitrary `jobs1`/`jobs2` (`runCascade2` is applied
    to both the same way, so the `split` is unchanged).

    Owed by the fence layer: `GraphModel.checkPublic` reads `σ.schema` (faithful to
    Python, which reads `self.schema_info`), while the headline hypotheses are stated
    over `S` -- this is the lemma that lets one be rewritten into the other. No prior
    session costed it; the W3d-2 form existed but the E form did not. -/
theorem reachedByW3d2E_schema {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2E σ S T) : σ.schema = S := by
  induction h with
  | empty S => rfl
  | @write σp S T t _ _ ih =>
    show (σp.writeLoggedRules S t).schema = S
    rw [(writeLoggedRules_evalEq (EvalEq.refl σp) S t).schema, writeRulesRaw_schema, ih]
  | @remove σp S T t _ _ _ _ _ _ _ ih =>
    show (σp.removeLoggedRules S t).schema = S
    rw [removeLoggedRules_schema, ih]
  | @cascade σp S T _ ih =>
    show (runCascade2 S T σp (enumJobs2R1 S T σp) (enumJobs2R2 S T σp)).schema = S
    unfold runCascade2
    split
    · show (reconcileJobsLR S T (reconcileJobsLR S T σp (enumJobs2R1 S T σp))
        (enumJobs2R2 S T σp)).schema = S
      rw [reconcileJobsLR_schema, reconcileJobsLR_schema, ih]
    · exact ih

/-! ## The canonical batches are valid, so an E-state is a W3d-2 state -/

/-- Round 1's canonical jobs are valid: per-key edge facts at the leg start. -/
theorem enumJobs2R1_valid_d {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2 σ S T) (hWF : WF S)
    (hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e)
    (hDAC : DirectArmsConcrete S) (hSV : StoreValidRulesD S T) :
    ∀ j ∈ enumJobs2R1 S T σ, W3cJobValid S j := by
  refine enumJobs2At_valid hWF ?_ ?_ (reachedByW3d2_residueStarFree h)
  · intro k hk
    obtain ⟨hd, _, hon⟩ := mem_cascadeKeysAbove_props hk
    exact ⟨hd, hon⟩
  · intro k hk
    obtain ⟨hd, _, _⟩ := mem_cascadeKeysAbove_props hk
    exact ⟨reachedByW3d2_Rnode_source_bare_d h hWF hd hDAB hSV,
      reachedByW3d2_Rnode_source_name_ne_star_d h hWF hd hDAB hDAC hSV⟩

/-- Round 2's canonical jobs are valid: the same facts, transported to the MID state. -/
theorem enumJobs2R2_valid_d {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2 σ S T) (hWF : WF S)
    (hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e)
    (hDAC : DirectArmsConcrete S) (hSV : StoreValidRulesD S T) :
    ∀ j ∈ enumJobs2R2 S T σ, W3cJobValid S j := by
  have hjv1 := enumJobs2R1_valid_d h hWF hDAB hDAC hSV
  refine enumJobs2At_valid hWF ?_ ?_
    (residueSubjectsStarFree_reconcileJobsLR _ σ hjv1 (reachedByW3d2_residueStarFree h))
  · intro k hk
    obtain ⟨hd, _, hon⟩ := mem_cascadeKeysAbove_props hk
    exact ⟨hd, hon⟩
  · intro k hk
    obtain ⟨hd, _, _⟩ := mem_cascadeKeysAbove_props hk
    exact ⟨reconcileJobsLR_source_bare hjv1
        (reachedByW3d2_Rnode_source_bare_d h hWF hd hDAB hSV),
      reconcileJobsLR_source_name_ne_star hjv1
        (reachedByW3d2_Rnode_source_name_ne_star_d h hWF hd hDAB hDAC hSV)⟩

/-- **The structural half of the projection**: an operational state is a W3d-2 state. No
    coverage, so none of the premises the settledness argument needs. -/
theorem reachedByW3d2E_toW3d2_d {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2E σ S T) :
    WF S →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e) →
    DirectArmsConcrete S → StoreValidRulesD S T → ReachedByW3d2 σ S T := by
  induction h with
  | empty S => intro _ _ _ _; exact ReachedByW3d2.empty S
  | @write σp S T t hadm _ ih =>
    intro hWF hDAB hDAC hSV
    exact ReachedByW3d2.write t hadm
      (ih hWF hDAB hDAC (fun t' ht' => hSV t' (List.mem_cons_of_mem _ ht')))
  | @remove σp S T t hadm hdrain hSVT hBST hTST htermT _ ih =>
    intro hWF hDAB hDAC _
    exact ReachedByW3d2.remove t hadm hdrain hSVT hBST hTST htermT
      (ih hWF hDAB hDAC (storeValidRulesD_of_storeValidRules_directArmsBare hSVT hDAB))
  | @cascade σp S T _ ih =>
    intro hWF hDAB hDAC hSV
    have hp := ih hWF hDAB hDAC hSV
    exact ReachedByW3d2.cascade _ _
      (enumJobs2R1_valid_d hp hWF hDAB hDAC hSV) (enumJobs2R2_valid_d hp hWF hDAB hDAC hSV)
      (enumJobs2At_cover (fun k hk => (mem_cascadeKeysAbove_props hk).2.1))
      enumJobs2At_scope
      (enumJobs2At_cover (fun k hk => (mem_cascadeKeysAbove_props hk).2.1))
      enumJobs2At_scope
      hp

/-! ## Coverage of a scoped canonical job -/

/-- **The canonical job restricted to the round's scope is covered**: inside the scope by
    the enumeration, outside it because the key was right there already (`hk`). -/
theorem w3dJobCovered_restrict_enumJob2D {S : Schema} {T : Store} {σ : GraphState}
    {dt on R : String} {e : Expr} (hcd : ComputedOrDirect e) (hba : DirectArmsBare e)
    (hcl : ∀ ed ∈ σ.edges, ed.1 ∈ σ.nodes ∧ ed.2 ∈ σ.nodes) (hon : on ≠ STAR)
    (hbridge : ∀ s' : SubjectRef, (s'.name = STAR → s'.predicate = BARE) →
      σ.checkFnR T s' dt on R e = sem S T ⟨s', R, ⟨dt, on⟩⟩)
    (hcovDecl : ∀ sh : Shape, σ.checkFnR T (starSubj sh) dt on R e = true →
      sh ∈ declaredWildcardShapes S)
    (hWSb : ∀ sh ∈ declaredWildcardShapes S, sh.2 = BARE) (sc : Scope)
    (hk : ∀ A, sc = some A → KeyOK S σ dt on R (fun s => σ.checkFnR T s dt on R e) A) :
    W3dJobCovered S T σ ((enumJob2D σ T dt on R e).restrict sc) :=
  W3dJobCovered.restrict (w3dJobCoverage_enumJob2D hcd hba hcl hon hbridge hcovDecl hWSb)
    rfl sc (fun A hA => (hk A hA).transfer (OffEq.refl A σ)
      (fun sh hsh => (hbridge (starSubj sh) (fun _ => hWSb sh hsh)).symm)
      (fun s hs _ => (hbridge s (fun hx => absurd hx hs)).symm))

theorem W3dJobOpsSettled.of_restrict {S : Schema} {T : Store} {σ : GraphState} {j : W3cJob}
    {sc : Scope} (h : W3dJobOpsSettled S T σ (j.restrict sc)) : W3dJobOpsSettled S T σ j := by
  cases sc <;> exact h

/-- **The projection carries the scope invariant along** (`TK-349`). A scoped round is
    covered only because everyone outside its scope was already right (`OffScopeOK`), and
    that is right after a drained cascade only because the cascade settled every key; so the
    two are one induction. `hNoUD` is here because the settledness of the coverage chain
    needs it (`CascadeStrataResettle.lean::reachedByW3d2C_settled_d`). -/
theorem reachedByW3d2E_toC_offScope_d {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2E σ S T) :
    WF S → TtuTuplesetsDirect S → NodupKeys S → RewriteRanked S →
    RewriteMatchDeclared S → Stratifiable S →
    TtuTargetsSat S NotLeafName → DirectRestrictionsNotLeaf S →
    LeafScope S →
    ComputedRefsNotLeaf S →
    NoBridgedDerived S →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOrDirect e) →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e) →
    DirectArmsConcrete S →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' → ComputedOnly e') →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' →
          ∀ r'' ∈ computedRefs e', isDerived S (dt, r'') = false) →
    (∀ sh ∈ declaredWildcardShapes S, sh.2 = BARE) →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      exprDirects e = []) →
    StoreValidRulesD S T → BareStarStore T → TtuStarFree S T →
    (∀ dt R, isDerived S (dt, R) = true → NoTtuTarget S R ∧ NoStoreSubjectR T R) →
    ReachedByW3d2C σ S T ∧ OffScopeOK S T σ := by
  induction h with
  | empty S =>
    intro hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC hCOop hLU2 hWSbare
      hNoUD hSV hBS hTS hterm
    exact ⟨ReachedByW3d2C.empty S,
      offScopeOK_of_drained hWF hTT hNK hR hSV hBS hTS hMatch hStrat hQ hDR hLS hcr hNBD
        hterm hCD hDAB hCOop hLU2 hWSbare hNoUD (ReachedByW3d2C.empty S) rfl⟩
  | @write σp S T t hadm hprev ih =>
    intro hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC hCOop hLU2 hWSbare
      hNoUD hSV hBS hTS hterm
    have hSVw : StoreValidRulesD S T := fun t' ht' => hSV t' (List.mem_cons_of_mem _ ht')
    have hBSw : BareStarStore T := fun t' ht' => hBS t' (List.mem_cons_of_mem _ ht')
    have hTSw : TtuStarFree S T := fun t' ht' => hTS t' (List.mem_cons_of_mem _ ht')
    have htermw : ∀ dt R, isDerived S (dt, R) = true →
        NoTtuTarget S R ∧ NoStoreSubjectR T R :=
      fun dt R hd => ⟨(hterm dt R hd).1,
        fun t' ht' => (hterm dt R hd).2 t' (List.mem_cons_of_mem _ ht')⟩
    obtain ⟨hC, hO⟩ := ih hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC
      hCOop hLU2 hWSbare hNoUD hSVw hBSw hTSw htermw
    have hW := reachedByW3d2C_toW3d2 hC
    exact ⟨ReachedByW3d2C.write t hadm hC,
      offScopeOK_write hadm (reachedByW3d2_schema hW) (reachedByW3d2_edgesClosed hW)
        (reachedByW3d2_edgesClosed (ReachedByW3d2.write t hadm hW)) hCD hDAB hSV hO⟩
  | @remove σp S T t hadm hdrain hSVT hBST hTST htermT hprev ih =>
    intro hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC hCOop hLU2 hWSbare
      hNoUD _hSV _hBS _hTS _hterm
    -- the pre-remove store's PLAIN validity is a `ReachedByW3d2E.remove` carry; the `_d`
    -- induction hypothesis wants the widened form, which is strictly weaker
    have hSVDT : StoreValidRulesD S T :=
      storeValidRulesD_of_storeValidRules_directArmsBare hSVT hDAB
    obtain ⟨hC, hO⟩ := ih hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC
      hCOop hLU2 hWSbare hNoUD hSVDT hBST hTST htermT
    have hW := reachedByW3d2C_toW3d2 hC
    exact ⟨ReachedByW3d2C.remove t hadm hdrain hSVT hBST hTST htermT hC,
      offScopeOK_remove hadm (reachedByW3d2_edgesClosed hW)
        (reachedByW3d2_edgesClosed
          (ReachedByW3d2.remove t hadm hdrain hSVT hBST hTST htermT hW))
        hCD hDAB hNoUD hSVT hO⟩
  | @cascade σp S T hprev ih =>
    intro hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC hCOop hLU2 hWSbare
      hNoUD hSV hBS hTS hterm
    obtain ⟨hC, hO⟩ := ih hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC
      hCOop hLU2 hWSbare hNoUD hSV hBS hTS hterm
    have hW3d2 : ReachedByW3d2 σp S T := reachedByW3d2C_toW3d2 hC
    have hjv1 := enumJobs2R1_valid_d hW3d2 hWF hDAB hDAC hSV
    have hjv2 := enumJobs2R2_valid_d hW3d2 hWF hDAB hDAC hSV
    -- MID-state facts, transported through the round-1 batch
    have hσS : σp.schema = S := reachedByW3d2_schema hW3d2
    have hσmidS : (reconcileJobsLR S T σp (enumJobs2R1 S T σp)).schema = S := by
      rw [reconcileJobsLR_schema]; exact hσS
    have hclp := reachedByW3d2_edgesClosed hW3d2
    have hclmid : ∀ ab ∈ (reconcileJobsLR S T σp (enumJobs2R1 S T σp)).edges,
        ab.1 ∈ (reconcileJobsLR S T σp (enumJobs2R1 S T σp)).nodes ∧
        ab.2 ∈ (reconcileJobsLR S T σp (enumJobs2R1 S T σp)).nodes :=
      edgesClosed_reconcileJobsLR _ σp hclp
    have htb : ∀ a b, (a, b) ∈ σp.edges → b.pred ≠ BARE :=
      reachedByW3d2_edge_target_ne_bare_d hW3d2 hWF hDAB hSV
    -- the shadow's σ0 is admitted over the FILTERED store `T↾U`: on the Direct-arm
    -- fragment a stored derived-key grant that is also excluded breaks `sub` at the
    -- full store (the 2026-07-20b kill), so `_filt` is the only route that composes
    obtain ⟨σ0, h0, hsh⟩ :=
      reachedByW3d2_shadow_d hW3d2 hNK hCD hDAB hSV hterm hWF hBS hQ hDR hLS hMatch
        hNBD hTT hTS
    have hunt : ∀ a b, (a, b) ∈ σ0.edges → isDerived S (b.type, b.pred) = false :=
      reachedByRulesAdmitted_untStore_edge_untainted
        (fun t' ht' => by simpa using List.of_mem_filter ht') h0
    have hshmid : UntaintedShadow S (reconcileJobsLR S T σp (enumJobs2R1 S T σp)) σ0 :=
      untaintedShadow_reconcileJobsLR_d (T := T) (enumJobs2R1 S T σp) σp σ0 hsh hunt hjv1
    -- round-1 CONDITIONAL coverage: the routed `_filt` leg context at the leg start, and
    -- the scope invariant for the subjects round 1 leaves alone.
    have hcovg1 : ∀ j ∈ enumJobs2R1 S T σp, W3dJobOpsSettled S T σp j →
        W3dJobCovered S T σp j := by
      intro j hj hops
      rw [enumJobs2R1, enumJobs2At, List.mem_filterMap] at hj
      obtain ⟨k, hk, hfk⟩ := hj
      obtain ⟨e, hlk, hje⟩ := Option.map_eq_some_iff.mp hfk
      obtain ⟨hder, _, hon⟩ := mem_cascadeKeysAbove_props hk
      rw [← hje] at hops ⊢
      have hcd := hCD _ _ _ hlk hder
      have hba := hDAB _ _ _ hlk hder
      have hopsC : ∀ r' ∈ computedRefs e, isDerived S (k.1, r') = true →
          SettledKey S T σp k.1 k.2.2 r' ∧ CompleteKey S T σp k.1 k.2.2 r' ∧
          (∀ u, NReaches σp.edges u (objNode ⟨k.1, k.2.2⟩ r') →
            (u, objNode ⟨k.1, k.2.2⟩ r') ∈ σp.edges) := by
        intro r' hr' hd'
        obtain ⟨hset, hcomp⟩ := hops.of_restrict r' hr' hd'
        exact ⟨hset, hcomp,
          fun u hu => reachedByW3d2_reach_collapse_root_d hWF hDAB hSV hd' hW3d2 hu⟩
      obtain ⟨hbridge, hcovDecl⟩ := w3d2_leg_context_d_filt hWF hTT hNK hR hSV hBS hTS
        hMatch hStrat hterm hWSbare h0 hsh hσS hcr hNBD hlk hder hcd hba hon
        (hCOop _ _ _ hlk hder) (hLU2 _ _ _ hlk hder) hopsC
      exact w3dJobCovered_restrict_enumJob2D hcd hba hclp hon hbridge hcovDecl hWSbare _
        (fun A hA => hO.round1 hA hlk hder hon)
    -- round-2 CONDITIONAL coverage: the routed `_filt` leg context at the MID state
    have hcovg2 : ∀ j ∈ enumJobs2R2 S T σp,
        W3dJobOpsSettled S T (reconcileJobsLR S T σp (enumJobs2R1 S T σp)) j →
        W3dJobCovered S T (reconcileJobsLR S T σp (enumJobs2R1 S T σp)) j := by
      intro j hj hops
      rw [enumJobs2R2, enumJobs2At, List.mem_filterMap] at hj
      obtain ⟨k, hk, hfk⟩ := hj
      obtain ⟨e, hlk, hje⟩ := Option.map_eq_some_iff.mp hfk
      obtain ⟨hder, _, hon⟩ := mem_cascadeKeysAbove_props hk
      rw [← hje] at hops ⊢
      have hcd := hCD _ _ _ hlk hder
      have hba := hDAB _ _ _ hlk hder
      have hLU2e := hLU2 _ _ _ hlk hder
      have hCOope := hCOop _ _ _ hlk hder
      -- the operand baseline with the reach collapse at MID
      have hopsC : ∀ r' ∈ computedRefs e, isDerived S (k.1, r') = true →
          SettledKey S T (reconcileJobsLR S T σp (enumJobs2R1 S T σp)) k.1 k.2.2 r' ∧
          CompleteKey S T (reconcileJobsLR S T σp (enumJobs2R1 S T σp)) k.1 k.2.2 r' ∧
          (∀ u, NReaches (reconcileJobsLR S T σp (enumJobs2R1 S T σp)).edges u
              (objNode ⟨k.1, k.2.2⟩ r') →
            (u, objNode ⟨k.1, k.2.2⟩ r')
              ∈ (reconcileJobsLR S T σp (enumJobs2R1 S T σp)).edges) := by
        intro r' hr' hd'
        obtain ⟨hset, hcomp⟩ := hops.of_restrict r' hr' hd'
        refine ⟨hset, hcomp, ?_⟩
        intro u hu
        exact reconcileJobsLR_reach_collapse hjv1 htb
          (reachedByW3d2_Rnode_source_bare_d hW3d2 hWF hd' hDAB hSV) hu
      obtain ⟨hbridge, hcovDecl⟩ := w3d2_leg_context_d_filt hWF hTT hNK hR hSV hBS hTS
        hMatch hStrat hterm hWSbare h0 hshmid hσmidS hcr hNBD hlk hder hcd hba hon hCOope hLU2e
        hopsC
      -- a round-2 key means round 1 emitted a row, so it ran a job
      have hne : enumJobs2R1 S T σp ≠ [] := by
        intro h1
        rw [h1] at hk
        unfold cascadeKeysAbove at hk
        rw [List.mem_eraseDups] at hk
        obtain ⟨d, hd, _⟩ := List.mem_flatMap.mp hk
        obtain ⟨hdm, hgt⟩ := List.mem_filter.mp hd
        exact absurd (σp.outbox_le_frontierMax σp.watermark d hdm)
          (Nat.not_le.mpr (of_decide_eq_true hgt))
      exact w3dJobCovered_restrict_enumJob2D hcd hba hclmid hon hbridge hcovDecl hWSbare _
        (fun A hA => hO.round2 hne enumJobs2At_inScope (σp.frontierMax_le σp.watermark)
          hclp hclmid hA hlk hder hon)
    have hC' : ReachedByW3d2C
        (runCascade2 S T σp (enumJobs2R1 S T σp) (enumJobs2R2 S T σp)) S T :=
      ReachedByW3d2C.cascade (enumJobs2R1 S T σp) (enumJobs2R2 S T σp)
        hjv1 hjv2
        (enumJobs2At_cover (fun k hk => (mem_cascadeKeysAbove_props hk).2.1))
        enumJobs2At_scope
        (enumJobs2At_cover (fun k hk => (mem_cascadeKeysAbove_props hk).2.1))
        enumJobs2At_scope
        enumJobs2At_pairwise enumJobs2At_pairwise
        hcovg1 hcovg2
        hC
    -- the cascade drained, so nothing is left dirty
    have hq := cascade2_drains hterm hNBD
      (leafTtuTargetsUnderived_of_computedOrDirect hNK hCD) hLU2 hjv1 hjv2
      enumJobs2At_scope hW3d2
    have hkeys : cascadeKeys S
        (runCascade2 S T σp (enumJobs2R1 S T σp) (enumJobs2R2 S T σp)) = [] :=
      cascadeKeys_nil_of_quiescent S hq
    exact ⟨hC', offScopeOK_of_drained hWF hTT hNK hR hSV hBS hTS hMatch hStrat hQ hDR hLS hcr
      hNBD hterm hCD hDAB hCOop hLU2 hWSbare hNoUD hC' hkeys⟩

/-- **The projection `ReachedByW3d2E ⇒ ReachedByW3d2C`, Direct-arm form** — the `_d`
    core of `reachedByW3d2E_toC` (E-chain widening leg 4). Same packaging as the
    untainted original, with every input swapped for the `_d`/`_filt` form legs 1–3
    landed. Four substitutions carry the widening:

    * schema-wide `ComputedOnly` (`hCO`) gives way to `hCD`/`hDAB`
      (`ComputedOrDirect` + `DirectArmsBare`) plus the per-key operand-only `hCOop`.
      That asymmetry IS the widening: a derived def's own expression may carry a
      `Direct` arm while its operands stay untainted.
    * `StoreValidRules` gives way to `StoreValidRulesD` — the admission that actually
      admits a Direct-arm write (`W4WitnessDirect.outside_old_admission` machine-checks
      that the plain form REJECTS such a store).
    * `DirectArmsConcrete S` (`hDAC`, leg 1) is the new fragment carry, needed only by
      `reachedByW3d2_Rnode_source_name_ne_star_d` — it is what keeps `enumJob2D`'s
      extra candidates star-free. The scope-carry paragraph lives on
      `DirectArmsConcrete`'s docstring.
    * the round-1 coverage discharge is `w3dJobCoverage_enumJob2D` (leg 3) with
      NO `enumJob2D_eq_enumJob2` rewrite — `enumJob2D`'s extra candidates are now
      covered on their own terms rather than collapsed away. Round 2 routes through
      `w3d2_leg_context_d_filt`, whose σ0 is over the FILTERED store `T↾U` because
      that is what `reachedByW3d2_shadow_d` produces; the full-store `_d` pair is
      jointly unsatisfiable here (the 2026-07-20b kill).

    The `remove` case is unchanged in strength: `ReachedByW3d2E.remove` carries plain
    `StoreValidRules` for its pre-store, converted by
    `storeValidRulesD_of_storeValidRules_directArmsBare`.

    Since `TK-349` a round is scoped, and its coverage needs the chain invariant
    `OffScopeOK`: this is the first half of `reachedByW3d2E_toC_offScope_d`, and it takes
    that induction's `hNoUD` (`exprDirects e = []` on derived defs, a `W4Fragment` field).

    Non-vacuity is NOT established by this declaration compiling — a `_d` packaging
    with jointly unsatisfiable premises compiles, audits clean and passes every pin.
    `W4WitnessDirect.toC_applies` is the instrument. -/
theorem reachedByW3d2E_toC_d {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2E σ S T) :
    WF S → TtuTuplesetsDirect S → NodupKeys S → RewriteRanked S →
    RewriteMatchDeclared S → Stratifiable S →
    TtuTargetsSat S NotLeafName → DirectRestrictionsNotLeaf S →
    LeafScope S →
    ComputedRefsNotLeaf S →
    NoBridgedDerived S →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOrDirect e) →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e) →
    DirectArmsConcrete S →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' → ComputedOnly e') →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' →
          ∀ r'' ∈ computedRefs e', isDerived S (dt, r'') = false) →
    (∀ sh ∈ declaredWildcardShapes S, sh.2 = BARE) →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      exprDirects e = []) →
    StoreValidRulesD S T → BareStarStore T → TtuStarFree S T →
    (∀ dt R, isDerived S (dt, R) = true → NoTtuTarget S R ∧ NoStoreSubjectR T R) →
    ReachedByW3d2C σ S T := by
  intro hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC hCOop hLU2 hWSbare
    hNoUD hSV hBS hTS hterm
  exact (reachedByW3d2E_toC_offScope_d h hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD
    hCD hDAB hDAC hCOop hLU2 hWSbare hNoUD hSV hBS hTS hterm).1

/-- **The projection `ReachedByW3d2E ⇒ ReachedByW3d2C`.** Per cascade leg:
    validity/cover/scope structurally; round-1 CONDITIONAL coverage via
    `w3dJobCoverage_enumJob2_state` at the leg start (the `W3dJobOpsSettled`
    baseline is exactly its `hsettledOps`); round-2 conditional coverage via the
    routed leg context at the MID state (shadow, closedness, edge discipline, and
    the reach collapse all transported through the round-1 batch). Store
    hypotheses weaken along write prefixes.

    Since leg 4 this is the `ComputedOnly` WRAPPER over the `_d` core
    `reachedByW3d2E_toC_d`. Statement byte-identical to HEAD; the four widened
    carries are all derived from `hCO`/`hSV`
    (`computedOnly_computedOrDirect` / `computedOnly_directArmsBare` /
    `exprDirectsAll_computedOnly` / `storeValidRulesD_of_storeValidRules_directArmsBare`). -/
theorem reachedByW3d2E_toC {σ : GraphState} {S : Schema} {T : Store}
    (h : ReachedByW3d2E σ S T) :
    WF S → TtuTuplesetsDirect S → NodupKeys S → RewriteRanked S →
    RewriteMatchDeclared S → Stratifiable S →
    TtuTargetsSat S NotLeafName → DirectRestrictionsNotLeaf S →
    LeafScope S →
    ComputedRefsNotLeaf S →
    NoBridgedDerived S →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOnly e) →
    (∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' →
          ∀ r'' ∈ computedRefs e', isDerived S (dt, r'') = false) →
    (∀ sh ∈ declaredWildcardShapes S, sh.2 = BARE) →
    StoreValidRules S T → BareStarStore T → TtuStarFree S T →
    (∀ dt R, isDerived S (dt, R) = true → NoTtuTarget S R ∧ NoStoreSubjectR T R) →
    ReachedByW3d2C σ S T := by
  intro hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCO hLU2 hWSbare hSV hBS hTS hterm
  have hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e :=
    fun dt R e hlk hder => computedOnly_directArmsBare (hCO dt R e hlk hder)
  have hDAC : DirectArmsConcrete S := by
    intro dt R e hlk hder rs hrs
    rw [exprDirectsAll_computedOnly (hCO dt R e hlk hder)] at hrs
    exact absurd hrs List.not_mem_nil
  exact reachedByW3d2E_toC_d h hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD
    (fun dt R e hlk hder => computedOnly_computedOrDirect (hCO dt R e hlk hder))
    hDAB hDAC
    (fun _ _ _ _ _ r' _ hd' e' hlk' => hCO _ r' e' hlk' hd')
    hLU2 hWSbare (fun dt R e hlk hder => exprDirects_computedOnly (hCO dt R e hlk hder))
    (storeValidRulesD_of_storeValidRules_directArmsBare hSV hDAB) hBS hTS
    hterm

/-- **T2b, W3d-2 fragment, UNCONDITIONAL, Direct-arm form (`graph_correct_w3d2E_d`)** —
    `check = sem` at every fully-drained state of the FULLY-OPERATIONAL two-round
    scheduler chain, on the Direct-arm fragment. `graph_correct_w3d2_d` composed with
    `reachedByW3d2E_toC_d`.

    `hNoUD` (`exprDirects e = []` on derived defs — Direct arms only under `inter`/`excl`,
    the canonical `but not`) is what `graph_correct_w3d2_d` needs to scope its `remove` leg,
    and since `TK-349` the projection takes it too. `hDAC` is
    needed here only to reach the projection. -/
theorem graph_correct_w3d2E_d {S : Schema} {T : Store} {σ : GraphState} (q : Query)
    (hWF : WF S) (hTT : TtuTuplesetsDirect S) (hNK : NodupKeys S)
    (hR : RewriteRanked S) (hSV : StoreValidRulesD S T)
    (hBS : BareStarStore T) (hTS : TtuStarFree S T)
    (hMatch : RewriteMatchDeclared S) (hStrat : Stratifiable S)
    (hQ : TtuTargetsSat S NotLeafName) (hDR : DirectRestrictionsNotLeaf S)
    (hLS : LeafScope S)
    (hcr : ComputedRefsNotLeaf S)
    (hNBD : NoBridgedDerived S)
    (hterm : ∀ dt R, isDerived S (dt, R) = true → NoTtuTarget S R ∧ NoStoreSubjectR T R)
    (hCD : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOrDirect e)
    (hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e)
    (hDAC : DirectArmsConcrete S)
    (hCOop : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' → ComputedOnly e')
    (hLU2 : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' →
          ∀ r'' ∈ computedRefs e', isDerived S (dt, r'') = false)
    (hWSbare : ∀ sh ∈ declaredWildcardShapes S, sh.2 = BARE)
    (hNoUD : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      exprDirects e = [])
    (h : ReachedByW3d2E σ S T) (hq : cascadeKeys S σ = [])
    (hqs : q.subject.name = STAR → q.subject.predicate = BARE)
    (hqo : q.object.name ≠ STAR)
    (hql : publicOfLeaf S q.object.type q.relation = none) :
    GraphModel.check σ q = sem S T q :=
  graph_correct_w3d2_d q hWF hTT hNK hR hSV hBS hTS hMatch hStrat hQ hDR hLS hcr hNBD hterm hCD hDAB hCOop
    hLU2 hWSbare hNoUD
    (reachedByW3d2E_toC_d h hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB hDAC hCOop hLU2
      hWSbare hNoUD hSV hBS hTS hterm)
    hq hqs hqo hql

/-- **T2b, W3d-2 fragment, UNCONDITIONAL (`graph_correct_w3d2E`) — `check = sem`
    at every fully-drained state of the FULLY-OPERATIONAL two-round scheduler
    chain.** Identical to `graph_correct_w3d2` but over `ReachedByW3d2E`, whose
    cascade legs carry NO validity/cover/scope/coverage hypotheses — all are
    discharged from state (with the attack-mandated conditional round-1 coverage
    discharged via the operand baseline).

    Since leg 4 this is the `ComputedOnly` WRAPPER over `graph_correct_w3d2E_d`.
    Statement byte-identical to HEAD; every widened carry is derived from `hCO`/`hSV`
    (`hNoUD` via `exprDirects_computedOnly`). -/
theorem graph_correct_w3d2E {S : Schema} {T : Store} {σ : GraphState} (q : Query)
    (hWF : WF S) (hTT : TtuTuplesetsDirect S) (hNK : NodupKeys S)
    (hR : RewriteRanked S) (hSV : StoreValidRules S T)
    (hBS : BareStarStore T) (hTS : TtuStarFree S T)
    (hMatch : RewriteMatchDeclared S) (hStrat : Stratifiable S)
    (hQ : TtuTargetsSat S NotLeafName) (hDR : DirectRestrictionsNotLeaf S)
    (hLS : LeafScope S)
    (hcr : ComputedRefsNotLeaf S)
    (hNBD : NoBridgedDerived S)
    (hterm : ∀ dt R, isDerived S (dt, R) = true → NoTtuTarget S R ∧ NoStoreSubjectR T R)
    (hCO : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOnly e)
    (hLU2 : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ∀ r' ∈ computedRefs e, isDerived S (dt, r') = true →
        ∀ e', S.lookup (dt, r') = some e' →
          ∀ r'' ∈ computedRefs e', isDerived S (dt, r'') = false)
    (hWSbare : ∀ sh ∈ declaredWildcardShapes S, sh.2 = BARE)
    (h : ReachedByW3d2E σ S T) (hq : cascadeKeys S σ = [])
    (hqs : q.subject.name = STAR → q.subject.predicate = BARE)
    (hqo : q.object.name ≠ STAR)
    (hql : publicOfLeaf S q.object.type q.relation = none) :
    GraphModel.check σ q = sem S T q := by
  have hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e :=
    fun dt R e hlk hder => computedOnly_directArmsBare (hCO dt R e hlk hder)
  have hDAC : DirectArmsConcrete S := by
    intro dt R e hlk hder rs hrs
    rw [exprDirectsAll_computedOnly (hCO dt R e hlk hder)] at hrs
    exact absurd hrs List.not_mem_nil
  exact graph_correct_w3d2E_d q hWF hTT hNK hR
    (storeValidRulesD_of_storeValidRules_directArmsBare hSV hDAB) hBS hTS hMatch hStrat hQ hDR hLS
    hcr hNBD
    hterm (fun dt R e hlk hder => computedOnly_computedOrDirect (hCO dt R e hlk hder))
    hDAB hDAC (fun _ _ _ _ _ r' _ hd' e' hlk' => hCO _ r' e' hlk' hd') hLU2 hWSbare
    (fun dt R e hlk hder => exprDirects_computedOnly (hCO dt R e hlk hder))
    h hq hqs hqo hql

end Zanzibar
