import ZanzibarProofs.GraphIndex.CascadeStrata

/-!
# Scoped reconciles: what a pass over some subjects may leave alone (`TK-349`)

The shipped cascade reconciles a derived key for the subjects a round can concern and keeps
the stored verdict of everyone else (`src/zanzibar/graphindex/processor.py::Scope`,
`::DeltaProcessor._reconcile`). This file is the argument that keeping them is right.

* `KeyOK S σ dt on R v A` says the row and the edges at one derived key agree with a verdict
  `v` for every subject outside `A`. `v` is either the routed guard (`checkFnR`, what the
  code computes) or `sem` (what it should mean).
* `OffEq A σ σ'` says two states look the same to every subject outside `A`: same edges out
  of such nodes, same stored row entries about them, same covered shapes.
* `OffEq.check_eq` is the one reachability fact: if nothing outside `A` reaches into `A`,
  the routed `check` of a subject outside `A` is the same in both states.
* `W3dJobCovered` is the coverage a scheduled job owes. An unscoped job owes the old
  whole-object coverage (`CascadeSettle.lean::W3dJobCoverage`); a job scoped to `A` owes the
  same clauses for subjects in `A`, and that the key was already right outside `A`.

The legs that keep `KeyOK` true between cascades are in `CascadeScopeLegs.lean`.
-/

namespace Zanzibar

/-- The stored row, with the missing row read as the empty one (as `probeDerived` does). -/
def GraphState.rowAt (σ : GraphState) (dt on R : String) : Residue :=
  (σ.residue (objNode ⟨dt, on⟩ R) R).getD Residue.empty

/-- The derived key's row and edges agree with the verdict `v` for every subject outside
    `A`; the covered shapes agree outright. -/
def KeyOK (S : Schema) (σ : GraphState) (dt on R : String) (v : SubjectRef → Bool)
    (A : List NodeKey) : Prop :=
  (∀ sh, (σ.rowAt dt on R).stars.contains sh = true ↔
    (sh ∈ declaredWildcardShapes S ∧ v (starSubj sh) = true)) ∧
  (∀ n ∈ (σ.rowAt dt on R).neg, subjNode n ∉ A → n.name ≠ STAR ∧ v n = false) ∧
  (∀ n ∈ (σ.rowAt dt on R).upos, subjNode n ∉ A →
    n.predicate ≠ BARE ∧ n.name ≠ STAR ∧ v n = true) ∧
  (∀ s : SubjectRef, s.predicate = BARE → s.name ≠ STAR → subjNode s ∉ A →
    (subjNode s, objNode ⟨dt, on⟩ R) ∈ σ.edges → v s = true) ∧
  (∀ s : SubjectRef, s.predicate = BARE → s.name ≠ STAR → subjNode s ∉ A → v s = true →
    ¬(s.shape ∈ declaredWildcardShapes S ∧ v (starSubj s.shape) = true) →
    (subjNode s, objNode ⟨dt, on⟩ R) ∈ σ.edges) ∧
  (∀ s : SubjectRef, s.predicate ≠ BARE → s.name ≠ STAR → subjNode s ∉ A → v s = true →
    s ∈ (σ.rowAt dt on R).upos) ∧
  (∀ s : SubjectRef, s.name ≠ STAR → subjNode s ∉ A → s.shape ∈ declaredWildcardShapes S →
    v (starSubj s.shape) = true → v s = false → s ∈ (σ.rowAt dt on R).neg)

/-- A bigger exemption is a weaker claim. -/
theorem KeyOK.weaken {S : Schema} {σ : GraphState} {dt on R : String}
    {v : SubjectRef → Bool} {A B : List NodeKey} (h : KeyOK S σ dt on R v A)
    (hAB : ∀ a ∈ A, a ∈ B) : KeyOK S σ dt on R v B := by
  obtain ⟨h1, h2, h3, h4, h5, h6, h7⟩ := h
  exact ⟨h1, fun n hn hB => h2 n hn (fun hA => hB (hAB _ hA)),
    fun n hn hB => h3 n hn (fun hA => hB (hAB _ hA)),
    fun s hb hs hB => h4 s hb hs (fun hA => hB (hAB _ hA)),
    fun s hb hs hB => h5 s hb hs (fun hA => hB (hAB _ hA)),
    fun s hb hs hB => h6 s hb hs (fun hA => hB (hAB _ hA)),
    fun s hs hB => h7 s hs (fun hA => hB (hAB _ hA))⟩

/-- `σ` and `σ'` look the same to every subject outside `A`. -/
structure OffEq (A : List NodeKey) (σ σ' : GraphState) : Prop where
  schema : σ'.schema = σ.schema
  edges : ∀ a b, a ∉ A → ((a, b) ∈ σ'.edges ↔ (a, b) ∈ σ.edges)
  stars : ∀ dt on R, (σ'.rowAt dt on R).stars = (σ.rowAt dt on R).stars
  neg : ∀ dt on R n, subjNode n ∉ A →
    (n ∈ (σ'.rowAt dt on R).neg ↔ n ∈ (σ.rowAt dt on R).neg)
  upos : ∀ dt on R n, subjNode n ∉ A →
    (n ∈ (σ'.rowAt dt on R).upos ↔ n ∈ (σ.rowAt dt on R).upos)

theorem OffEq.refl (A : List NodeKey) (σ : GraphState) : OffEq A σ σ :=
  ⟨rfl, fun _ _ _ => Iff.rfl, fun _ _ _ => rfl, fun _ _ _ _ _ => Iff.rfl,
    fun _ _ _ _ _ => Iff.rfl⟩

theorem OffEq.symm {A : List NodeKey} {σ σ' : GraphState} (h : OffEq A σ σ') :
    OffEq A σ' σ :=
  ⟨h.schema.symm, fun a b ha => (h.edges a b ha).symm, fun dt on R => (h.stars dt on R).symm,
    fun dt on R n hn => (h.neg dt on R n hn).symm,
    fun dt on R n hn => (h.upos dt on R n hn).symm⟩

theorem OffEq.trans {A : List NodeKey} {σ σ' σ'' : GraphState} (h : OffEq A σ σ')
    (h' : OffEq A σ' σ'') : OffEq A σ σ'' :=
  ⟨h'.schema.trans h.schema, fun a b ha => (h'.edges a b ha).trans (h.edges a b ha),
    fun dt on R => (h'.stars dt on R).trans (h.stars dt on R),
    fun dt on R n hn => (h'.neg dt on R n hn).trans (h.neg dt on R n hn),
    fun dt on R n hn => (h'.upos dt on R n hn).trans (h.upos dt on R n hn)⟩

/-- "Nothing outside `A` points into `A`" holds in both states or neither. -/
theorem OffEq.closed {A : List NodeKey} {σ σ' : GraphState} (h : OffEq A σ σ')
    (hcl : ∀ a b, (a, b) ∈ σ.edges → b ∈ A → a ∈ A) :
    ∀ a b, (a, b) ∈ σ'.edges → b ∈ A → a ∈ A := by
  intro a b hab hb
  by_contra ha
  exact ha (hcl a b ((h.edges a b ha).mp hab) hb)

/-- A path from outside `A` never enters `A`, so it uses only edges both states have. -/
theorem OffEq.nreaches {A : List NodeKey} {σ σ' : GraphState} (h : OffEq A σ σ')
    (hcl : ∀ a b, (a, b) ∈ σ.edges → b ∈ A → a ∈ A) {a b : NodeKey}
    (hr : NReaches σ.edges a b) : a ∉ A → NReaches σ'.edges a b := by
  induction hr with
  | edge hab => intro ha; exact NReaches.edge ((h.edges _ _ ha).mpr hab)
  | head huw _ ih =>
    intro ha
    exact NReaches.head ((h.edges _ _ ha).mpr huw) (ih (fun hw => ha (hcl _ _ huw hw)))

theorem OffEq.reach_eq {A : List NodeKey} {σ σ' : GraphState} (h : OffEq A σ σ')
    (hcl : ∀ a b, (a, b) ∈ σ.edges → b ∈ A → a ∈ A)
    (hc : ∀ ab ∈ σ.edges, ab.1 ∈ σ.nodes ∧ ab.2 ∈ σ.nodes)
    (hc' : ∀ ab ∈ σ'.edges, ab.1 ∈ σ'.nodes ∧ ab.2 ∈ σ'.nodes)
    {a : NodeKey} (ha : a ∉ A) (b : NodeKey) : σ'.reach a b = σ.reach a b := by
  rw [Bool.eq_iff_iff, reach_iff_nreaches hc, reach_iff_nreaches hc']
  exact ⟨fun hr => h.symm.nreaches (h.closed hcl) hr ha, fun hr => h.nreaches hcl hr ha⟩

theorem wAnyNode_not_mem {A : List NodeKey} (hst : ∀ a ∈ A, a.name ≠ STAR) (sh : Shape) :
    wAnyNode sh ∉ A := fun h => hst _ h rfl

theorem starNode_not_mem {A : List NodeKey} (hst : ∀ a ∈ A, a.name ≠ STAR)
    {s : SubjectRef} (hs : s.name = STAR) : subjNode s ∉ A := by
  intro h
  refine hst _ h ?_
  unfold subjNode
  rw [if_pos hs]

/-- **The routed `check` of a subject outside `A` cannot tell the two states apart.** -/
theorem OffEq.check_eq {A : List NodeKey} {σ σ' : GraphState} (h : OffEq A σ σ')
    (hst : ∀ a ∈ A, a.name ≠ STAR)
    (hcl : ∀ a b, (a, b) ∈ σ.edges → b ∈ A → a ∈ A)
    (hc : ∀ ab ∈ σ.edges, ab.1 ∈ σ.nodes ∧ ab.2 ∈ σ.nodes)
    (hc' : ∀ ab ∈ σ'.edges, ab.1 ∈ σ'.nodes ∧ ab.2 ∈ σ'.nodes)
    (q : Query) (hq : subjNode q.subject ∉ A) :
    GraphModel.check σ' q = GraphModel.check σ q := by
  obtain ⟨⟨st, sn, sp⟩, R, ⟨dt, on⟩⟩ := q
  have hr : ∀ b, σ'.reach (subjNode ⟨st, sn, sp⟩) b = σ.reach (subjNode ⟨st, sn, sp⟩) b :=
    fun b => h.reach_eq hcl hc hc' hq b
  have hw : ∀ b, σ'.reach (wAnyNode (SubjectRef.shape ⟨st, sn, sp⟩)) b
      = σ.reach (wAnyNode (SubjectRef.shape ⟨st, sn, sp⟩)) b :=
    fun b => h.reach_eq hcl hc hc' (wAnyNode_not_mem hst _) b
  unfold GraphModel.check
  rw [h.schema]
  split
  · by_cases hon : on = STAR
    · unfold GraphModel.probeDerived
      simp [hon]
    · have hn := h.neg dt on R ⟨st, sn, sp⟩ hq
      have hu := h.upos dt on R ⟨st, sn, sp⟩ hq
      have hs := h.stars dt on R
      unfold GraphState.rowAt at hn hu hs
      rw [probeDerived_eq σ' hon, probeDerived_eq σ hon, hr, hs]
      simp only [List.contains_eq_mem, hn, hu]
  · unfold GraphModel.probeNonDerived
    simp only [hr, hw]

/-- …and so neither can the routed guard, at any subject outside `A`. -/
theorem OffEq.checkFnR_eq {A : List NodeKey} {σ σ' : GraphState} (h : OffEq A σ σ')
    (hst : ∀ a ∈ A, a.name ≠ STAR)
    (hcl : ∀ a b, (a, b) ∈ σ.edges → b ∈ A → a ∈ A)
    (hc : ∀ ab ∈ σ.edges, ab.1 ∈ σ.nodes ∧ ab.2 ∈ σ.nodes)
    (hc' : ∀ ab ∈ σ'.edges, ab.1 ∈ σ'.nodes ∧ ab.2 ∈ σ'.nodes)
    (T : Store) {s : SubjectRef} (hs : subjNode s ∉ A) (dt on R : String) (e : Expr) :
    σ'.checkFnR T s dt on R e = σ.checkFnR T s dt on R e := by
  unfold GraphState.checkFnR
  have : GraphModel.graphRecR σ' s = GraphModel.graphRecR σ s := by
    funext ot on' r'
    exact h.check_eq hst hcl hc hc' _ hs
  rw [this]

/-- `KeyOK` moves along `OffEq` whenever the verdicts agree on the declared stars and on the
    subjects outside `A`. -/
theorem KeyOK.transfer {S : Schema} {σ σ' : GraphState} {dt on R : String}
    {v v' : SubjectRef → Bool} {A : List NodeKey} (h : KeyOK S σ dt on R v A)
    (ho : OffEq A σ σ')
    (hstar : ∀ sh ∈ declaredWildcardShapes S, v' (starSubj sh) = v (starSubj sh))
    (hv : ∀ s : SubjectRef, s.name ≠ STAR → subjNode s ∉ A → v' s = v s) :
    KeyOK S σ' dt on R v' A := by
  obtain ⟨h1, h2, h3, h4, h5, h6, h7⟩ := h
  have hss : ∀ sh, (sh ∈ declaredWildcardShapes S ∧ v' (starSubj sh) = true) ↔
      (sh ∈ declaredWildcardShapes S ∧ v (starSubj sh) = true) := by
    intro sh
    constructor
    · rintro ⟨a, b⟩; exact ⟨a, by rw [← hstar sh a]; exact b⟩
    · rintro ⟨a, b⟩; exact ⟨a, by rw [hstar sh a]; exact b⟩
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · intro sh; rw [ho.stars, hss]; exact h1 sh
  · intro n hn hA
    obtain ⟨a, b⟩ := h2 n ((ho.neg dt on R n hA).mp hn) hA
    exact ⟨a, by rw [hv n a hA]; exact b⟩
  · intro n hn hA
    obtain ⟨a, b, c⟩ := h3 n ((ho.upos dt on R n hA).mp hn) hA
    exact ⟨a, b, by rw [hv n b hA]; exact c⟩
  · intro s hb hs hA he
    rw [hv s hs hA]
    exact h4 s hb hs hA ((ho.edges _ _ hA).mp he)
  · intro s hb hs hA hvs hnc
    rw [hv s hs hA] at hvs
    exact (ho.edges _ _ hA).mpr (h5 s hb hs hA hvs (fun hc => hnc ((hss _).mpr hc)))
  · intro s hb hs hA hvs
    rw [hv s hs hA] at hvs
    exact (ho.upos dt on R s hA).mpr (h6 s hb hs hA hvs)
  · intro s hs hA hd hst hvs
    rw [hv s hs hA] at hvs
    exact (ho.neg dt on R s hA).mpr (h7 s hs hA hd ((hss _).mp ⟨hd, hst⟩).2 hvs)

/-- A settled and complete key agrees with `sem` for everyone. -/
theorem keyOK_of_settledComplete {S : Schema} {T : Store} {σ : GraphState}
    {dt on R : String} (hset : SettledKey S T σ dt on R) (hcomp : CompleteKey S T σ dt on R) :
    KeyOK S σ dt on R (fun s => sem S T ⟨s, R, ⟨dt, on⟩⟩) [] := by
  obtain ⟨hrow, hedge⟩ := hset
  obtain ⟨c1, c2, c3, c4⟩ := hcomp
  cases hr : σ.residue (objNode ⟨dt, on⟩ R) R with
  | none =>
    have hrow0 : σ.rowAt dt on R = Residue.empty := by
      unfold GraphState.rowAt; rw [hr]; rfl
    refine ⟨?_, ?_, ?_, fun s hb hs _ => hedge s hb hs, fun s hb hs _ => c2 s hb hs, ?_, ?_⟩
    · intro sh
      rw [hrow0]
      refine ⟨fun h => by simp [Residue.empty] at h, fun ⟨hd, hs⟩ => ?_⟩
      have := c1 sh hd hs
      rw [hr] at this; cases this
    · intro n hn; rw [hrow0] at hn; exact absurd hn List.not_mem_nil
    · intro n hn; rw [hrow0] at hn; exact absurd hn List.not_mem_nil
    · intro s hb hs _ hv
      obtain ⟨res, hres, _⟩ := c3 s hb hs hv
      rw [hr] at hres; cases hres
    · intro s hs _ hd hst hv
      obtain ⟨res, hres, _⟩ := c4 s hs hd hst hv
      rw [hr] at hres; cases hres
  | some res =>
    have hrow0 : σ.rowAt dt on R = res := by
      unfold GraphState.rowAt; rw [hr]; rfl
    obtain ⟨r1, r2, r3⟩ := hrow res hr
    refine ⟨?_, ?_, ?_, fun s hb hs _ => hedge s hb hs, fun s hb hs _ => c2 s hb hs, ?_, ?_⟩
    · rw [hrow0]; exact r1
    · rw [hrow0]; exact fun n hn _ => r2 n hn
    · rw [hrow0]; exact fun n hn _ => r3 n hn
    · intro s hb hs _ hv
      obtain ⟨res', hres, hm⟩ := c3 s hb hs hv
      rw [hr] at hres; obtain rfl := Option.some.inj hres
      rw [hrow0]; exact hm
    · intro s hs _ hd hst hv
      obtain ⟨res', hres, hm⟩ := c4 s hs hd hst hv
      rw [hr] at hres; obtain rfl := Option.some.inj hres
      rw [hrow0]; exact hm

/-! ## The coverage a scoped job owes -/

/-- **Coverage of a job scoped to `A`**: its audit candidates are in `A`; the key already
    agrees with `sem` outside `A`; and inside `A` the candidate lists are as complete as
    `W3dJobCoverage` asks of an unscoped job. -/
def W3dScopedCoverage (S : Schema) (T : Store) (σ : GraphState) (j : W3cJob)
    (A : List NodeKey) : Prop :=
  (∀ c ∈ j.cands, subjNode c ∈ A) ∧
  KeyOK S σ j.dt j.on j.R (fun s => sem S T ⟨s, j.R, ⟨j.dt, j.on⟩⟩) A ∧
  (∀ s : SubjectRef, subjNode s ∈ A →
    (subjNode s, objNode ⟨j.dt, j.on⟩ j.R) ∈ σ.edges → s ∈ j.cands) ∧
  (∀ s : SubjectRef, subjNode s ∈ A → s.predicate = BARE → s.name ≠ STAR →
    sem S T ⟨s, j.R, ⟨j.dt, j.on⟩⟩ = true →
    ¬(s.shape ∈ declaredWildcardShapes S ∧
      sem S T ⟨starSubj s.shape, j.R, ⟨j.dt, j.on⟩⟩ = true) → s ∈ j.cands) ∧
  (∀ s : SubjectRef, subjNode s ∈ A → s.name ≠ STAR → s.shape ∈ declaredWildcardShapes S →
    sem S T ⟨starSubj s.shape, j.R, ⟨j.dt, j.on⟩⟩ = true →
    sem S T ⟨s, j.R, ⟨j.dt, j.on⟩⟩ = false → s ∈ j.negCands) ∧
  (∀ s : SubjectRef, subjNode s ∈ A → s.predicate ≠ BARE → s.name ≠ STAR →
    sem S T ⟨s, j.R, ⟨j.dt, j.on⟩⟩ = true → s ∈ j.uposCands)

/-- The coverage a scheduled job owes, by its scope. -/
def W3dJobCovered (S : Schema) (T : Store) (σ : GraphState) (j : W3cJob) : Prop :=
  match j.scope with
  | none => W3dJobCoverage S T σ j
  | some A => W3dScopedCoverage S T σ j A

/-- **Restricting a covered job covers its scope**, provided the key was right outside it. -/
theorem W3dJobCovered.restrict {S : Schema} {T : Store} {σ : GraphState} {j : W3cJob}
    (h : W3dJobCoverage S T σ j) (hj : j.scope = none) (sc : Scope)
    (hk : ∀ A, sc = some A →
      KeyOK S σ j.dt j.on j.R (fun s => sem S T ⟨s, j.R, ⟨j.dt, j.on⟩⟩) A) :
    W3dJobCovered S T σ (j.restrict sc) := by
  cases sc with
  | none =>
    show W3dJobCovered S T σ j
    unfold W3dJobCovered
    rw [hj]; exact h
  | some A =>
    obtain ⟨c1, c2, c3, c4⟩ := h
    show W3dScopedCoverage S T σ (j.restrict (some A)) A
    refine ⟨fun c hc => W3cJob.restrict_inScope hj (some A) A rfl c hc, hk A rfl, ?_, ?_, ?_, ?_⟩
    · exact fun s hs he => List.mem_filter.mpr ⟨c1 s he, by simpa using hs⟩
    · exact fun s hs hb hn hv hc => List.mem_filter.mpr ⟨c2 s hb hn hv hc, by simpa using hs⟩
    · exact fun s hs hn hd hst hv =>
        List.mem_filter.mpr ⟨c3 s hn hd hst hv, by simpa using hs⟩
    · exact fun s hs hb hn hv => List.mem_filter.mpr ⟨c4 s hb hn hv, by simpa using hs⟩

/-! ## A scoped pass is invisible outside its scope -/

/-- The candidate fold leaves every edge of a subject outside `A` alone when the candidates
    are all in `A`. -/
theorem reconcileKeyDR_edges_off (T : Store) (dt on R : String) (e : Expr)
    {A : List NodeKey} {a : NodeKey} (ha : a ∉ A) (b : NodeKey) :
    ∀ (cands : List SubjectRef) (σ : GraphState), (∀ c ∈ cands, subjNode c ∈ A) →
      ((a, b) ∈ (σ.reconcileKeyDR T dt on R e cands).edges ↔ (a, b) ∈ σ.edges) := by
  intro cands
  induction cands with
  | nil => intro σ _; exact Iff.rfl
  | cons c rest ih =>
    intro σ hc
    have hne : (a, b) ≠ (subjNode c, objNode ⟨dt, on⟩ R) := by
      intro h
      have h1 : a = subjNode c := congrArg Prod.fst h
      exact ha (h1 ▸ hc c List.mem_cons_self)
    rw [reconcileKeyDR_cons, ih _ (fun c' hc' => hc c' (List.mem_cons_of_mem _ hc'))]
    split
    · rw [writeDirect_edges]
      split
      · rw [List.mem_cons]
        exact ⟨fun h => h.resolve_left hne, Or.inr⟩
      · exact Iff.rfl
    · unfold GraphState.removeEdgePair
      simp only [List.mem_filter]
      refine ⟨fun h => h.1, fun h => ⟨h, ?_⟩⟩
      rw [Bool.not_eq_true', Bool.eq_false_iff]
      intro hbe
      rw [Bool.and_eq_true, beq_iff_eq, beq_iff_eq] at hbe
      exact hne (Prod.ext hbe.1 hbe.2)

/-- **One scoped logged pass changes nothing a subject outside its scope can see.** -/
theorem offEq_applyLoggedR {S : Schema} {T : Store} {σ : GraphState} {j : W3cJob}
    {A : List NodeKey} (hsc : j.scope = some A) (hin : j.InScope) :
    OffEq A σ (j.applyLoggedR S T σ) := by
  have hrow : ∀ dt on R, (j.applyLoggedR S T σ).rowAt dt on R
      = if objNode ⟨dt, on⟩ R = objNode ⟨j.dt, j.on⟩ j.R ∧ R = j.R
        then σ.residueRowR T j.dt j.on j.R j.e (wildcardShapes S) j.negCands j.uposCands
          (some A)
        else σ.rowAt dt on R := by
    intro dt on R
    unfold GraphState.rowAt W3cJob.applyLoggedR W3cJob.applyDR GraphState.reconcileStarsKeyDR
    rw [pushDelta_residue, reconcileKeyDR_residue]
    unfold GraphState.reconcileResidueKeyR
    rw [putResidue_residue, hsc]
    split <;> rfl
  refine ⟨W3cJob.applyLoggedR_schema S T σ j, ?_, ?_, ?_, ?_⟩
  · intro a b ha
    unfold W3cJob.applyLoggedR W3cJob.applyDR GraphState.reconcileStarsKeyDR
    rw [pushDelta_edges, reconcileKeyDR_edges_off T j.dt j.on j.R j.e ha b j.cands _
      (hin A hsc), reconcileResidueKeyR_edges]
  · intro dt on R
    rw [hrow]
    split
    · rename_i h
      unfold GraphState.rowAt
      rw [h.1, h.2]; rfl
    · rfl
  · intro dt on R n hn
    rw [hrow]
    split
    · rename_i h
      unfold GraphState.rowAt
      rw [h.1, h.2]
      simp only [GraphState.residueRowR, List.mem_append, List.mem_filter]
      simp [hn]
    · rfl
  · intro dt on R n hn
    rw [hrow]
    split
    · rename_i h
      unfold GraphState.rowAt
      rw [h.1, h.2]
      simp only [GraphState.residueRowR, List.mem_append, List.mem_filter]
      simp [hn]
    · rfl

/-- …nor does a whole batch scoped to `A`. -/
theorem offEq_reconcileJobsLR {S : Schema} {T : Store} {A : List NodeKey} :
    ∀ (jobs : List W3cJob) (σ : GraphState),
      (∀ j ∈ jobs, j.scope = some A ∧ j.InScope) →
      OffEq A σ (reconcileJobsLR S T σ jobs) := by
  intro jobs
  induction jobs with
  | nil => intro σ _; exact OffEq.refl A σ
  | cons j rest ih =>
    intro σ h
    have hj := h j List.mem_cons_self
    exact (offEq_applyLoggedR hj.1 hj.2).trans
      (ih (j.applyLoggedR S T σ) (fun j' hj' => h j' (List.mem_cons_of_mem _ hj')))

end Zanzibar
