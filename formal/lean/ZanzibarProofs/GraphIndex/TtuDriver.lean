import ZanzibarProofs.GraphIndex.SelfRead

/-!
# The TTU-widened operational driver (`TK-149`, 2026-12-10)

**Model source:** `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile` (candidate
enumeration: `::DeltaProcessor._leaf_concretes`, `::DeltaProcessor._derived_leaf_neg_ids`,
`::DeltaProcessor._from_chain_keys`, `::DeltaProcessor._ttu_target_upos_nodes`) and
`::DeltaProcessor._map_deltas_to_keys` / `::DeltaProcessor._fan_out` (the `LeafFamily` own-key arm
on closure rows, `tupleset_feeders`, `target_feeders`, the `'ttu'` fan-out).

**What this file is.** The proved operational chain (`Exec.lean::graphRun`, over
`CascadeStrataAssemble.lean::enumJobs2At` and `Cascade.lean::affectedKeys`) has no candidate source
and no scheduling channel for a `.ttu` arm inside a derived def: `ReconcileCorrect.lean::computedRefs`
is `[]` on `.ttu`. Inside `W4Fragment` that is unobservable (`computedOrDirect` bans the shape). Off
it, the driver under-reported: it missed the public edge and the `upos` rows Python writes (first
recorded 2026-08-14, `formal/CORRESPONDENCE.md` §0; `docs/tk149-lean-ttu-in-derived-2026-12-10.md`).

This file adds a PARALLEL driver with the missing sources, and proves it EQUAL to the proved driver
on every schema whose derived defs are `ComputedOrDirect` (`graphRunAuxT_eq`,
`graphRunOpsAuxT_eq`, `drainedBT_eq`; the premise is schema-level, there is no induction over
reached states). So:

* nothing in the proved chain is edited: no existing definition, statement or proof moves;
* `zcli` runs the T-driver (`Cli.lean`), and the capstones `graphRunT_check_eq_semR` /
  `graphRunOpsT_check_eq_semR` / `graphModeAnswersRT_eq_semR` say that what it prints is `semR` under
  exactly the premises of the headline `SelfRead.lean::graphRun_check_eq_semR`;
* OFF the fragment the T-driver is conformance-tested against Python, not proved
  (`formal/conformance/test_conformance_tk149_ttu_derived.py`), exactly as the driver was before.

Not modelled here (recorded, not hidden): star tupleset parents (`ttuParents` skips them, as
`TtuStarFree` assumes), more than two cascade rounds (`runCascade2T` is two rounds, as
`runCascade2`), Python's subject-GC residue rescan, and the edge-multiplicity stacking of
`reconcileKeyDR` (`CORRESPONDENCE.md` §7.2 item 6), which the T candidates inherit.
-/

namespace Zanzibar
open GraphModel

/-! ## 1. Candidates of a PURE `.ttu` member: the def's own TTU-bearing closure leaves -/

/-- Indices (family positions in `Leaf.lean::persistedLeaves`) of the persisted CLOSURE leaves of
    `e` that carry a `.ttu` member. The outer `exprTtus e` gate is redundant in meaning (a
    TTU-bearing leaf implies a `.ttu` in `e`); it is there so `ttuCands_nil_of_computedOrDirect`
    needs no induction through `persistedLeaves`. -/
def ttuLeafIdxs (S : Schema) (ty : String) (e : Expr) : List Nat :=
  if (exprTtus e).isEmpty then []
  else (persistedLeaves S ty e).zipIdx.filterMap (fun p =>
    match p.1 with
    | .closure sub => if (exprTtus sub).isEmpty then none else some p.2
    | _ => none)

/-- The leaf twin of `CascadeEnum.lean::hitsLeaf`: does `u` reach a TTU-bearing closure leaf node of
    `(dt,R)` at `on`? The leaf's `w_all` node is NOT read (Python's `_incoming_concretes` reads the
    leaf node alone, and a derived key has no object wildcard: decision 15). -/
def hitsTtuLeaf (σ : GraphState) (u : NodeKey) (dt on R : String) (e : Expr) : Bool :=
  (ttuLeafIdxs σ.schema dt e).any (fun i =>
    σ.reach u (leafNode ⟨dt, on⟩ R i))

/-- `src/zanzibar/graphindex/processor.py::DeltaProcessor._leaf_concretes` on a `closure` leaf, i.e.
    `::DeltaProcessor._incoming_concretes` of the leaf node: every plain star-free node reaching a
    TTU-bearing closure leaf of the key, decoded. It yields the bare grantees AND the from-chain
    userset node (which holds the TTU rule's edge into the leaf), hence the `upos` rows. -/
def ttuLeafConcretes (σ : GraphState) (dt on R : String) (e : Expr) : List SubjectRef :=
  (σ.nodes.filter (fun u => u.variant == Variant.plain && u.name != STAR
    && hitsTtuLeaf σ u dt on R e)).map nodeSubj

theorem exprTtus_nil_of_computedOrDirect : ∀ {e : Expr}, ComputedOrDirect e → exprTtus e = [] := by
  intro e
  induction e with
  | computed _ => intro _; rfl
  | direct _ => intro _; rfl
  | ttu _ _ => intro h; exact h.elim
  | union a b iha ihb => intro h; simp only [exprTtus, iha h.1, ihb h.2, List.append_nil]
  | inter a b iha ihb => intro h; simp only [exprTtus, iha h.1, ihb h.2, List.append_nil]
  | excl a b iha ihb => intro h; simp only [exprTtus, iha h.1, ihb h.2, List.append_nil]

/-! ## 2. Candidates of a NON-pure (`derived-ttu`) member, the widened job, the scheduling channels -/

/-- The `.ttu` members of `e` that are NOT pure at `dt` (Python plan kind `derived-ttu`: no leaf index). -/
def derivedTtus (S : Schema) (dt : String) (e : Expr) : List (String × String) :=
  (exprTtus e).filter (fun p => !isPure S dt (.ttu p.1 p.2))

/-- Stored concrete tupleset parents of `(dt,on)` under `ts` (`ttuLeaf`'s read; star parents skipped). -/
def ttuParents (T : Store) (dt on ts : String) : List (String × String) :=
  (T.filter (fun tup => tup.relation == ts && tup.object.type == dt && tup.object.name == on
    && tup.subject.name != STAR)).map (fun tup => (tup.subject.type, tup.subject.name))

/-- Python `_leaf_concretes` (`derived-ttu`) ∪ `_derived_leaf_neg_ids` ∪ `_from_chain_keys`:
    per stored parent, the concretes reaching the parent's target node, the parent's residue-named
    subjects (neg + upos), and the from-chain userset subject itself. Star-filtered at the end. -/
def derivedTtuCands (σ : GraphState) (T : Store) (dt on : String) (e : Expr) : List SubjectRef :=
  ((derivedTtus σ.schema dt e).flatMap (fun p => (ttuParents T dt on p.2).flatMap (fun par =>
      (σ.nodes.filter (fun u => u.variant == Variant.plain
          && σ.reach u (objNode ⟨par.1, par.2⟩ p.1))).map nodeSubj
      ++ residueNamed σ par.1 par.2 p.1
      ++ [(⟨par.1, par.2, p.1⟩ : SubjectRef)]))).filter (fun s => s.name != STAR)

/-- Every candidate a `.ttu` member of `e` contributes at key `(dt,R)`, object `on`. -/
def ttuCands (σ : GraphState) (T : Store) (dt on R : String) (e : Expr) : List SubjectRef :=
  ttuLeafConcretes σ dt on R e ++ derivedTtuCands σ T dt on e

/-- **The TTU-widened job.** `CascadeStrataEnum.lean::enumJob2D` with `ttuCands` appended to all
    three candidate lists (inside the `cands` dedup). `enumJob2D` itself is untouched, and the two
    are EQUAL on a `ComputedOrDirect` def (`enumJob2DT_eq_enumJob2D`). -/
def enumJob2DT (σ : GraphState) (T : Store) (dt on R : String) (e : Expr) : W3cJob :=
  { dt := dt, on := on, R := R, e := e,
    cands := ((enum2Base σ dt on e).filter (fun u => u.predicate == BARE)
             ++ freshDirectCands σ T dt on R e
             ++ edgeHolders σ dt on R
             ++ (ttuCands σ T dt on R e).filter (fun u => u.predicate == BARE)).eraseDups,
    negCands := (enum2BaseD σ T dt on R e).filter (fun u => u.predicate == BARE)
             ++ (ttuCands σ T dt on R e).filter (fun u => u.predicate == BARE),
    uposCands := (enum2BaseD σ T dt on R e).filter (fun u => u.predicate != BARE)
             ++ (ttuCands σ T dt on R e).filter (fun u => u.predicate != BARE) }

/-- No `.ttu` member, no TTU candidate. -/
theorem ttuCands_nil_of_computedOrDirect {σ : GraphState} {T : Store} {dt on R : String} {e : Expr}
    (hcd : ComputedOrDirect e) : ttuCands σ T dt on R e = [] := by
  simp [ttuCands, ttuLeafConcretes, hitsTtuLeaf, ttuLeafIdxs, derivedTtuCands, derivedTtus,
    exprTtus_nil_of_computedOrDirect hcd]

/-- Every TTU candidate is star-free, UNCONDITIONALLY (both halves carry a wildcard filter), as
    `CascadeStrataEnum.lean::storedDirectSubjects_name_ne_star` is. -/
theorem ttuCands_name_ne_star {σ : GraphState} {T : Store} {dt on R : String} {e : Expr}
    {c : SubjectRef} (h : c ∈ ttuCands σ T dt on R e) : c.name ≠ STAR := by
  rcases List.mem_append.mp h with h | h
  · rw [ttuLeafConcretes, List.mem_map] at h
    obtain ⟨u, hu, hc⟩ := h
    rw [List.mem_filter] at hu
    obtain ⟨_, hcond⟩ := hu
    rw [Bool.and_eq_true, Bool.and_eq_true] at hcond
    obtain ⟨⟨_, hns⟩, _⟩ := hcond
    rw [← hc]
    show u.name ≠ STAR
    intro heq; rw [heq] at hns; simp at hns
  · unfold derivedTtuCands at h
    simpa using (List.mem_filter.mp h).2

/-- **The widening is the identity on the proved fragment.** -/
theorem enumJob2DT_eq_enumJob2D {σ : GraphState} {T : Store} {dt on R : String} {e : Expr}
    (hcd : ComputedOrDirect e) : enumJob2DT σ T dt on R e = enumJob2D σ T dt on R e := by
  simp [enumJob2DT, enumJob2D, ttuCands_nil_of_computedOrDirect hcd]

/-- The extra keys one affected object node `v` dirties at one declared key `k`:
    (a) `v` is a TTU-bearing closure LEAF node of `k` (closure delta reaching the leaf through an
        upstream node; Python emits one outbox row per closure pair, the model reconstructs the cone);
    (b) tupleset feeder: `v` is the tupleset node of a non-pure TTU member of `k`, same object;
    (c) target feeder / `_fan_out` via 'ttu': `v` is the TARGET node of a non-pure TTU member; the
        dependents are the objects holding a tupleset tuple from `v`'s entity. -/
def ttuKeysOf (S : Schema) (σ : GraphState) (v : NodeKey) (k : Key) :
    List (String × String × String) :=
  match S.lookup k with
  | none => []
  | some e =>
    if isDerived S k = true then
      (if k.1 = v.type ∧ ((ttuLeafIdxs S k.1 e).any (fun i => leafPred k.2 i == v.pred)
            || (derivedTtus S k.1 e).any (fun p => p.2 == v.pred)) = true
        then [(k.1, k.2, v.name)] else [])
      ++ ((derivedTtus S k.1 e).filter (fun p => p.1 == v.pred)).flatMap (fun p =>
          (σ.nodes.filter (fun o => o.type == k.1 && o.pred == p.2 && o.name != STAR
              && o.variant == Variant.plain
              && σ.reach (subjNode ⟨v.type, v.name, BARE⟩) o)).map (fun o => (k.1, k.2, o.name)))
    else []

/-- **The delta → key mapping with the TTU channels**: `Cascade.lean::affectedKeys` plus
    `ttuKeysOf` over the delta's affected objects. -/
def affectedKeysT (S : Schema) (σ : GraphState) (d : Delta) : List (String × String × String) :=
  affectedKeys S σ d
  ++ (σ.affectedObjects d).flatMap (fun v =>
    if v.name = STAR then [] else S.keys.flatMap (fun k => ttuKeysOf S σ v k))

/-- On a `ComputedOrDirect` def the TTU channels are empty. -/
theorem ttuKeysOf_nil {S : Schema} {σ : GraphState} {v : NodeKey} {k : Key}
    (hCD : ∀ e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    ttuKeysOf S σ v k = [] := by
  unfold ttuKeysOf
  cases hlk : S.lookup k with
  | none => rfl
  | some e =>
    by_cases hd : isDerived S k = true
    · have hx := exprTtus_nil_of_computedOrDirect (hCD e hlk hd)
      simp [hd, ttuLeafIdxs, derivedTtus, hx]
    · simp [hd]

/-- **Scheduling is unchanged on the proved fragment** (schema-level; no state induction). -/
theorem affectedKeysT_eq_affectedKeys {S : Schema} {σ : GraphState} {d : Delta}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    affectedKeysT S σ d = affectedKeys S σ d := by
  unfold affectedKeysT
  have : (σ.affectedObjects d).flatMap (fun v =>
      if v.name = STAR then [] else S.keys.flatMap (fun k => ttuKeysOf S σ v k)) = [] := by
    rw [List.flatMap_eq_nil_iff]
    intro v _
    split
    · rfl
    · rw [List.flatMap_eq_nil_iff]
      intro k _
      exact ttuKeysOf_nil (hCD k)
  rw [this, List.append_nil]


/-- The widened job audits its own residue candidates (`negCands ⊆ cands`), UNCONDITIONALLY: the
    twin of `CascadeStrataInv.lean::enumJob2D_negCands_subset`, so the T job keeps the candidate
    discipline OFF the fragment too. -/
theorem enumJob2DT_negCands_subset (σ : GraphState) (T : Store) (dt on R : String) (e : Expr) :
    ∀ c ∈ (enumJob2DT σ T dt on R e).negCands, c ∈ (enumJob2DT σ T dt on R e).cands := by
  intro c hc
  have hc' : c ∈ (enum2BaseD σ T dt on R e).filter (fun u => u.predicate == BARE)
      ++ (ttuCands σ T dt on R e).filter (fun u => u.predicate == BARE) := hc
  show c ∈ ((enum2Base σ dt on e).filter (fun u => u.predicate == BARE)
             ++ freshDirectCands σ T dt on R e
             ++ edgeHolders σ dt on R
             ++ (ttuCands σ T dt on R e).filter (fun u => u.predicate == BARE)).eraseDups
  rw [List.mem_eraseDups]
  rcases List.mem_append.mp hc' with h | h
  · obtain ⟨hmem, hb⟩ := List.mem_filter.mp h
    have hold := mem_enumJob2D_cands (σ := σ) (T := T) (R := R) hmem (eq_of_beq hb)
    have hold' : c ∈ (((enum2Base σ dt on e).filter (fun u => u.predicate == BARE)
             ++ freshDirectCands σ T dt on R e) ++ edgeHolders σ dt on R).eraseDups := hold
    rw [List.mem_eraseDups] at hold'
    exact List.mem_append_left _ hold'
  · exact List.mem_append_right _ h

/-- **`enumJob2DT` is a valid W3c job under EXACTLY the hypotheses
    `CascadeStrataAssemble.lean::w3cJobValid_enumJob2D` takes**, on ANY def (no `ComputedOrDirect`):
    the TTU segment is bare / non-bare by its filter and star-free by `ttuCands_name_ne_star`. -/
theorem w3cJobValid_enumJob2DT {S : Schema} {σ : GraphState} {T : Store}
    (hWF : WF S) {dt on R : String} {e : Expr}
    (hlk : S.lookup (dt, R) = some e) (hder : isDerived S (dt, R) = true)
    (hon : on ≠ STAR)
    (hsb : ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.pred = BARE)
    (hsns : ∀ x, (x, objNode ⟨dt, on⟩ R) ∈ σ.edges → x.name ≠ STAR)
    (hres : ResidueSubjectsStarFree σ) :
    W3cJobValid S (enumJob2DT σ T dt on R e) := by
  have hold := w3cJobValid_enumJob2D (T := T) hWF hlk hder hon hsb hsns hres
  unfold W3cJobValid at hold ⊢
  obtain ⟨h1, h2, h3, h4, h5, h6, h7, h8, h9⟩ := hold
  have hsplit : ∀ c, c ∈ (enumJob2DT σ T dt on R e).cands →
      c ∈ (enumJob2D σ T dt on R e).cands ∨
      c ∈ (ttuCands σ T dt on R e).filter (fun u => u.predicate == BARE) := by
    intro c hc
    simp only [enumJob2DT, List.mem_eraseDups, List.mem_append] at hc
    rcases hc with hl | hr
    · left
      simp only [enumJob2D, List.mem_eraseDups, List.mem_append]
      exact hl
    · right; exact hr
  refine ⟨h1, ?_, ?_, ?_, ?_, ?_, h7, h8, h9⟩
  · intro c hc
    rcases hsplit c hc with h | h
    · exact h2 c h
    · exact eq_of_beq (List.mem_filter.mp h).2
  · intro c hc
    rcases hsplit c hc with h | h
    · exact h3 c h
    · exact ttuCands_name_ne_star (List.mem_filter.mp h).1
  · intro c hc
    rcases List.mem_append.mp (show c ∈ _ ++ _ from hc) with h | h
    · exact h4 c h
    · exact ttuCands_name_ne_star (List.mem_filter.mp h).1
  · intro c hc
    rcases List.mem_append.mp (show c ∈ _ ++ _ from hc) with h | h
    · exact h5 c h
    · have hb := (List.mem_filter.mp h).2
      intro heq; rw [heq] at hb; simp at hb
  · intro c hc
    rcases List.mem_append.mp (show c ∈ _ ++ _ from hc) with h | h
    · exact h6 c h
    · exact ttuCands_name_ne_star (List.mem_filter.mp h).1

/-! ## 3. The re-pointed scheduler pieces -/

/-- A tupleset feeder is among the round's changes: some row's cone holds the tupleset node of
    a non-pure TTU member of `k`, on `k`'s own object. -/
def tuplesetRow (S : Schema) (σ : GraphState) (n : Nat) (k : String × String × String) : Bool :=
  (σ.frontierRowsAbove n).any (fun d => (σ.affectedObjects d).any (fun v =>
    v.type == k.1 && v.name == k.2.2 && match S.lookup (k.1, k.2.1) with
      | none => false
      | some e => (derivedTtus S k.1 e).any (fun p => p.2 == v.pred)))

/-- **The scope of a key in the T driver** (`TK-349`): the round's scope, except that a key whose
    own tupleset changed is reconciled for everyone. The row of a parent tuple names the PARENT
    as its source, and a changed parent moves whoever the old or the new one admits, none of
    whom reaches the parent node. `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`
    schedules its `tupleset_feeders` with scope `None` for the same reason. Without this
    clause a removed parent leaves its viewers with access
    (`ScopeWitness.lean::tupleset_needs_everyone`). -/
def scopeOfT (S : Schema) (σ : GraphState) (n : Nat) (k : String × String × String) : Scope :=
  if tuplesetRow S σ n k then none else σ.roundScope n

/-- On a `ComputedOrDirect` def no tupleset feeds the key directly. -/
theorem tuplesetRow_false {S : Schema} {σ : GraphState} {n : Nat} {k : String × String × String}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e)
    (hd : isDerived S (k.1, k.2.1) = true) : tuplesetRow S σ n k = false := by
  unfold tuplesetRow
  cases hlk : S.lookup (k.1, k.2.1) with
  | none => simp
  | some e => simp [derivedTtus, exprTtus_nil_of_computedOrDirect (hCD _ e hlk hd)]

/-- …so its scope is the round's. -/
theorem scopeOfT_eq {S : Schema} {σ : GraphState} {n : Nat} {k : String × String × String}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e)
    (hd : isDerived S (k.1, k.2.1) = true) : scopeOfT S σ n k = σ.roundScope n := by
  simp [scopeOfT, tuplesetRow_false hCD hd]

/-- `CascadeStrataAssemble.lean::enumJobs2At` over the widened job, with a scope per key
    (`scopeOfT`: the round's or everyone, never something smaller than the round's). -/
def enumJobs2AtT (S : Schema) (T : Store) (σe : GraphState)
    (sc : String × String × String → Scope)
    (keys : List (String × String × String)) : List W3cJob :=
  keys.filterMap (fun k =>
    (S.lookup (k.1, k.2.1)).map (fun e => (enumJob2DT σe T k.1 k.2.2 k.2.1 e).restrict (sc k)))

/-- `CascadeStrata.lean::cascadeKeysAbove` over `affectedKeysT` (deduplicated, as there). -/
def cascadeKeysAboveT (S : Schema) (σ : GraphState) (n : Nat) : List (String × String × String) :=
  ((σ.frontierRowsAbove n).flatMap (affectedKeysT S σ)).eraseDups

/-- The round's key set is unchanged on the fragment. -/
theorem cascadeKeysAboveT_eq {S : Schema} {σ : GraphState} {n : Nat}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    cascadeKeysAboveT S σ n = cascadeKeysAbove S σ n := by
  unfold cascadeKeysAboveT cascadeKeysAbove
  have : affectedKeysT S σ = affectedKeys S σ := funext (fun d => affectedKeysT_eq_affectedKeys hCD)
  rw [this]

/-- `CascadeStrata.lean::runCascade2` with the quiescence check read through `affectedKeysT`:
    a row that dirties a key only through a TTU channel must also abort the leg. -/
def runCascade2T (S : Schema) (T : Store) (σ : GraphState) (jobs1 jobs2 : List W3cJob) :
    GraphState :=
  if ((reconcileJobsLR S T (reconcileJobsLR S T σ jobs1) jobs2).frontierRowsAbove
        ((reconcileJobsLR S T σ jobs1).frontierMax (σ.frontierMax σ.watermark))).all
      (fun d =>
        (affectedKeysT S (reconcileJobsLR S T (reconcileJobsLR S T σ jobs1) jobs2) d).isEmpty)
  then { reconcileJobsLR S T (reconcileJobsLR S T σ jobs1) jobs2 with
         watermark := (reconcileJobsLR S T (reconcileJobsLR S T σ jobs1) jobs2).maxOutboxId }
  else σ

/-- `Exec.lean::drainedB` over `affectedKeysT`. -/
def drainedBT (S : Schema) (σ : GraphState) : Bool :=
  (σ.frontierRows.flatMap (affectedKeysT S σ)).isEmpty

/-! ## 4. The T-driver: `Exec.lean`'s drivers, verbatim, over the T scheduler -/

/-- Round-1 jobs (`CascadeStrataAssemble.lean::enumJobs2R1`). -/
def enumJobs2R1T (S : Schema) (T : Store) (σ : GraphState) : List W3cJob :=
  enumJobs2AtT S T σ (scopeOfT S σ σ.watermark) (cascadeKeysAboveT S σ σ.watermark)

/-- Round-2 jobs (`CascadeStrataAssemble.lean::enumJobs2R2`). -/
def enumJobs2R2T (S : Schema) (T : Store) (σ : GraphState) : List W3cJob :=
  enumJobs2AtT S T (reconcileJobsLR S T σ (enumJobs2R1T S T σ))
    (scopeOfT S (reconcileJobsLR S T σ (enumJobs2R1T S T σ)) (σ.frontierMax σ.watermark))
    (cascadeKeysAboveT S (reconcileJobsLR S T σ (enumJobs2R1T S T σ))
      (σ.frontierMax σ.watermark))

/-- One cascade leg (`Exec.lean::cascadeLeg`). -/
def cascadeLegT (S : Schema) (T : Store) (σ : GraphState) : GraphState :=
  runCascade2T S T σ (enumJobs2R1T S T σ) (enumJobs2R2T S T σ)

/-- `Exec.lean::graphRunAux` over `cascadeLegT`: same admission gate, same write leg. -/
def graphRunAuxT (S : Schema) : List Tuple → GraphState → Store → Option (GraphState × Store)
  | [], σ, T => some (σ, T)
  | t :: ts, σ, T =>
      if foldAdmitsBridgedB σ (rewriteClosureL S (rawWriteTuples S t)) then
        graphRunAuxT S ts (cascadeLegT S (t :: T) (σ.writeLoggedRules S t)) (t :: T)
      else none

/-- `Exec.lean::graphRunOpsAux` over `cascadeLegT`: same gates, same write and remove legs. -/
def graphRunOpsAuxT (S : Schema) : List GraphOp → GraphState → Store →
    Option (GraphState × Store)
  | [], σ, T => some (σ, T)
  | GraphOp.add t :: ops, σ, T =>
      if foldAdmitsBridgedB σ (rewriteClosureL S (rawWriteTuples S t)) then
        graphRunOpsAuxT S ops (cascadeLegT S (t :: T) (σ.writeLoggedRules S t)) (t :: T)
      else none
  | GraphOp.remove t :: ops, σ, T =>
      if removeGateB S σ T t then
        graphRunOpsAuxT S ops (cascadeLegT S (T.erase t) (σ.removeLoggedRules S t)) (T.erase t)
      else none


/-! ## 5. The whole T-driver IS the proved driver on the fragment (schema-level hypothesis only) -/

/-- On derived keys of a fragment schema the T job list IS the proved one, whenever the keys'
    scopes are the round's. -/
theorem enumJobs2AtT_eq_enumJobs2At {S : Schema} {T : Store} {σe : GraphState}
    {sck : String × String × String → Scope} {sc : Scope}
    {keys : List (String × String × String)}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e)
    (hder : ∀ k ∈ keys, isDerived S (k.1, k.2.1) = true) (hsc : ∀ k ∈ keys, sck k = sc) :
    enumJobs2AtT S T σe sck keys = enumJobs2At S T σe sc keys := by
  unfold enumJobs2AtT enumJobs2At
  apply List.filterMap_congr
  intro k hk
  cases hlk : S.lookup (k.1, k.2.1) with
  | none => rfl
  | some e => simp [enumJob2DT_eq_enumJob2D (hCD _ e hlk (hder k hk)), hsc k hk]

/-- Round 1 is unchanged on the fragment. -/
theorem enumJobs2R1T_eq {S : Schema} {T : Store} {σ : GraphState}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    enumJobs2R1T S T σ = enumJobs2R1 S T σ := by
  unfold enumJobs2R1T enumJobs2R1
  rw [cascadeKeysAboveT_eq hCD]
  exact enumJobs2AtT_eq_enumJobs2At hCD (fun k hk => (mem_cascadeKeysAbove_props hk).1)
    (fun k hk => scopeOfT_eq hCD (mem_cascadeKeysAbove_props hk).1)

/-- Round 2 is unchanged on the fragment. -/
theorem enumJobs2R2T_eq {S : Schema} {T : Store} {σ : GraphState}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    enumJobs2R2T S T σ = enumJobs2R2 S T σ := by
  unfold enumJobs2R2T enumJobs2R2
  rw [enumJobs2R1T_eq hCD, cascadeKeysAboveT_eq hCD]
  exact enumJobs2AtT_eq_enumJobs2At hCD (fun k hk => (mem_cascadeKeysAbove_props hk).1)
    (fun k hk => scopeOfT_eq hCD (mem_cascadeKeysAbove_props hk).1)

/-- The two-round pass is unchanged on the fragment. -/
theorem runCascade2T_eq {S : Schema} {T : Store} {σ : GraphState} {j1 j2 : List W3cJob}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    runCascade2T S T σ j1 j2 = runCascade2 S T σ j1 j2 := by
  unfold runCascade2T runCascade2
  have : ∀ σ', affectedKeysT S σ' = affectedKeys S σ' :=
    fun σ' => funext (fun d => affectedKeysT_eq_affectedKeys hCD)
  simp only [this]

/-- **One T leg IS one proved leg on the fragment** (schema-level premise, any state). -/
theorem cascadeLegT_eq {S : Schema} {T : Store} {σ : GraphState}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    cascadeLegT S T σ = cascadeLeg S T σ := by
  unfold cascadeLegT cascadeLeg
  rw [enumJobs2R1T_eq hCD, enumJobs2R2T_eq hCD, runCascade2T_eq hCD]

/-- The add-only T-driver IS `graphRunAux` on the fragment. -/
theorem graphRunAuxT_eq {S : Schema}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    ∀ (ts : List Tuple) (σ : GraphState) (T : Store),
      graphRunAuxT S ts σ T = graphRunAux S ts σ T := by
  intro ts
  induction ts with
  | nil => intro σ T; rfl
  | cons t ts ih =>
    intro σ T
    simp only [graphRunAuxT, graphRunAux, cascadeLegT_eq hCD, ih]

/-- The op-stream T-driver IS `graphRunOpsAux` on the fragment. -/
theorem graphRunOpsAuxT_eq {S : Schema}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    ∀ (ops : List GraphOp) (σ : GraphState) (T : Store),
      graphRunOpsAuxT S ops σ T = graphRunOpsAux S ops σ T := by
  intro ops
  induction ops with
  | nil => intro σ T; rfl
  | cons op ops ih =>
    intro σ T
    cases op with
    | add t => simp only [graphRunOpsAuxT, graphRunOpsAux, cascadeLegT_eq hCD, ih]
    | remove t => simp only [graphRunOpsAuxT, graphRunOpsAux, cascadeLegT_eq hCD, ih]

/-- The drained check is unchanged on the fragment. -/
theorem drainedBT_eq {S : Schema} {σ : GraphState}
    (hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e) :
    drainedBT S σ = drainedB S σ := by
  unfold drainedBT drainedB cascadeKeys
  have : affectedKeysT S σ = affectedKeys S σ := funext (fun d => affectedKeysT_eq_affectedKeys hCD)
  rw [this]

/-- The add-only T-driver from the empty state: what `zcli` runs (`Cli.lean`). -/
def graphRunT (S : Schema) (ts : List Tuple) : Option (GraphState × Store) :=
  graphRunAuxT S ts (emptyState S) []

/-- The op-stream T-driver from the empty state: what `zcli` runs on an `"ops"` request. -/
def graphRunOpsT (S : Schema) (ops : List GraphOp) : Option (GraphState × Store) :=
  graphRunOpsAuxT S ops (emptyState S) []

/-- **The capstone for the T-driver**: what a zcli re-pointed at `graphRunT`/`drainedBT` prints is
    `semR` under the SAME premises as today's headline `graphRun_check_eq_semR`. No existing theorem
    statement or proof is touched: this is the old theorem transported along the driver equality. -/
theorem graphRunT_check_eq_semR {S : Schema} {ts : List Tuple} {σ : GraphState}
    {T : Store} (hrun : graphRunT S ts = some (σ, T)) (hdr : drainedBT S σ = true)
    (hA : GraphAdmission S T) (hF : W4Fragment S T) (q : Query)
    (hqs : q.subject.name = STAR → q.subject.predicate = BARE)
    (hqo : q.object.name ≠ STAR) :
    GraphModel.checkPublicR σ q = semR S T q := by
  have hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e :=
    fun k e hlk hd => hF.computedOrDirect k.1 k.2 e hlk hd
  unfold graphRunT at hrun
  rw [graphRunAuxT_eq hCD] at hrun
  rw [drainedBT_eq hCD] at hdr
  exact graphRun_check_eq_semR hrun hdr hA hF q hqs hqo

/-- The op-stream twin of `graphRunT_check_eq_semR` (`SelfRead.lean::graphRunOps_check_eq_semR`
    transported). -/
theorem graphRunOpsT_check_eq_semR {S : Schema} {ops : List GraphOp} {σ : GraphState}
    {T : Store} (hrun : graphRunOpsT S ops = some (σ, T)) (hdr : drainedBT S σ = true)
    (hA : GraphAdmission S T) (hF : W4Fragment S T) (q : Query)
    (hqs : q.subject.name = STAR → q.subject.predicate = BARE)
    (hqo : q.object.name ≠ STAR) :
    GraphModel.checkPublicR σ q = semR S T q := by
  have hCD : ∀ k e, S.lookup k = some e → isDerived S k = true → ComputedOrDirect e :=
    fun k e hlk hd => hF.computedOrDirect k.1 k.2 e hlk hd
  unfold graphRunOpsT at hrun
  rw [graphRunOpsAuxT_eq hCD] at hrun
  rw [drainedBT_eq hCD] at hdr
  exact graphRunOps_check_eq_semR hrun hdr hA hF q hqs hqo

/-- **The printed answer VECTOR of the T-driver is `semR`, pointwise**: the twin of
    `SelfRead.lean::graphModeAnswersR_eq_semR`, stated about the driver `zcli` actually calls. -/
theorem graphModeAnswersRT_eq_semR {S : Schema} {ts : List Tuple} {σ : GraphState}
    {T : Store} {qs : List Query}
    (hrun : graphRunT S ts = some (σ, T)) (hdr : drainedBT S σ = true)
    (hA : GraphAdmission S T) (hF : W4Fragment S T)
    (hqs : ∀ q ∈ qs, q.subject.name = STAR → q.subject.predicate = BARE)
    (hqo : ∀ q ∈ qs, q.object.name ≠ STAR) :
    graphModeAnswersR σ qs = qs.map (fun q => semR S T q) := by
  unfold graphModeAnswersR
  refine List.map_congr_left ?_
  intro q hq
  exact graphRunT_check_eq_semR hrun hdr hA hF q (hqs q hq) (hqo q hq)

end Zanzibar
