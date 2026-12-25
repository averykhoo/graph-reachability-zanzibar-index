import ZanzibarProofs.GraphIndex.CascadeStrataEnum

/-!
# Between cascades, everyone outside the round's scope is already right (`TK-349`)

`OffScopeOK S T σ` says it: for any set of subjects big enough to be the next round's scope
(`CascadeStrata.lean::ScopeFor`), every derived key's stored row and edges agree with the
routed guard at every subject outside that set. It holds after a drained cascade (the keys are
settled, and everyone is right), and a logged write or retraction keeps it: each changes only
edges whose sources its own rows name, so nothing changes for a subject that neither is such
a source nor reaches one.

This is what a scoped reconcile rests on (`CascadeScope.lean::W3dJobCovered.restrict`): the
job repairs the subjects in scope, and the others need no repair.
-/

namespace Zanzibar

/-! ## Every flipped edge names its source in a row -/

/-- `σ'` comes from `σ` by logged steps: rows are only added, and every edge that is in one
    state and not the other has its source in the scope of a row above the watermark. -/
structure ChgLogged (σ σ' : GraphState) : Prop where
  watermark : σ'.watermark = σ.watermark
  outbox : ∀ d ∈ σ.outbox, d ∈ σ'.outbox
  edges : ∀ a b, ¬((a, b) ∈ σ'.edges ↔ (a, b) ∈ σ.edges) →
    ∃ d ∈ σ'.outbox, σ.watermark < d.id ∧ ∃ U, d.scope = some U ∧ a ∈ U

theorem ChgLogged.refl (σ : GraphState) : ChgLogged σ σ :=
  ⟨rfl, fun _ h => h, fun _ _ h => absurd Iff.rfl h⟩

theorem ChgLogged.trans {σ σ' σ'' : GraphState} (h : ChgLogged σ σ') (h' : ChgLogged σ' σ'') :
    ChgLogged σ σ'' := by
  refine ⟨h'.watermark.trans h.watermark, fun d hd => h'.outbox d (h.outbox d hd), ?_⟩
  intro a b hne
  by_cases h1 : (a, b) ∈ σ'.edges ↔ (a, b) ∈ σ.edges
  · obtain ⟨d, hd, hgt, hU⟩ := h'.edges a b (fun h2 => hne (h2.trans h1))
    exact ⟨d, hd, by rw [← h.watermark]; exact hgt, hU⟩
  · obtain ⟨d, hd, hgt, hU⟩ := h.edges a b h1
    exact ⟨d, h'.outbox d hd, hgt, hU⟩

/-- An edge edit whose row is pushed with the edited edge's source as its scope. -/
theorem chgLogged_push {σ σ₁ : GraphState} (hout : σ₁.outbox = σ.outbox)
    (hwm : σ₁.watermark = σ.watermark) {a₀ : NodeKey}
    (hed : ∀ a b, ¬((a, b) ∈ σ₁.edges ↔ (a, b) ∈ σ.edges) → a = a₀)
    (k : NodeKey) (r : String) (b : Bool) :
    ChgLogged σ (σ₁.pushDelta k r b (some [a₀])) := by
  refine ⟨by rw [pushDelta_watermark, hwm], ?_, ?_⟩
  · intro d hd
    rw [pushDelta_outbox, hout]
    exact List.mem_cons_of_mem _ hd
  · intro a b' hne
    rw [pushDelta_edges] at hne
    refine ⟨⟨σ₁.nextDeltaId, k, r, b, some [a₀]⟩, ?_, ?_, [a₀], rfl, ?_⟩
    · rw [pushDelta_outbox]; exact List.mem_cons_self
    · show σ.watermark < max σ₁.maxOutboxId σ₁.watermark + 1
      rw [hwm]; omega
    · rw [hed a b' hne]; exact List.mem_singleton.mpr rfl

theorem chgLogged_addNode (σ : GraphState) (k : NodeKey) : ChgLogged σ (σ.addNode k) :=
  ⟨rfl, fun _ h => h, fun _ _ h => absurd Iff.rfl h⟩

theorem chgLogged_ensureInBridges (σ : GraphState) (c : NodeKey) :
    ChgLogged σ (σ.ensureInBridgesLogged c) := by
  unfold GraphState.ensureInBridgesLogged
  split
  · rename_i h
    exact ⟨ensureInBridges_watermark σ c, fun d hd => by rw [ensureInBridges_outbox]; exact hd,
      fun a b hne => absurd (by rw [h]) hne⟩
  · refine chgLogged_push (ensureInBridges_outbox σ c) (ensureInBridges_watermark σ c) ?_ _ _ _
    intro a b hne
    by_cases hin : (a, b) ∈ (σ.ensureInBridges c).edges
    · rcases ensureInBridges_edges_mem hin with hold | ⟨heq, _⟩
      · exact absurd ⟨fun _ => hold, fun _ => hin⟩ hne
      · exact congrArg Prod.fst heq
    · exact absurd ⟨fun h => absurd h hin, fun h => ensureInBridges_edges_mono h⟩ hne

/-- Erasing one copy of an edge changes the membership of that edge at most. -/
theorem removeEdgeOne_mem_change {σ : GraphState} {x y a b : NodeKey}
    (hne : ¬((a, b) ∈ (σ.removeEdgeOne x y).edges ↔ (a, b) ∈ σ.edges)) : a = x := by
  by_contra hax
  refine hne ?_
  rw [removeEdgeOne_edges]
  exact List.mem_erase_of_ne (fun h => hax (congrArg Prod.fst h))

theorem chgLogged_releaseInBridges (σ : GraphState) (c : NodeKey) :
    ChgLogged σ (σ.releaseInBridgesLogged c) := by
  unfold GraphState.releaseInBridgesLogged
  split
  · rename_i h
    exact ⟨releaseInBridges_watermark σ c, fun d hd => by rw [releaseInBridges_outbox]; exact hd,
      fun a b hne => absurd (by rw [h]) hne⟩
  · refine chgLogged_push (releaseInBridges_outbox σ c) (releaseInBridges_watermark σ c) ?_ _ _ _
    intro a b hne
    unfold GraphState.releaseInBridges at hne
    split at hne
    · exact removeEdgeOne_mem_change hne
    · exact absurd Iff.rfl hne

theorem chgLogged_writeLoggedOne (σ : GraphState) (t : Tuple) :
    ChgLogged σ (σ.writeLoggedOne t) := by
  unfold GraphState.writeLoggedOne
  split
  · have hpre : ChgLogged σ (σ.bridgePreLogged t) := by
      unfold GraphState.bridgePreLogged
      exact (((chgLogged_addNode _ _).trans (chgLogged_addNode _ _)).trans
        (chgLogged_ensureInBridges _ _)).trans (chgLogged_ensureInBridges _ _)
    refine hpre.trans (chgLogged_push (σ := σ.bridgePreLogged t) (σ₁ := (σ.bridgePreLogged t).addEdge (subjNode t.subject)
      (objNode t.object t.relation)) rfl rfl ?_ _ _ _)
    intro a b hne
    by_contra ha
    refine hne ?_
    rw [addEdge_edges, List.mem_cons]
    exact ⟨fun h => h.resolve_left (fun h => ha (congrArg Prod.fst h)), Or.inr⟩
  · exact ChgLogged.refl σ

theorem chgLogged_removeLoggedOne (σ : GraphState) (t : Tuple) :
    ChgLogged σ (σ.removeLoggedOne t) := by
  unfold GraphState.removeLoggedOne
  split
  · refine (chgLogged_push (σ := σ) (σ₁ := σ.removeEdgeOne (subjNode t.subject)
      (objNode t.object t.relation)) rfl (removeEdgeOne_watermark σ _ _)
      (fun a b hne => removeEdgeOne_mem_change hne) (objNode t.object t.relation)
      t.relation true).trans ?_
    unfold GraphState.releasePostLogged
    exact (chgLogged_releaseInBridges _ _).trans (chgLogged_releaseInBridges _ _)
  · exact ChgLogged.refl σ

theorem chgLogged_foldl {f : GraphState → Tuple → GraphState}
    (hf : ∀ σ t, ChgLogged σ (f σ t)) :
    ∀ (us : List Tuple) (σ : GraphState), ChgLogged σ (us.foldl f σ) := by
  intro us
  induction us with
  | nil => intro σ; exact ChgLogged.refl σ
  | cons u rest ih => intro σ; exact (hf σ u).trans (ih (f σ u))

/-- **A logged write names the source of every edge it adds.** -/
theorem chgLogged_writeLoggedRules (σ : GraphState) (S : Schema) (t : Tuple) :
    ChgLogged σ (σ.writeLoggedRules S t) :=
  chgLogged_foldl chgLogged_writeLoggedOne _ σ

/-- **A logged retraction names the source of every edge it erases.** -/
theorem chgLogged_removeLoggedRules (σ : GraphState) (S : Schema) (t : Tuple) :
    ChgLogged σ (σ.removeLoggedRules S t) :=
  chgLogged_foldl chgLogged_removeLoggedOne _ σ

/-- So a leg is invisible outside any set big enough to be the next round's scope… -/
theorem ChgLogged.offEq {σ σ' : GraphState} (h : ChgLogged σ σ') {A : List NodeKey}
    (hA : ScopeFor σ' σ'.watermark A) (hS : σ'.schema = σ.schema)
    (hres : σ'.residue = σ.residue) : OffEq A σ σ' := by
  have hrow : ∀ dt on R, σ'.rowAt dt on R = σ.rowAt dt on R := by
    intro dt on R; unfold GraphState.rowAt; rw [hres]
  refine ⟨hS, ?_, fun dt on R => by rw [hrow], fun dt on R n _ => by rw [hrow],
    fun dt on R n _ => by rw [hrow]⟩
  intro a b ha
  by_contra hne
  obtain ⟨d, hd, hgt, U, hU, haU⟩ := h.edges a b hne
  obtain ⟨U', hU', hsub⟩ := hA.2.2 d (List.mem_filter.mpr
    ⟨hd, by rw [h.watermark]; exact decide_eq_true hgt⟩)
  rw [hU] at hU'
  exact ha (hsub a (Option.some.inj hU' ▸ haU))

/-- …and such a set was already big enough before the leg. -/
theorem ChgLogged.scopeFor {σ σ' : GraphState} (h : ChgLogged σ σ') {A : List NodeKey}
    (hA : ScopeFor σ' σ'.watermark A) (ho : OffEq A σ σ') : ScopeFor σ σ.watermark A := by
  refine ⟨hA.1, ho.symm.closed hA.2.1, ?_⟩
  intro d hd
  obtain ⟨hdm, hgt⟩ := List.mem_filter.mp hd
  exact hA.2.2 d (List.mem_filter.mpr ⟨h.outbox d hdm, by rw [h.watermark]; exact hgt⟩)

/-! ## The invariant -/

/-- **Outside any set big enough to be the next round's scope, every derived key is right.** -/
def OffScopeOK (S : Schema) (T : Store) (σ : GraphState) : Prop :=
  ∀ A, ScopeFor σ σ.watermark A → ∀ dt on R e, S.lookup (dt, R) = some e →
    isDerived S (dt, R) = true → on ≠ STAR →
    KeyOK S σ dt on R (fun s => σ.checkFnR T s dt on R e) A

/-- A stored grant to one subject does not move a `Direct` arm's verdict for another. -/
theorem directLeaf_cons_other {rec1 rec2 : Rec} {T : Store} {t : Tuple} {s : SubjectRef}
    {q1 q2 : Query} {rs : List Restriction} {dt on rel : String}
    (hb : ∀ r ∈ rs, r.2.1 = BARE) (hne : s ≠ t.subject) (hst : t.subject.name ≠ STAR) :
    directLeaf rec1 s (t :: T) q1 rs dt on rel = directLeaf rec2 s T q2 rs dt on rel := by
  have hm1 : memberOfGranted rec1 (t :: T) q1 (grantsOf (t :: T) rs dt on rel) = false :=
    memberOfGranted_of_bareGrants _ _ _ _ (grantsOf_bare_subjects (t :: T) rs dt on rel hb)
  have hm2 : memberOfGranted rec2 T q2 (grantsOf T rs dt on rel) = false :=
    memberOfGranted_of_bareGrants _ _ _ _ (grantsOf_bare_subjects T rs dt on rel hb)
  unfold directLeaf
  simp only [hm1, hm2, Bool.or_false]
  have hg : grantsOf (t :: T) rs dt on rel = grantsOf T rs dt on rel ∨
      (t.subject.predicate = BARE ∧
        grantsOf (t :: T) rs dt on rel = t :: grantsOf T rs dt on rel) := by
    unfold grantsOf
    rw [List.filter_cons]
    split
    · rename_i hmatch
      rw [Bool.and_eq_true] at hmatch
      exact Or.inr ⟨restrictionMatches_bare hb hmatch.2, rfl⟩
    · exact Or.inl rfl
  rcases hg with hg | ⟨hbare, hg⟩
  · rw [hg]
  · rw [hg]
    have hstb : (t.subject.name == STAR) = false := by simpa using hst
    obtain ⟨st, sn, sp⟩ := s
    have hoff : sp = BARE → ¬(t.subject.type = st ∧ t.subject.name = sn) := by
      rintro rfl ⟨rfl, rfl⟩
      exact hne (by rw [← hbare])
    by_cases hsp : sp = BARE
    · have hoff' : (t.subject.type == st && t.subject.name == sn) = false := by
        rw [Bool.eq_false_iff]
        intro h
        rw [Bool.and_eq_true, beq_iff_eq, beq_iff_eq] at h
        exact hoff hsp h
      subst hsp
      simp only [List.any_cons, hstb, Bool.false_and, Bool.or_false, Bool.and_assoc, hoff',
        Bool.and_false, Bool.false_or, beq_self_eq_true, if_true]
    · have hspb : (sp == BARE) = false := by simpa using hsp
      simp [List.any_cons, hstb, hbare, hspb]

/-- …nor a whole `ComputedOrDirect` tree's. -/
theorem checkFnR_cons_other {σ : GraphState} {T : Store} {t : Tuple} {s : SubjectRef}
    {dt on R : String} (hne : s ≠ t.subject) (hst : t.subject.name ≠ STAR) :
    ∀ e : Expr, ComputedOrDirect e → DirectArmsBare e →
      σ.checkFnR (t :: T) s dt on R e = σ.checkFnR T s dt on R e := by
  intro e
  unfold GraphState.checkFnR
  induction e with
  | computed r' => intro _ _; simp only [evalE]
  | direct rs => intro _ hb; simp only [evalE]; exact directLeaf_cons_other hb hne hst
  | union a b iha ihb =>
    intro hcd hba; simp only [evalE]; rw [iha hcd.1 hba.1, ihb hcd.2 hba.2]
  | inter a b iha ihb =>
    intro hcd hba; simp only [evalE]; rw [iha hcd.1 hba.1, ihb hcd.2 hba.2]
  | excl a b iha ihb =>
    intro hcd hba; simp only [evalE]; rw [iha hcd.1 hba.1, ihb hcd.2 hba.2]
  | ttu tr ts => intro hcd _; exact hcd.elim

/-- Every admitted member of a write's closure leaves a row naming its subject. -/
theorem mem_outbox_foldl_writeLoggedOne_scope :
    ∀ (us : List Tuple) (σ : GraphState), FoldAdmitsBridged σ us → ∀ u ∈ us,
      ∃ d ∈ (us.foldl (fun acc x => acc.writeLoggedOne x) σ).outbox,
        σ.watermark < d.id ∧ d.scope = some [subjNode u.subject] := by
  intro us
  induction us with
  | nil => intro σ _ u hu; simp at hu
  | cons a rest ih =>
    intro σ hfa u hu
    obtain ⟨h1, h2⟩ := hfa
    have h1' : (σ.bridgePreLogged a).admitEdge (subjNode a.subject)
        (objNode a.object a.relation) = true := by
      rw [admitEdge_evalEq (bridgePreLogged_evalEq (EvalEq.refl σ) a)]
      exact h1
    have hfa' : FoldAdmitsBridged (σ.writeLoggedOne a) rest :=
      foldAdmitsBridged_evalEq (writeLoggedOne_evalEq (EvalEq.refl σ) a) rest h2
    simp only [List.foldl_cons]
    rcases List.mem_cons.mp hu with rfl | hu'
    · refine ⟨⟨((σ.bridgePreLogged u).addEdge (subjNode u.subject)
          (objNode u.object u.relation)).nextDeltaId, objNode u.object u.relation, u.relation,
          true, some [subjNode u.subject]⟩, ?_, ?_, rfl⟩
      · refine foldl_writeLoggedOne_outbox_mono rest (σ.writeLoggedOne u) _ ?_
        unfold GraphState.writeLoggedOne
        rw [if_pos h1', pushDelta_outbox]
        exact List.mem_cons_self
      · show σ.watermark < max ((σ.bridgePreLogged u).addEdge (subjNode u.subject)
            (objNode u.object u.relation)).maxOutboxId (σ.bridgePreLogged u).watermark + 1
        rw [bridgePreLogged_watermark]
        omega
    · obtain ⟨d, hd, hgt, hs⟩ := ih (σ.writeLoggedOne a) hfa' u hu'
      exact ⟨d, hd, by rwa [writeLoggedOne_watermark] at hgt, hs⟩

/-- **A write keeps the invariant.** Outside the next scope nothing moved on the graph
    (`ChgLogged.offEq`); the store moved by one grant, and if it sits on a derived key its
    own row put its subject in the scope. -/
theorem offScopeOK_write {S : Schema} {T : Store} {σ : GraphState} {t : Tuple}
    (hadm : FoldAdmitsBridged σ (rewriteClosureL S (rawWriteTuples S t)))
    (hσS : σ.schema = S)
    (hcl : ∀ ab ∈ σ.edges, ab.1 ∈ σ.nodes ∧ ab.2 ∈ σ.nodes)
    (hcl' : ∀ ab ∈ (σ.writeLoggedRules S t).edges,
      ab.1 ∈ (σ.writeLoggedRules S t).nodes ∧ ab.2 ∈ (σ.writeLoggedRules S t).nodes)
    (hCD : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOrDirect e)
    (hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e)
    (hSV : StoreValidRulesD S (t :: T))
    (h : OffScopeOK S T σ) : OffScopeOK S (t :: T) (σ.writeLoggedRules S t) := by
  intro A hA dt on R e hlk hder hon
  have hchg := chgLogged_writeLoggedRules σ S t
  have hSch : (σ.writeLoggedRules S t).schema = σ.schema := by
    rw [(writeLoggedRules_evalEq (EvalEq.refl σ) S t).schema, writeRulesRaw_schema]
  have ho : OffEq A σ (σ.writeLoggedRules S t) :=
    hchg.offEq hA hSch (writeLoggedRules_residue σ S t)
  have hAσ := hchg.scopeFor hA ho
  have hcd := hCD _ _ _ hlk hder
  have hba := hDAB _ _ _ hlk hder
  -- the verdict of a subject outside `A` did not move
  have hv : ∀ s : SubjectRef, subjNode s ∉ A →
      (σ.writeLoggedRules S t).checkFnR (t :: T) s dt on R e = σ.checkFnR T s dt on R e := by
    intro s hs
    rw [ho.checkFnR_eq hAσ.1 hAσ.2.1 hcl hcl' (t :: T) hs]
    by_cases hkey : t.relation = R ∧ t.object.type = dt
    · -- a grant stored on this very relation: its row names its subject
      obtain ⟨hr, ht⟩ := hkey
      have hd : isDerived S (t.object.type, t.relation) = true := by rw [hr, ht]; exact hder
      rcases hSV t List.mem_cons_self with ⟨hu, _⟩ | ⟨_, _, e', rs, hlk', hrs, hrm, _⟩
      · rw [hd] at hu; cases hu
      have hroute := rawWriteRels_ne_nil_of_exprDirectsAll hd hlk' hrs hrm
      obtain ⟨r, hr'⟩ : ∃ r, r ∈ rawWriteRels S t := by
        cases hl : rawWriteRels S t with
        | nil => exact absurd hl hroute
        | cons r rs => exact ⟨r, List.mem_cons_self ..⟩
      have hseed : ({ t with relation := r } : Tuple) ∈ rawWriteTuples S t :=
        List.mem_map.mpr ⟨r, hr', rfl⟩
      have hucl : ({ t with relation := r } : Tuple)
          ∈ rewriteClosureL S (rawWriteTuples S t) :=
        mem_rewriteClosureL_of_mem_seeds hseed
      obtain ⟨d, hdm, hgt, hsc⟩ := mem_outbox_foldl_writeLoggedOne_scope _ σ hadm _ hucl
      obtain ⟨U, hU, hsub⟩ := hA.2.2 d (List.mem_filter.mpr
        ⟨hdm, by rw [hchg.watermark]; exact decide_eq_true hgt⟩)
      rw [hsc] at hU
      have htA : subjNode t.subject ∈ A :=
        hsub _ (Option.some.inj hU ▸ List.mem_singleton.mpr rfl)
      refine checkFnR_cons_other (fun h => hs (by rw [h]; exact htA)) ?_ e hcd hba
      exact fun hst => starNode_not_mem hA.1 hst htA
    · exact checkFnR_cons_irrel_cd hcd hba hon (fun h => hkey ⟨h.1, h.2.1⟩)
  exact (h A hAσ dt on R e hlk hder hon).transfer ho
    (fun sh _ => hv _ (starNode_not_mem hA.1 rfl)) (fun s _ hs => hv s hs)

/-- **A retraction keeps the invariant.** Same argument, with a tuple of the plain fragment:
    its key is untainted (`hNoUD`), so no derived key's `Direct` arm reads it. -/
theorem offScopeOK_remove {S : Schema} {T : Store} {σ : GraphState} {t : Tuple}
    (ht : t ∈ T)
    (hcl : ∀ ab ∈ σ.edges, ab.1 ∈ σ.nodes ∧ ab.2 ∈ σ.nodes)
    (hcl' : ∀ ab ∈ (σ.removeLoggedRules S t).edges,
      ab.1 ∈ (σ.removeLoggedRules S t).nodes ∧ ab.2 ∈ (σ.removeLoggedRules S t).nodes)
    (hCD : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOrDirect e)
    (hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e)
    (hNoUD : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      exprDirects e = [])
    (hSV : StoreValidRules S T)
    (h : OffScopeOK S T σ) : OffScopeOK S (T.erase t) (σ.removeLoggedRules S t) := by
  intro A hA dt on R e hlk hder hon
  have hchg := chgLogged_removeLoggedRules σ S t
  have ho : OffEq A σ (σ.removeLoggedRules S t) :=
    hchg.offEq hA (removeLoggedRules_schema σ S t) (removeLoggedRules_residue_eq σ S t)
  have hAσ := hchg.scopeFor hA ho
  have hv : ∀ s : SubjectRef, subjNode s ∉ A →
      (σ.removeLoggedRules S t).checkFnR (T.erase t) s dt on R e
        = σ.checkFnR T s dt on R e := by
    intro s hs
    rw [ho.checkFnR_eq hAσ.1 hAσ.2.1 hcl hcl' (T.erase t) hs]
    refine checkFnR_erase_irrel_cd (hCD _ _ _ hlk hder) (hDAB _ _ _ hlk hder) hon ?_
    rintro ⟨hr, hty, _⟩
    obtain ⟨e', rs, hlk', hrs, _⟩ := hSV t ht
    rw [hr, hty] at hlk'
    rw [hNoUD _ _ _ hlk' hder] at hrs
    exact absurd hrs List.not_mem_nil
  exact (h A hAσ dt on R e hlk hder hon).transfer ho
    (fun sh _ => hv _ (starNode_not_mem hA.1 rfl)) (fun s _ hs => hv s hs)

/-- **A drained coverage-chain state has the invariant outright**: every key is settled and
    complete, and the routed guard computes `sem` there. -/
theorem offScopeOK_of_drained {S : Schema} {T : Store} {σ : GraphState}
    (hWF : WF S) (hTT : TtuTuplesetsDirect S) (hNK : NodupKeys S)
    (hR : RewriteRanked S) (hSV : StoreValidRulesD S T)
    (hBS : BareStarStore T) (hTS : TtuStarFree S T)
    (hMatch : RewriteMatchDeclared S) (hStrat : Stratifiable S)
    (hQ : TtuTargetsSat S NotLeafName) (hDR : DirectRestrictionsNotLeaf S)
    (hLS : LeafScope S) (hcr : ComputedRefsNotLeaf S) (hNBD : NoBridgedDerived S)
    (hterm : ∀ dt R, isDerived S (dt, R) = true → NoTtuTarget S R ∧ NoStoreSubjectR T R)
    (hCD : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      ComputedOrDirect e)
    (hDAB : ∀ dt R e, S.lookup (dt, R) = some e → isDerived S (dt, R) = true →
      DirectArmsBare e)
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
    (h : ReachedByW3d2C σ S T) (hq : cascadeKeys S σ = []) : OffScopeOK S T σ := by
  intro A _ dt on R e hlk hder hon
  have hW := reachedByW3d2C_toW3d2 h
  have hat : ∀ R₀ e₀, S.lookup (dt, R₀) = some e₀ → isDerived S (dt, R₀) = true →
      SettledKey S T σ dt on R₀ ∧ CompleteKey S T σ dt on R₀ := by
    intro R₀ e₀ hlk₀ hder₀
    rcases reachedByW3d2C_settled_d h hWF hTT hNK hR hMatch hStrat hQ hDR hLS hcr hNBD hCD hDAB
        hCOop hLU2 hWSbare hNoUD hSV hBS hTS hterm dt on R₀ e₀ hlk₀ hder₀ hon
      with hd | ⟨_, _, _, hd⟩ | hsc
    · rw [hq] at hd; exact absurd hd List.not_mem_nil
    · rw [hq] at hd; exact absurd hd List.not_mem_nil
    · exact hsc
  obtain ⟨σ0, h0, hsh⟩ :=
    reachedByW3d2_shadow_d hW hNK hCD hDAB hSV hterm hWF hBS hQ hDR hLS hMatch hNBD hTT hTS
  have hbridge : ∀ s : SubjectRef, (s.name = STAR → s.predicate = BARE) →
      σ.checkFnR T s dt on R e = sem S T ⟨s, R, ⟨dt, on⟩⟩ := by
    intro s hs
    refine checkFnR_eq_sem_settled_d_filt hWF hTT hNK hR hSV hBS hTS hMatch hStrat hterm hcr
      hWSbare h0 hsh (reachedByW3d2_schema hW) hlk hder (hCD _ _ _ hlk hder)
      (hDAB _ _ _ hlk hder) (hCOop _ _ _ hlk hder) (hLU2 _ _ _ hlk hder) ?_ hs hon
    intro r' _ hd'
    obtain ⟨e', hlk'⟩ := isDerived_declared hd'
    obtain ⟨a, b⟩ := hat r' e' hlk' hd'
    exact ⟨a, b, fun u hu => reachedByW3d2_reach_collapse_root_d hWF hDAB hSV hd' hW hu⟩
  obtain ⟨hset, hcomp⟩ := hat R e hlk hder
  refine ((keyOK_of_settledComplete hset hcomp).weaken
    (fun a ha => absurd ha List.not_mem_nil)).transfer (OffEq.refl A σ) ?_ ?_
  · exact fun sh hsh => hbridge (starSubj sh) (fun _ => hWSbare sh hsh)
  · exact fun s hs _ => hbridge s (fun hx => absurd hx hs)

/-! ## The two rounds of a cascade -/

/-- Round 1 needs only the invariant itself. -/
theorem OffScopeOK.round1 {S : Schema} {T : Store} {σ : GraphState} (h : OffScopeOK S T σ)
    {A : List NodeKey} (hA : σ.roundScope σ.watermark = some A)
    {dt on R : String} {e : Expr} (hlk : S.lookup (dt, R) = some e)
    (hder : isDerived S (dt, R) = true) (hon : on ≠ STAR) :
    KeyOK S σ dt on R (fun s => σ.checkFnR T s dt on R e) A :=
  h A (scopeFor_roundScope hA) dt on R e hlk hder hon

/-- Round 2 starts where round 1 left off. If round 2 has a scope, so did round 1 (every
    round-1 row carries it), the round-2 scope holds the round-1 one, and round 1 changed
    nothing outside it. -/
theorem OffScopeOK.round2 {S : Schema} {T : Store} {σ : GraphState} (h : OffScopeOK S T σ)
    {jobs : List W3cJob} (hne : jobs ≠ [])
    (hsc : ∀ j ∈ jobs, j.scope = σ.roundScope σ.watermark ∧ j.InScope)
    (hfm : σ.frontierMax σ.watermark ≤ max σ.maxOutboxId σ.watermark)
    (hcl : ∀ ab ∈ σ.edges, ab.1 ∈ σ.nodes ∧ ab.2 ∈ σ.nodes)
    (hcl' : ∀ ab ∈ (reconcileJobsLR S T σ jobs).edges,
      ab.1 ∈ (reconcileJobsLR S T σ jobs).nodes ∧ ab.2 ∈ (reconcileJobsLR S T σ jobs).nodes)
    {A : List NodeKey}
    (hA : (reconcileJobsLR S T σ jobs).roundScope (σ.frontierMax σ.watermark) = some A)
    {dt on R : String} {e : Expr} (hlk : S.lookup (dt, R) = some e)
    (hder : isDerived S (dt, R) = true) (hon : on ≠ STAR) :
    KeyOK S (reconcileJobsLR S T σ jobs) dt on R
      (fun s => (reconcileJobsLR S T σ jobs).checkFnR T s dt on R e) A := by
  obtain ⟨j, hj⟩ := List.exists_mem_of_ne_nil jobs hne
  obtain ⟨d, hd, _, _, hds, hgt⟩ := reconcileJobsLR_emits_scoped S T jobs σ j hj
  obtain ⟨U, hU, hsub⟩ := (scopeFor_roundScope hA).2.2 d (List.mem_filter.mpr
    ⟨hd, decide_eq_true (Nat.lt_of_le_of_lt hfm hgt)⟩)
  have hU1 : σ.roundScope σ.watermark = some U := by rw [← (hsc j hj).1, ← hds]; exact hU
  have hAU := scopeFor_roundScope hU1
  have ho : OffEq U σ (reconcileJobsLR S T σ jobs) :=
    offEq_reconcileJobsLR jobs σ (fun j' hj' => ⟨(hsc j' hj').1.trans hU1, (hsc j' hj').2⟩)
  have hv : ∀ s : SubjectRef, subjNode s ∉ U →
      (reconcileJobsLR S T σ jobs).checkFnR T s dt on R e = σ.checkFnR T s dt on R e :=
    fun s hs => ho.checkFnR_eq hAU.1 hAU.2.1 hcl hcl' T hs dt on R e
  exact ((h.round1 hU1 hlk hder hon).transfer ho
    (fun sh _ => hv _ (starNode_not_mem hAU.1 rfl)) (fun s _ hs => hv s hs)).weaken hsub

end Zanzibar
