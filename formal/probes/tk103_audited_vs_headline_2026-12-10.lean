/-
  `TK-103` -- which AUDITED Lean names do the HEADLINE theorems actually rest on?
  Generalises `p14_collapse_closure_2026-09-23.lean` (same closure method) from eight roots
  to the full `HEADLINE_AUDITS` set of `formal/verify.sh` (26 theorems) and intersects the
  union closure with `formal/audited_theorems.txt`. Kept OUTSIDE the lake package on purpose
  (not part of the gated build; evidence that can be re-run). Run from formal/lean:

      export PATH="$HOME/.elan/bin:$PATH"
      cd formal/lean && lake env lean ../probes/tk103_audited_vs_headline_2026-12-10.lean

  OUTPUT (one line each, grep-able): `ROOTNAME <name>` per root (pinned against verify.sh::HEADLINE_AUDITS), `ROOTS <n> of <m>; union closure <size>`, `IN <name>` / `OUT <name>` /
  `UNRESOLVED <name>` per audited name, then `SUMMARY ...` and `CONTROL ...` lines.
  An audited name `n` is resolved as `Zanzibar.n` first (Audit.lean is `namespace Zanzibar`),
  then as `n`.

  CONTROLS (the instrument must say both YES and NO):
    * POSITIVE -- every root is IN the union closure, and `reachedByW3d2_reach_collapse_root_d`
      (the P14 positive control) is IN it.
    * NEGATIVE -- `Zanzibar.P4Bridge.bridge_holds_Sw` (a `by decide` witness nothing imports)
      must be OUT.
  A run where a control fails prints `CONTROL FAIL` and is a broken instrument, not a finding.
-/
import Lean
import ZanzibarProofs
open Lean Elab Command

namespace TK103Probe

def inProject (env : Environment) (n : Name) : Bool :=
  match env.getModuleIdxFor? n with
  | some idx => (`ZanzibarProofs).isPrefixOf (env.header.moduleNames[idx.toNat]!)
  | none => true

partial def closure (env : Environment) (roots : List Name) : NameSet := Id.run do
  let mut seen : NameSet := {}
  let mut work := roots
  while !work.isEmpty do
    match work with
    | [] => pure ()
    | n :: rest =>
      work := rest
      if seen.contains n then continue
      seen := seen.insert n
      if !inProject env n then continue
      match env.find? n with
      | some ci => work := ci.getUsedConstantsAsSet.toList ++ work
      | none => pure ()
  return seen

def headline : List String := [
  "setEngine_correct", "sem_fuel_stable", "stratify_none_iff_cycle",
  "stratify_topological", "pathCount_addEdge", "pathCount_removeEdge", "runCascade2_no_abort",
  "cascade2_drains", "graph_correct", "graph_correct_public", "graph_reached_inv",
  "backend_equivalence", "exclusion_effective", "no_ghost_grant", "graphRun_reached",
  "graphRun_check_eq_sem", "graphModeAnswers_eq_sem",
  "semR_fuel_stable", "setEngine_correctR", "graph_correctR", "graph_correct_publicR",
  "backend_equivalenceR", "exclusion_effectiveR", "no_ghost_grantR", "graphRun_check_eq_semR",
  "graphModeAnswersR_eq_semR"]

def resolve (env : Environment) (s : String) : Option Name :=
  let n := s.toName
  if (env.find? (`Zanzibar ++ n)).isSome then some (`Zanzibar ++ n)
  else if (env.find? n).isSome then some n else none

#eval show CommandElabM Unit from do
  let env ← getEnv
  let txt ← liftM (m := IO) (IO.FS.readFile "../audited_theorems.txt")
  let audited := (txt.splitOn "\n").map (fun l => l.replace "\r" "") |>.filter (fun l => l != "" && !l.startsWith "#" && !l.startsWith " ")
  let hs := headline
  let mut out := ""
  for h in hs do out := out ++ s!"ROOTNAME {h}\n"
  let mut roots : List Name := []
  for h in hs do
    match resolve env h with
    | some n => roots := n :: roots
    | none => out := out ++ s!"ROOT MISSING {h}\n"
  let c := closure env roots
  out := out ++ s!"ROOTS {roots.length} of {hs.length}; union closure {c.size}\n"
  let mut nin := 0
  let mut nout := 0
  let mut nun := 0
  for a in audited do
    match resolve env a with
    | none => out := out ++ s!"UNRESOLVED {a}\n"; nun := nun + 1
    | some n =>
      if c.contains n then
        out := out ++ s!"IN {a}\n"; nin := nin + 1
      else
        out := out ++ s!"OUT {a}\n"; nout := nout + 1
  out := out ++ s!"SUMMARY audited {audited.length} IN {nin} OUT {nout} UNRESOLVED {nun}\n"
  let posOk := roots.all c.contains && c.contains `Zanzibar.reachedByW3d2_reach_collapse_root_d
  let negOk := !(c.contains `Zanzibar.P4Bridge.bridge_holds_Sw) &&
               (env.find? `Zanzibar.P4Bridge.bridge_holds_Sw).isSome
  out := out ++ s!"CONTROL positive {posOk} negative {negOk}\n"
  if !(posOk && negOk) then out := out ++ "CONTROL FAIL\n"
  logInfo out

end TK103Probe
