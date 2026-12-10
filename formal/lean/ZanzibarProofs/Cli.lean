import ZanzibarProofs.Spec.Semantics
import ZanzibarProofs.GraphIndex.Exec
import ZanzibarProofs.GraphIndex.FragmentDecide
import ZanzibarProofs.GraphIndex.AdmissionDecide
import ZanzibarProofs.GraphIndex.LeafRules
import ZanzibarProofs.GraphIndex.SelfRead
import ZanzibarProofs.GraphIndex.TtuDriver
import Lean.Data.Json

/-!
# Conformance CLI — the executable spec as a JSON oracle

`SEMANTICS.md` §10 (conformance C1). Reads a JSON request file and prints the
spec's answers, so the Python harness can compare `sem` against the oracle and the
two backends six ways.

Request format (the Python harness folds n-ary `or`/`and` into binary nodes):
```json
{ "mode": "spec" | "graph" | "graph-state" | "fragment" | "leaf-rules"
            (optional, default "spec"),
  "schema": { "defs": [ [[type, rel], <expr>], ... ],
              "objectWildcards": [ [type, rel], ... ] },
  "tuples": [ {"sp":.., "st":.., "sn":.., "rel":.., "ot":.., "on":..}, ... ],
  "ops":    [ {"op": "add"|"remove", "sp":.., ...}, ... ]  (optional),
  "queries": [ {"sp":.., "st":.., "sn":.., "rel":.., "ot":.., "on":..}, ... ] }
```
The optional `"ops"` field (graph / graph-state modes only) is an interleaved
add/remove op stream driven by `graphRunOps` (`GraphIndex/Exec.lean`): per op one
chain leg (`write` for add / the runtime-gated `remove` for remove) then one
cascade leg. Absent `"ops"` ⇒ the add-only `graphRun` over `"tuples"` (unchanged).
`<expr>` is one of: `{"direct": [[type,pred,wild], ...]}`, `{"computed": rel}`,
`{"ttu": [targetRel, tuplesetRel]}`, `{"union": [e,e]}`, `{"inter": [e,e]}`,
`{"excl": [base, subtract]}`.

Modes (Phase 6 — graph-state conformance):
* `"spec"` (default) — answer each query with the executable spec `semR`
  (`Spec/SelfRelation.lean`: OpenFGA's implicit userset self-relation, TK144). Before
  TK144 this printed the non-reflexive `sem`, which the residue still realises.
* `"graph"` — run the OPERATIONAL graph model (`graphRun`: per input tuple one
  admitted logged write + one two-round cascade leg — the `ReachedBy` chain's
  own constructors, `GraphIndex/Exec.lean`), then answer each query with the
  PUBLIC graph read `GraphModel.checkPublicR` (TK144: the reflexive read,
  `GraphIndex/SelfRead.lean`), via the pinned `graphModeAnswersR`
  (the fenced entry — Python's `WildcardIndex.check`, not `_check_internal`;
  migrated 2026-08-28c). With an `"ops"` field, runs `graphRunOps` over
  the add/remove stream instead (a remove is the `ReachedByW3d2E.remove`
  constructor, whose guard `removeGateB` decides at runtime — fail-closed on a
  gate miss). Errors (nonzero exit) if an op fails its gate / a write fails edge
  admission (rc 2) or the final state is not drained (rc 3) — those inputs are
  outside the proved scope and MUST NOT silently produce answers.
* `"graph-state"` — run the SAME `graphRun` fold under the SAME rc 2/3 gates,
  but instead of query answers emit the final materialized state as canonical
  JSON: `{"edges": [...], "residues": [...]}` (state-LEVEL conformance,
  FINAL_REVIEW §4(a)). Queries in the request are ignored. Canonical form and
  the documented projections:
    - `edges`: the direct-edge SET (each `[[type,name,pred,variant],
      [type,name,pred,variant]]`, variant in `""`/`"any"`/`"all"` — the Python
      `Node.wildcard` encoding), sorted + deduplicated.
    - `edgeCounts`: the same edges with their MULTIPLICITY, `[[subj,obj],n]`,
      sorted. Added 2026-07-29 when `CORRESPONDENCE.md` §7.2 was adjudicated.
      The old wording here justified the `edges` dedup by saying "the model's
      edge LIST carries multiplicity where Python ref-counts one `Edge` row
      (`direct_edge_count`)" — i.e. that the two multiplicities CORRESPOND and
      only the representation differs. **That is false on the derived arm**:
      Python writes a processor-derived edge by a presence DIFF
      (`src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subject`, `want_edge and not has_edge`),
      so its `direct_edge_count` is always 0 or 1, while the model's list
      multiplicity doubles per cascade leg. `edges` stays deduplicated (it is
      what the equality gate compares); `edgeCounts` exists so the divergence is
      MEASURED rather than hidden — see `extractor.py` projection P3.
    - `residues`: every persisted residue row as `[[type,objName,relation],
      stars, neg, upos]` with `stars` a sorted list of `[type,pred]` shapes and
      `neg`/`upos` sorted lists of `[type,name,pred]` subjects. Rows are
      emitted RAW, including all-empty rows the model stores where Python
      deletes them (`src/zanzibar/graphindex/processor.py::DeltaProcessor._store_residue` — "empty residues are
      deleted, never stored"); the Python-side comparison applies that
      documented drop-empty projection, so the divergence stays observable
      here.
    - residue-key enumeration honesty: `GraphState.residue` is a function, so
      the dump enumerates candidate keys `objNode ⟨dt, on⟩ R` over every
      derived `(dt, R)` in the schema and every name occurring in the
      accumulated store or in `σ.nodes` (incl. `'*'`). That is exhaustive for
      the operational chain: `putResidue` is reached only through the cascade's
      job keys, whose object names come from outbox-delta nodes — all created
      by `writeDirect` (hence in `σ.nodes`/the store) — and from edge endpoints
      (in `σ.nodes` by `edgesClosed`).

* `"fragment"` (`DW-1`, 2026-09-23d) — decide `W4Fragment S T` at the static
  `"tuples"` store and emit `{"inFragment", "fields", "failures", "tainted"}`
  (`fragmentJson`): the per-field verdict of `GraphIndex/FragmentDecide.lean::
  w4FragmentFieldsB`, which `w4FragmentB_iff` proves EXACT in both directions,
  and the Lean `taintedKeys`. Queries are ignored; an `"ops"` stream is rc 5.
  Since `TK104` (2026-09-25) it also decides the OTHER half of the headline
  premise: `"admission"` is `{"admitted", "fields", "failures"}` from
  `GraphIndex/AdmissionDecide.lean::graphAdmissionFieldsB` (EXACT by
  `graphAdmissionB_iff`), and `"inPremise"` is `headlinePremiseB`, i.e.
  `GraphAdmission S T ∧ W4Fragment S T` (`headlinePremiseB_iff`). `"graph"` deliberately does NOT refuse an
  out-of-fragment input: `formal/conformance/test_conformance_graph.py::
  _DIFFERENTIAL_ONLY` exists to run exactly such corpora as an implementation
  differential, so the honest move is to REPORT the scope, not to delete the
  category (`docs/dw1-decidable-w4fragment-2026-09-23.md`).

* `"leaf-rules"` (`TK119`, 2026-10-14) — emit the model's compiled rewrite-rule set,
  `{"untainted": [...], "leaf": [...]}` (`leafRulesJson`): `"untainted"` is
  `GraphIndex/RulesWrite.lean::schemaRewrites S` and `"leaf"` is
  `GraphIndex/LeafRules.lean::leafRewrites S`, i.e. the two halves of
  `schemaRewritesL S`, kept apart so the Python side can check the split (and hence
  the Lean taint filter) too. Each rule is `[objectType, matchRel, outRel,
  "computed"]` or `[objectType, matchRel, outRel, "ttu", tuplesetTargetRel]`. The
  lists are RAW: Lean order, multiplicity kept (NOT `canonJsonArr`, which would
  deduplicate a doubled arm away). Tuples and queries are ignored; an `"ops"` stream
  is rc 5. `formal/conformance/test_conformance_leaf_rules.py` diffs this against the
  `Rule`s `src/zanzibar/schema/compiler.py::compile_ruleset` emits.

An unrecognized mode — a `"mode"` value that is present but not a string, or a
string other than `"spec"`/`"graph"`/`"graph-state"`/`"fragment"`/`"leaf-rules"` — is
rejected with rc 4
(stderr message). A mislabeled mode must never silently fall through to spec
answers, or the graph-vs-spec conformance pin would void.

Exit codes: 0 = answers/state printed · 1 = usage / JSON parse / decode error ·
2 = a graph op failed its gate (write admission / remove guard) · 3 = graph state
not drained · 4 = unrecognized mode · 5 = `"ops"` in spec, fragment or leaf-rules mode
(unsupported).

Output: a JSON array of booleans, one per query (spec/graph modes), the
canonical state object (graph-state mode), the premise report (fragment mode), or the
rule-set object (leaf-rules mode). Usage: `zcli <request.json>`.
-/

open Lean

namespace Zanzibar.Cli
open Zanzibar

private def getIdx (a : Array Json) (i : Nat) : Except String Json :=
  match a[i]? with
  | some v => .ok v
  | none => .error s!"array index {i} out of bounds"

partial def decodeExpr (j : Json) : Except String Expr := do
  if let .ok r := j.getObjVal? "direct" then
    let arr ← r.getArr?
    let rs ← arr.toList.mapM (fun e => do
      let a ← e.getArr?
      pure ((← (← getIdx a 0).getStr?), (← (← getIdx a 1).getStr?), (← (← getIdx a 2).getBool?)))
    return .direct rs
  else if let .ok r := j.getObjVal? "computed" then
    return .computed (← r.getStr?)
  else if let .ok r := j.getObjVal? "ttu" then
    let a ← r.getArr?
    return .ttu (← (← getIdx a 0).getStr?) (← (← getIdx a 1).getStr?)
  else if let .ok r := j.getObjVal? "union" then
    let a ← r.getArr?
    return .union (← decodeExpr (← getIdx a 0)) (← decodeExpr (← getIdx a 1))
  else if let .ok r := j.getObjVal? "inter" then
    let a ← r.getArr?
    return .inter (← decodeExpr (← getIdx a 0)) (← decodeExpr (← getIdx a 1))
  else if let .ok r := j.getObjVal? "excl" then
    let a ← r.getArr?
    return .excl (← decodeExpr (← getIdx a 0)) (← decodeExpr (← getIdx a 1))
  else
    .error s!"unknown expr node: {j.compress}"

def decodeTuple (j : Json) : Except String Tuple := do
  pure {
    subject := { predicate := ← (← j.getObjVal? "sp").getStr?,
                 type := ← (← j.getObjVal? "st").getStr?,
                 name := ← (← j.getObjVal? "sn").getStr? },
    relation := ← (← j.getObjVal? "rel").getStr?,
    object := { type := ← (← j.getObjVal? "ot").getStr?,
                name := ← (← j.getObjVal? "on").getStr? } }

def decodeQuery (j : Json) : Except String Query := do
  pure {
    subject := { predicate := ← (← j.getObjVal? "sp").getStr?,
                 type := ← (← j.getObjVal? "st").getStr?,
                 name := ← (← j.getObjVal? "sn").getStr? },
    relation := ← (← j.getObjVal? "rel").getStr?,
    object := { type := ← (← j.getObjVal? "ot").getStr?,
                name := ← (← j.getObjVal? "on").getStr? } }

def decodePair (j : Json) : Except String (String × String) := do
  let a ← j.getArr?
  pure (← (← getIdx a 0).getStr?, ← (← getIdx a 1).getStr?)

def decodeSchema (j : Json) : Except String Schema := do
  let defsJson ← (← j.getObjVal? "defs").getArr?
  let defs ← defsJson.toList.mapM (fun e => do
    let a ← e.getArr?
    let key ← decodePair (← getIdx a 0)
    let expr ← decodeExpr (← getIdx a 1)
    pure (key, expr))
  let owJson ← (← j.getObjVal? "objectWildcards").getArr?
  let ow ← owJson.toList.mapM decodePair
  pure { defs := defs, objectWildcards := ow }

def decodeRequest (j : Json) : Except String (Schema × Store × List Query) := do
  let S ← decodeSchema (← j.getObjVal? "schema")
  let tuplesJson ← (← j.getObjVal? "tuples").getArr?
  let T ← tuplesJson.toList.mapM decodeTuple
  let queriesJson ← (← j.getObjVal? "queries").getArr?
  let qs ← queriesJson.toList.mapM decodeQuery
  pure (S, T, qs)

/-- One driver op: `{"op": "add"|"remove", "sp":.., "st":.., "sn":.., "rel":..,
    "ot":.., "on":..}` — the tuple fields are decoded exactly as a stored tuple. -/
def decodeOp (j : Json) : Except String GraphOp := do
  let kind ← (← j.getObjVal? "op").getStr?
  let t ← decodeTuple j
  match kind with
  | "add" => pure (GraphOp.add t)
  | "remove" => pure (GraphOp.remove t)
  | other => .error s!"unknown op kind: {other} (expected \"add\"/\"remove\")"

/-- The optional `"ops"` field — the interleaved add/remove op stream for the
    graph / graph-state modes. `.ok none` when the key is absent (the add-only
    path over `"tuples"` is preserved verbatim); `.ok (some ops)` when present;
    `.error` on a malformed op. The graph modes drive `graphRunOps`; spec mode
    rejects any `"ops"` field (a remove has no spec-level meaning). -/
def decodeOps (j : Json) : Except String (Option (List GraphOp)) :=
  match j.getObjVal? "ops" with
  | .ok opsJson => do
    let arr ← opsJson.getArr?
    let ops ← arr.toList.mapM decodeOp
    pure (some ops)
  | .error _ => pure none

/-- The request mode string. `.ok "spec"` when the `"mode"` key is absent (the
    preserved default); the string value when present; `.error` when the key is
    present but not a string — a non-string `"mode"` must be rejected, never
    silently coerced to spec. Recognized-mode validation happens at dispatch. -/
def decodeMode (j : Json) : Except String String :=
  match j.getObjVal? "mode" with
  | .ok m =>
    match m.getStr? with
    | .ok s => .ok s
    | .error _ => .error s!"\"mode\" must be a string, got {m.compress}"
  | .error _ => .ok "spec"

def printAnswers (answers : List Bool) : IO UInt32 := do
  IO.println ((Json.arr (answers.map Json.bool).toArray).compress)
  pure 0

/-! ## Graph-state dump (mode `"graph-state"`) — driver-level, like the modes
above; the projections it applies are enumerated in the file header. -/

/-- The Python `Node.wildcard` encoding of a node variant
    (the `wildcard` column of `src/zanzibar/graphindex/models.py::Node`). -/
def variantStr : Variant → String
  | Variant.plain => ""
  | Variant.wAny => "any"
  | Variant.wAll => "all"

/-- A node key as `[type, name, pred, variant]`. -/
def nodeKeyJson (k : NodeKey) : Json :=
  Json.arr #[Json.str k.type, Json.str k.name, Json.str k.pred,
             Json.str (variantStr k.variant)]

/-- A direct edge as `[subjectNode, objectNode]`. -/
def edgeJson (e : NodeKey × NodeKey) : Json :=
  Json.arr #[nodeKeyJson e.1, nodeKeyJson e.2]

/-- A residue subject as `[type, name, pred]`. -/
def subjectJson (s : SubjectRef) : Json :=
  Json.arr #[Json.str s.type, Json.str s.name, Json.str s.predicate]

/-- A star shape as `[type, pred]`. -/
def shapeJson (sh : Shape) : Json :=
  Json.arr #[Json.str sh.1, Json.str sh.2]

/-- Canonicalize a JSON list: sort by compressed rendering (deterministic — the
    rendering is injective on values), drop exact duplicates. -/
def canonJsonArr (l : List Json) : Json :=
  let tagged := (l.map (fun j => (j.compress, j))).mergeSort
    (fun a b => (compare a.1 b.1).isLE)
  let rec dedup : List (String × Json) → List Json
    | [] => []
    | [x] => [x.2]
    | x :: y :: rest =>
        if x.1 == y.1 then dedup (y :: rest) else x.2 :: dedup (y :: rest)
  Json.arr (dedup tagged).toArray

/-- All persisted residue rows, enumerated over the candidate-key superset
    (see the header's enumeration-honesty note): derived `(dt, R)` defs ×
    every name in the accumulated store or in `σ.nodes` (incl. `'*'` — a
    wAll-keyed row, though unreachable for the chain, must not be silently
    missed if it ever appeared). All-empty rows are emitted too — dropping
    them is the Python side's documented projection, not ours. -/
def stateResidues (S : Schema) (σ : GraphState) (T : Store) : List Json :=
  let names := T.flatMap (fun t => [t.subject.name, t.object.name])
               ++ σ.nodes.map NodeKey.name
  S.defs.flatMap fun d =>
    if isDerived S d.1 then
      names.filterMap fun n =>
        match σ.residue (objNode ⟨d.1.1, n⟩ d.1.2) d.1.2 with
        | some res => some (Json.arr #[
            Json.arr #[Json.str d.1.1, Json.str n, Json.str d.1.2],
            canonJsonArr (res.stars.map shapeJson),
            canonJsonArr (res.neg.map subjectJson),
            canonJsonArr (res.upos.map subjectJson)])
        | none => none
    else []

/-- Run-length the SORTED tagged list into `(json, occurrences)` runs.

    A plain `foldl` (not structural recursion over a `dropWhile` suffix), so it
    needs no termination argument. Input must already be sorted by the tag. -/
def jsonRuns (l : List (String × Json)) : List (Json × Nat) :=
  (l.foldl (fun acc p =>
      match acc with
      | (s, j, n) :: rest =>
          if s == p.1 then (s, j, n + 1) :: rest
          else (p.1, p.2, 1) :: (s, j, n) :: rest
      | [] => [(p.1, p.2, 1)])
    ([] : List (String × Json × Nat))).reverse.map (fun t => (t.2.1, t.2.2))

/-- Edge MULTIPLICITIES as `[[subj, obj], count]`, canonically sorted.

    This is the only channel by which the model's edge multiplicity crosses the
    conformance seam. `GraphState.edges` is a genuine multiset — `State.lean`'s
    `addEdge` conses unconditionally and `Write.lean`'s `admitEdge` does not
    reject an already-present `a → b` — but `stateJson`'s `edges` array is
    de-duplicated by `canonJsonArr`, so before this field existed a multiplicity
    divergence was invisible to the Python state gate at TWO independent points
    (here, and `formal/conformance/extractor.py`'s set accumulation).
    See `formal/CORRESPONDENCE.md` §7.2 and `extractor.py` projection **P3**. -/
def edgeCountsJson (σ : GraphState) : Json :=
  let tagged := (σ.edges.map (fun e => ((edgeJson e).compress, edgeJson e))).mergeSort
    (fun a b => (compare a.1 b.1).isLE)
  Json.arr ((jsonRuns tagged).map
    (fun p => Json.arr #[p.1, Lean.toJson p.2])).toArray

/-- The canonical final-state object (mode `"graph-state"`). -/
def stateJson (S : Schema) (σ : GraphState) (T : Store) : Json :=
  Json.mkObj [
    ("edges", canonJsonArr (σ.edges.map edgeJson)),
    ("edgeCounts", edgeCountsJson σ),
    ("residues", canonJsonArr (stateResidues S σ T))]

/-! ## Fragment report (mode `"fragment"`) — `DW-1` -/

/-- The `W4Fragment` verdict at the request's schema and static store, per field
    (`GraphIndex/FragmentDecide.lean::w4FragmentFieldsB`, decided EXACTLY:
    `w4FragmentB_iff`), plus the failing field names and `taintedKeys S` — the Lean
    `isDerived` set, emitted so the Python side can pin its own taint computation
    against it. `"inFragment"` is `w4FragmentB S T`, the `W4Fragment` half only.
    `"admission"` is the `GraphAdmission` half, per field (`TK104`,
    `AdmissionDecide.lean::graphAdmissionFieldsB`), and `"inPremise"` is
    `headlinePremiseB S T`: `true` exactly when BOTH bundles hold, i.e. when every
    headline theorem's premise is met at this `(S, T)`. -/
def fragmentJson (S : Schema) (T : Store) : Json :=
  Json.mkObj [
    ("inPremise", Json.bool (headlinePremiseB S T)),
    ("admission", Json.mkObj [
      ("admitted", Json.bool (graphAdmissionB S T)),
      ("fields", Json.mkObj ((graphAdmissionFieldsB S T).map (fun p => (p.1, Json.bool p.2)))),
      ("failures", Json.arr ((graphAdmissionFailures S T).map Json.str).toArray)]),
    ("inFragment", Json.bool (w4FragmentB S T)),
    ("fields", Json.mkObj ((w4FragmentFieldsB S T).map (fun p => (p.1, Json.bool p.2)))),
    ("failures", Json.arr ((w4FragmentFailures S T).map Json.str).toArray),
    ("tainted", Json.arr ((taintedKeys S).map
      (fun k => Json.arr #[Json.str k.1, Json.str k.2])).toArray)]

/-! ## Compiled rule set (mode `"leaf-rules"`) — `TK119` -/

/-- One model rewrite rule (`GraphIndex/RulesWrite.lean::RRule`) as
    `[objectType, matchRel, outRel, "computed"]` or
    `[objectType, matchRel, outRel, "ttu", tuplesetTargetRel]`. -/
def rruleJson (r : RRule) : Json :=
  match r.kind with
  | .computed => Json.arr #[Json.str r.objectType, Json.str r.matchRel, Json.str r.outRel,
                            Json.str "computed"]
  | .ttu tr => Json.arr #[Json.str r.objectType, Json.str r.matchRel, Json.str r.outRel,
                          Json.str "ttu", Json.str tr]

/-- The model's compiled rule set, as its two halves: `schemaRewrites S` (the
    untainted fanout) and `leafRewrites S` (each derived key's closure leaves, targeting
    the minted `leafPred R i`). Their concatenation is `schemaRewritesL S`. RAW lists, in
    Lean order with multiplicity kept — `canonJsonArr` would deduplicate a doubled arm,
    which is a real difference the Python comparison must be able to see. -/
def leafRulesJson (S : Schema) : Json :=
  Json.mkObj [
    ("untainted", Json.arr ((schemaRewrites S).map rruleJson).toArray),
    ("leaf", Json.arr ((leafRewrites S).map rruleJson).toArray)]

def main (args : List String) : IO UInt32 := do
  match args with
  | [path] =>
    let contents ← IO.FS.readFile path
    match Json.parse contents with
    | .error e => IO.eprintln s!"parse error: {e}"; pure 1
    | .ok j =>
      match decodeRequest j with
      | .error e => IO.eprintln s!"decode error: {e}"; pure 1
      | .ok (S, T, qs) =>
        match decodeMode j with
        | .error e => IO.eprintln s!"mode error: {e}"; pure 4
        | .ok "graph" =>
          -- Phase 6: run the operational graph model; the honesty theorems
          -- (`graphRun_reached`/`graphRunOps_reached`,
          -- `graphRun_check_eq_semR`/`graphRunOps_check_eq_semR`, TK144) cover exactly
          -- what is printed here. Refuse to answer outside the proved scope.
          -- With an `"ops"` field, drive the interleaved add/remove op stream
          -- (`graphRunOps`); without it, the add-only `graphRun` over `"tuples"`
          -- (byte-identical to before).
          --
          -- TK-149 (2026-12-11): the driver called here is the TTU-widened T-driver
          -- (`GraphIndex/TtuDriver.lean::graphRunT` / `::graphRunOpsT` / `::drainedBT`),
          -- which adds the `.ttu`-in-derived-def candidate and scheduling sources the
          -- proved chain lacks. It is EQUAL to `graphRun` / `graphRunOps` / `drainedB`
          -- on every `ComputedOrDirect` schema (`::graphRunAuxT_eq`,
          -- `::graphRunOpsAuxT_eq`, `::drainedBT_eq`), and the capstones covering what is
          -- printed are `TtuDriver.lean::graphRunT_check_eq_semR` /
          -- `::graphRunOpsT_check_eq_semR` / `::graphModeAnswersRT_eq_semR`, under the
          -- SAME premises as the TK144 theorems above.
          --
          -- ⚠ The read is `SelfRead.lean::graphModeAnswersR` (TK144; before it,
          -- `Exec.lean::graphModeAnswers`), whose body is the PUBLIC reflexive
          -- `GraphModel.checkPublicR` — NOT an unfenced read (2026-08-28c). This
          -- driver is a PUBLIC surface: it corresponds to `src/zanzibar/graphindex/wildcard.py::
          -- WildcardIndex.check`, fenced since `BL-2`, not to `::_check_internal`.
          -- "Cover exactly what is printed here" is only true if the capstone theorems
          -- name the function this line calls, which is why the read is a NAMED,
          -- statement-pinned definition rather than a lambda spelled out here: see
          -- `graphModeAnswers`' docstring for the sabotage (495 passed with the read
          -- reverted) that proves the coupling is otherwise unpinned. Keep this call a
          -- bare application of `graphModeAnswersR`; inlining the read here would move it
          -- back outside the pin.
          match decodeOps j with
          | .error e => IO.eprintln s!"ops decode error: {e}"; pure 1
          | .ok opsOpt =>
            let run := match opsOpt with
              | some ops => graphRunOpsT S ops
              | none => graphRunT S T
            match run with
            | none =>
              IO.eprintln "graph mode: an op failed its runtime gate \
                (write admission / remove guard — outside the operational chain)"
              pure 2
            | some (σ, _) =>
              if drainedBT S σ then
                printAnswers (graphModeAnswersR σ qs)
              else do
                IO.eprintln "graph mode: final state not drained \
                  (outside the proved read scope)"
                pure 3
        | .ok "graph-state" =>
          -- Same driver + same rc 2/3 gates as graph mode; emits the final
          -- state instead of answers (queries ignored). Supports the `"ops"`
          -- stream too; the store passed to the residue enumeration is the
          -- chain store the driver accumulated.
          match decodeOps j with
          | .error e => IO.eprintln s!"ops decode error: {e}"; pure 1
          | .ok opsOpt =>
            let run := match opsOpt with
              | some ops => graphRunOpsT S ops
              | none => graphRunT S T
            match run with
            | none =>
              IO.eprintln "graph-state mode: an op failed its runtime gate \
                (write admission / remove guard — outside the operational chain)"
              pure 2
            | some (σ, Tc) =>
              if drainedBT S σ then do
                IO.println (stateJson S σ Tc).compress
                pure 0
              else do
                IO.eprintln "graph-state mode: final state not drained \
                  (outside the proved read scope)"
                pure 3
        | .ok "fragment" =>
          -- `DW-1`: report the decided `W4Fragment` verdict at the static store;
          -- queries are ignored. An `"ops"` stream is refused (rc 5): the store
          -- fields are about ONE store, and which store an op stream means is a
          -- choice this mode does not make silently.
          match decodeOps j with
          | .ok (some _) =>
            IO.eprintln "fragment mode does not support an \"ops\" stream \
              (it decides W4Fragment at the static \"tuples\" store)"
            pure 5
          | _ => do
            IO.println (fragmentJson S T).compress
            pure 0
        | .ok "leaf-rules" =>
          -- `TK119`: emit the model's compiled rule set (schema-only; tuples and
          -- queries are ignored). An `"ops"` stream is refused (rc 5), as in
          -- fragment mode: this mode reads no store, so an op stream is a request
          -- for something it does not do.
          match decodeOps j with
          | .ok (some _) =>
            IO.eprintln "leaf-rules mode does not support an \"ops\" stream \
              (it emits the schema's compiled rule set)"
            pure 5
          | _ => do
            IO.println (leafRulesJson S).compress
            pure 0
        | .ok "spec" =>
          -- Spec mode evaluates the spec `semR` (TK144) over the static store; an
          -- `"ops"` stream
          -- (removes especially) has no spec-level meaning and MUST be rejected
          -- rather than silently ignored (rc 5).
          match decodeOps j with
          | .ok (some _) =>
            IO.eprintln "spec mode does not support an \"ops\" stream \
              (use \"graph\"/\"graph-state\")"
            pure 5
          | _ => printAnswers (qs.map (fun q => semR S T q))
        | .ok other =>
          IO.eprintln s!"unknown mode: {other} \
            (expected \"spec\", \"graph\", \"graph-state\", \"fragment\", or \"leaf-rules\")"
          pure 4
  | _ => IO.eprintln "usage: zcli <request.json>"; pure 1

end Zanzibar.Cli

/-- Executable entry point. -/
def main (args : List String) : IO UInt32 := Zanzibar.Cli.main args
