import ZanzibarProofs.GraphIndex.TtuDriver
import ZanzibarProofs.GraphIndex.AdmissionDecide

/-!
# What a round's scope must hold: two machine-checked traps (`TK-349`)

A cascade reconciles each dirty key for the round's changed subjects only
(`CascadeStrata.lean::GraphState.roundScope`). Two tempting smaller scopes give a stale ALLOW,
and both are decided here on the shipped definitions.

* **A scope per key** (`per_key_is_unsound`). "Reconcile a key for the subjects of the rows
  whose cone reaches it" looks sharper. Remove one parent tuple whose closure holds TWO edges
  on one path: the row of the first edge no longer reaches the key, because the second edge is
  gone, and the row of the second no longer has the person behind it, because the first is
  gone. Neither names her for the key. The round's scope does, since it takes every row's
  source.
* **No special case for a changed tupleset** (`tupleset_needs_everyone`). The row of a parent
  tuple names the parent, and none of the people the parent admits reaches the parent node.

Python has one scope per key and is not caught by the first trap: it writes one outbox row per
changed closure PAIR, recorded as each edge flips, so the person's own row names the key. The
model has one row per edge (`Cascade.lean`, decision 1) and reconstructs the rest.

Two of the decisions run in the KERNEL (`decide +kernel`, no extra axiom): the elaborator's
evaluator runs out of recursion depth on a two-round leg over seven relations, and its budget is
not raised here (`Exec.lean`, the note after `graphRunOps_writeRemove_edge_neutral`).
-/

namespace Zanzibar
open GraphModel

namespace ScopeWitness

/-- `doc#r1 := t1 from parent`, `doc#r2 := t2 from parent`, `can := r2 but not blk`; a
    `folder#t2` may be granted to a `doc#r1`. -/
def Sx : Schema :=
  ⟨[(("folder", "t1"), .direct [("user", BARE, false)]),
    (("folder", "t2"), .direct [("doc", "r1", false)]),
    (("doc", "parent"), .direct [("folder", BARE, false)]),
    (("doc", "r1"), .ttu "t1" "parent"),
    (("doc", "r2"), .ttu "t2" "parent"),
    (("doc", "blk"), .direct [("user", BARE, false)]),
    (("doc", "can"), .excl (.computed "r2") (.computed "blk"))], []⟩

/-- `folder:f parent doc:d`: its closure holds both edges of ann's path to `can@doc:d`. -/
def par : Tuple := ⟨⟨"folder", "f", BARE⟩, "parent", ⟨"doc", "d"⟩⟩

def ops0 : List GraphOp :=
  [.add ⟨⟨"user", "ann", BARE⟩, "t1", ⟨"folder", "f"⟩⟩,
   .add ⟨⟨"doc", "d", "r1"⟩, "t2", ⟨"folder", "f"⟩⟩,
   .add par]

def qx : Query := ⟨⟨"user", "ann", BARE⟩, "can", ⟨"doc", "d"⟩⟩

/-- The tempting per-key scope: `roundScope`, over the rows that map to the key alone. -/
def perKeyScope (S : Schema) (σ : GraphState) (n : Nat) (k : String × String × String) : Scope :=
  GraphState.roundScope
    { σ with outbox := σ.outbox.filter (fun d => (affectedKeysT S σ d).contains k) } n

/-- `TtuDriver.lean::cascadeLegT` with a scope function of our choosing. -/
def legWith (sc : Schema → GraphState → Nat → String × String × String → Scope)
    (S : Schema) (T : Store) (σ : GraphState) : GraphState :=
  let jobs1 := enumJobs2AtT S T σ (sc S σ σ.watermark) (cascadeKeysAboveT S σ σ.watermark)
  let mid := reconcileJobsLR S T σ jobs1
  runCascade2T S T σ jobs1
    (enumJobs2AtT S T mid (sc S mid (σ.frontierMax σ.watermark))
      (cascadeKeysAboveT S mid (σ.frontierMax σ.watermark)))

/-- The harness is the driver: with the shipped scope it IS `cascadeLegT`. -/
theorem legWith_scopeOfT (S : Schema) (T : Store) (σ : GraphState) :
    legWith scopeOfT S T σ = cascadeLegT S T σ := rfl

/-- Run `ops`, retract `t` with the chosen scope, and read: (index answer, drained, spec). -/
def retractWith (sc : Schema → GraphState → Nat → String × String × String → Scope)
    (S : Schema) (ops : List GraphOp) (t : Tuple) (q : Query) : Option (Bool × Bool × Bool) :=
  (graphRunOpsT S ops).map (fun p =>
    let σ' := legWith sc S (p.2.erase t) (p.1.removeLoggedRules S t)
    (GraphModel.checkPublicR σ' q, drainedBT S σ', semR S (p.2.erase t) q))

/-- Ann can, before; the shipped scope revokes her with the parent. -/
theorem round_scope_revokes :
    (graphRunOpsT Sx ops0).map (fun p => (GraphModel.checkPublicR p.1 qx, semR Sx p.2 qx))
        = some (true, true) ∧
      retractWith scopeOfT Sx ops0 par qx = some (false, true, false) :=
  ⟨by decide, by decide +kernel⟩

/-- **A scope per key leaves her in**: the leg drains, the spec denies, the index allows. -/
theorem per_key_is_unsound :
    retractWith perKeyScope Sx ops0 par qx = some (true, true, false) := by
  decide +kernel

/-- The trap is INSIDE the proved fragment: after the retraction the store satisfies every
    premise of the headline, so a per-key scope would have made the headline false. -/
theorem trap_in_fragment :
    GraphAdmission Sx ([⟨⟨"doc", "d", "r1"⟩, "t2", ⟨"folder", "f"⟩⟩,
        ⟨⟨"user", "ann", BARE⟩, "t1", ⟨"folder", "f"⟩⟩] : Store) ∧
      W4Fragment Sx ([⟨⟨"doc", "d", "r1"⟩, "t2", ⟨"folder", "f"⟩⟩,
        ⟨⟨"user", "ann", BARE⟩, "t1", ⟨"folder", "f"⟩⟩] : Store) :=
  (headlinePremiseB_iff Sx _).mp (by decide)

/-- **The scope is not everyone in disguise**: with bob on another folder, the retraction's
    round is scoped, to a list with ann in it and bob not. (A `roundScope` that always fell
    back to `none` would satisfy every correctness theorem of this chain.) -/
theorem round_is_scoped :
    (graphRunOpsT Sx (.add ⟨⟨"user", "bob", BARE⟩, "t1", ⟨"folder", "g"⟩⟩ :: ops0)).map
        (fun p => (p.1.removeLoggedRules Sx par).roundScope p.1.watermark |>.map
          (fun A => (A.contains (subjNode ⟨"user", "ann", BARE⟩),
            A.contains (subjNode ⟨"user", "bob", BARE⟩))))
      = some (some (true, false)) := by
  decide +kernel

/-! ## The tupleset -/

/-- `doc#can := view from parent` over a DERIVED `folder#view`: a plan of kind `derived-ttu`. -/
def Sp : Schema :=
  ⟨[(("folder", "ok"), .direct [("user", BARE, false)]),
    (("folder", "blk"), .direct [("user", BARE, false)]),
    (("folder", "view"), .excl (.computed "ok") (.computed "blk")),
    (("doc", "parent"), .direct [("folder", BARE, false)]),
    (("doc", "can"), .ttu "view" "parent")], []⟩

def ops1 : List GraphOp :=
  [.add ⟨⟨"user", "ann", BARE⟩, "ok", ⟨"folder", "f"⟩⟩, .add par]

theorem tupleset_scope_revokes :
    (graphRunOpsT Sp ops1).map (fun p => (GraphModel.checkPublicR p.1 qx, semR Sp p.2 qx))
        = some (true, true) ∧
      retractWith scopeOfT Sp ops1 par qx = some (false, true, false) := by
  decide

/-- **Without `tuplesetRow` a removed parent keeps its viewers.** -/
theorem tupleset_needs_everyone :
    retractWith (fun _ σ n _ => σ.roundScope n) Sp ops1 par qx = some (true, true, false) := by
  decide

end ScopeWitness

end Zanzibar
