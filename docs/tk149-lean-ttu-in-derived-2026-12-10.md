# `TK-149`: why the Lean graph model under-reports a `.ttu` arm inside a derived def, and what fixing it costs

**ACTIVE-PLAN, 2026-12-10.** Investigation only (agent, session 2026-12-10a); no file under `src/`, `tests/`, `formal/` was edited.
Corrections are appended dated at the top, never edited into the body. FROZEN when `TK-149` closes.
**2026-12-10, correction (claude-code/claude-fable-5-2):** §3 steps 1 and 2 are wrong in two places (`cands` does not read `enum2BaseD`; four patch sites carry no `ComputedOrDirect` hypothesis). Read §9 (Decision: not now, and what it takes) before §3.

Provenance labels: **READ** = cited `file::symbol` read first-hand 2026-12-10; **PROBE** = run first-hand
2026-12-10 (scripts in gitignored `.scratch/2026-12-10a/tk149_probe.py`, `tk149_probe2.py`; output quoted);
**REASONED** = inferred, not executed; **UNVERIFIED** = not checked. Line numbers omitted on purpose; the `file::symbol` is the anchor.

## 1. Verdict

- **Root cause (READ + PROBE):** it is NOT the evaluator and NOT `isPure`. It is the **candidate enumeration of the
  derived reconcile**. `GraphIndex/CascadeStrataEnum.lean::enumJob2D` builds its candidate subjects from
  `enum2Base` = `CascadeEnum.lean::leafConcretes` (via `hitsLeaf`) + `residueNamed`, and **both are driven only by
  `ReconcileCorrect.lean::computedRefs e`**, which returns `[]` for `.ttu` (and for `.direct`). A subject that
  reaches a derived def only through a `.ttu` arm is therefore never a candidate, so the reconcile never evaluates
  it, so Python's public edge `alice -> doc:d1#access` is never written. The same hole drops the userset candidate
  `folder:f1#viewer`, hence the two missing `upos` residue rows.
- **What is NOT broken (READ):** `Spec/Semantics.lean::evalE`/`ttuLeaf` evaluate `.ttu` correctly, including the
  from-chain identity rule (`s.type == pt && s.name == pn && s.predicate == targetRel`) that yields the `upos` row;
  `GraphState.checkFnR` (`CascadeStrata.lean`) reads through `evalE`; `Leaf.lean::isPure` allocates the closure
  leaf `access.0` (leaf rows are EQUAL after `TK132`, `test_leaf_rows_equal`); `Cascade.lean::affectedKeys`
  already schedules the key `(doc, access, d1)` from the LEAF delta (its first clause, `publicOfLeaf`), so the job
  exists, it just has the wrong candidate list. For the Direct arm the gap is closed by
  `storedDirectSubjects` / `freshDirectCands` (read from the fixed store `T`), `.ttu` has no such source.
- **Reproduction (PROBE, 2026-12-10, `zcli graph-state` vs Python, helper `formal/conformance/extractor.py`):**
  1. `access: viewer from parent but not banned`, `viewer(alice, folder:f1)`, `parent(f1, doc:d1)`: only-Python edge
     `(user:alice,'...') -> (doc:d1,access)`; Python residues `doc:d1#access` and `doc:d2#access` both
     `(∅,∅,{folder:f1#viewer})`, Lean none. Same without the exclusion tuple and with the tuples in the other order.
  2. Attribution control: `access: (viewer from parent or member) but not banned` with `member(bob, doc:d1)`:
     Lean writes bob's edge (found via `computedRefs = [member, banned]`) and MISSES alice (reaches only via the
     ttu arm). So the cause is "no candidate source for a ttu arm", not the exclusion or the TTU alone.
  3. Control: `access: [user] but not banned` with a stored Direct grant: Lean and Python agree (via
     `storedDirectSubjects`).
- **Direction and blast radius (READ, unchanged):** fail-closed (a missed ALLOW); outside `W4Fragment`
  (`FullScope.lean::W4Fragment.computedOrDirect` / `ReconcileCorrect.lean::ComputedOrDirect` maps `.ttu` to `False`);
  `formal/conformance/test_conformance_tk132_leaf_rows.py::test_residual_public_diff_is_exactly_the_c4_rows` pins it
  positively on 5 fixtures (`SlXt`, `SlXtR`, `StD`, `D`, `D_nested`) and goes red the moment it is fixed.

## 2. What touches the defect (measured by grep, READ, 2026-12-10)

| symbol | lines / files | role |
|---|---|---|
| `enum2Base` | 36 / 4 | base candidate list (leaf concretes + residue-named) |
| `enum2BaseD` | 20 / 3 | Direct-widened base = `enum2Base ++ storedDirectSubjects` (the template for the fix) |
| `enumJob2D` | 33 / 6 | the job the zcli graph mode and the headline path actually run |
| `freshDirectCands` | 12 / 4 | presence-diff on the Direct contribution |
| `leafConcretes` / `hitsLeaf` | 30 / 4; 4 / 1 | `computedRefs`-only reach test |
| `ComputedOrDirect` | 156 uses / 19 files | the shape hypothesis threaded through the cascade proofs |
| `ComputedOnly` | 431 uses / 27 files | same, narrower |
| `computedRefs` | 435 uses / 25 files | do NOT change its meaning (would move everything) |

Headline statements that mention the fragment: `Zanzibar.graph_correct`, `graph_correct_public`, `graph_reached_inv`
(`formal/headline_statements.txt`), all taking `hF : W4Fragment S T`.

## 3. Plan A (RECOMMENDED if done): extend the enumeration, theorems and fragment untouched

Mirror exactly how the Direct arm was added (`CascadeStrataEnum.lean::storedDirectSubjects`, `enum2BaseD`,
`storedDirectSubjects_computedOnly`, `enumJob2D_eq_enumJob2`).

1. `CascadeStrataEnum.lean`: new `storedTtuCands (σ) (T) (dt on) (e)`: for every `.ttu tr ts` in `exprTtus e`
   (`GraphIndex/State.lean::exprTtus`, READ) and every stored parent tuple `(pt,pn)` of `(dt,on,ts)` (same read as
   `Spec/Semantics.lean::ttuLeaf`, star parents skipped: `TtuStarFree` stays a precondition of the operational claim):
   (a) the bare, star-free nodes that reach `objNode ⟨pt,pn⟩ tr` or `wAllNode pt tr` (the ttu twin of `hitsLeaf`),
   (b) the from-chain userset subject `⟨pt,pn,tr⟩` itself (Python `_from_chain_keys`, ttu identity rule),
   (c) residue-named subjects of `(pt,pn,tr)` (Python `_ttu_target_upos_nodes`, the X4b lift).
   Append it to `enum2BaseD` (cands / negCands / uposCands all derive from that, `enumJob2D`).
2. Lemma `storedTtuCands_nil_of_computedOrDirect : ComputedOrDirect e → storedTtuCands σ T dt on e = []`
   (`exprTtus` is `[]` on a `.ttu`-free tree; the `.ttu` case of `ComputedOrDirect` is `False`). Then repair
   `enumJob2D_eq_enumJob2` and every place that unfolds `enum2BaseD` (`enumJob2D_negCands_subset`,
   `mem_enumJob2D_cands`, `w3dJobCoverage_enumJob2D`, `enumJobs2At_*`; 20 lines in 3 files) with
   `simp [storedTtuCands_nil_of_computedOrDirect hcd]`. Each already takes `hCO`/`hcd`, REASONED.
3. No change to `W4Fragment`, `computedRefs`, `affectedKeys`, `evalE`, `ComputedOrDirect`, any headline statement.
   So `headline_statements.txt` and the two `theorem-statement` rows of `correspondence_anchor_pin.txt` do NOT move
   (REASONED; verify by running `statement_pin.py`). `headline_definitions.txt` rows for `enum2BaseD` /
   `enumJob2D` move (definition text pinned); `audited_theorems.txt` is a superset rule, so only additions
   (`storedTtuCands_nil_of_computedOrDirect`, plus the `#print axioms` row in `Audit.lean`). No audited theorem is
   re-proved in meaning; their proofs gain one rewrite (REASONED, UNVERIFIED until built).
4. Conformance: flip `test_residual_public_diff_is_exactly_the_c4_rows` to equality (the five fixtures then agree on
   edges and residues); add ttu-in-derived fixtures incl. probe 2 above (attribution control) and a
   multi-parent case; they are NOT theorem-backed, so label them in `corpus.py` as outside `GRAPH_FRAGMENT`
   (header there says mode=graph on such a schema "compares two models no theorem relates"). `CORRESPONDENCE.md`
   §0 note and §7 get a dated FIXED-in-model line; DW-1's pre-check (`admissionB` for mode=graph) is NOT closed
   (the answer is now equal on the probed shapes, but still unproven).
5. Sabotage (each must go red): (S1) drop the (b) from-chain candidate -> `upos` rows missing, residual test red;
   (S2) drop (a) -> alice's edge missing; (S3) make `storedTtuCands` nonempty on a `.ttu`-free def -> the nil
   lemma will not build; (S4) a conformance fixture with a star parent must still match Python or be excluded
   by name (`TtuStarFree`).

**Size (REASONED): M.** 2 Lean files edited (`CascadeStrataEnum.lean`, possibly `CascadeEnum.lean` for a shared
`hitsLeafTtu`), ~1 new def + 1-3 new lemmas, ~6-12 existing proof sites to patch by a one-line `simp`, 1 conformance
module + corpus entries, 1 pin regeneration (`headline_definitions.txt`), `CORRESPONDENCE.md` edits. Lean rebuild
of every `CascadeStrata*` module (long, background). **Risk:** medium-low. The danger is a proof that relied on
`enum2BaseD σ T dt on R e = enum2Base ++ storedDirectSubjects` by `rfl`/`show`: the break is loud (build red), not
silent. A second risk is the model gaining ttu candidates but still missing other Python behaviour on such shapes
(derived target, star parents): the plan states them out of scope and pins one fixture for each as a positive
divergence, never an xfail.

## 4. Plan B (not recommended now): bring `.ttu` INTO the proved fragment

Add `ttu` to `ComputedOrDirect` (new class), prove the star/concrete split for ttu
(`CascadeEnum.lean::checkFn_eq_coveredFn_of_no_extra_cd` and `CascadeStrataEnum.lean::evalE_star_of_noConc` have an
explicit `| ttu tr ts => ... hcd.elim` case), the four `W3dJobCoverage` clauses with ttu candidates, `NoTtuTarget` /
`term` interplay (a ttu arm whose target is derived is exactly the `derived-ttu` kind, which also needs a trigger
from the TARGET's deltas in `affectedKeys`), and re-thread through ~156 `ComputedOrDirect` and ~431 `ComputedOnly`
uses in 19-27 files. `W4Fragment.computedOrDirect` changes, so `graph_correct`, `graph_correct_public`,
`graph_reached_inv` statements change (statement pins + anchor pins), `FragmentDecide.lean::w4FragmentB_iff`,
`Python w4_fragment_report` (differential-pinned, `test_conformance_fragment.py`), `TK-103`'s
`audited_closure.txt` closure split and a lot of audited names would be re-proved. **Size (REASONED): XL**, many
sessions, high risk, and the user's stated goal ("assurance honest and legible, perf a bound") is already served by
Plan A plus the pinned boundary. Only worth it if the owner wants ttu-in-boolean (the OpenFGA `viewer from parent but
not banned` idiom, Jira/Confluence first) PROVED rather than conformance-tested.

## 5. Plan C (cheapest, honest): refuse instead of answer

Wire `FragmentDecide.lean::w4FragmentB` as a `mode=graph` pre-check in `Cli.lean` (that is the existing DW-1 criterion,
`CORRESPONDENCE.md` §0). S: ~1 Lean file + 1 conformance test; but it only makes the driver stop answering, it fixes
nothing, and the corpus would have to drop the five TK132 fixtures from graph-state mode. Not recommended as THE fix;
compatible with A as a later step.

## 6. Doable this session?

**NO for fixing it, in a session that shares the tree with 7 other rows; YES-able later as its own session.**
Reasons: (1) Plan A is M but its cost is dominated by Lean rebuilds of the whole `CascadeStrata*` chain and by
`formal/verify.sh lean` plus `statement_pin`/`audited` regeneration, which this session's rules forbid running
(verify.sh is owned by one integration agent) and which collide with TK-103/TK-54, rows that edit the same Lean
file set and the same pin files in this very session. (2) Plan A's key claim, that no audited proof breaks beyond a
`simp`, is REASONED, not built; I did not start the edit because a half-landed edit to `CascadeStrataEnum.lean`
would turn the tree red under other agents. (3) The row is fail-closed, Python is correct, and it is SOMEDAY.
Recommended action: keep it SOMEDAY, `context-engine task comment TK-149` with this doc (root cause + Plan A
size M), and when scheduled run it after TK-103/TK-54 land, as the sole `formal/` agent.

## 7. Next action (single)

Start Plan A step 1 on a clean `formal/` tree: add `storedTtuCands` + `storedTtuCands_nil_of_computedOrDirect`,
`lake build ZanzibarProofs.GraphIndex.CascadeStrataEnum` and fix the first red proof site; the probes
`.scratch/2026-12-10a/tk149_probe.py` / `tk149_probe2.py` (copy into a tracked `tests/` fixture) are the acceptance.

## 8. Not verified

- The exact set of proof sites patched in Plan A (counts above are grep counts of the symbol, not of
  sites that must change); `Cli.lean`'s graph mode was not read line by line.
- Why the Direct control (probe 3) finds the subject: attributed to `storedDirectSubjects`/`freshDirectCands`
  from the `enumJob2D` definition (READ), not confirmed by a Lean `#eval`.
- Behaviour with star parents, derived ttu targets, multi-stratum ttu: not probed.

## 9. Decision, 2026-12-10 (actor: claude-code/claude-fable-5-2, executive call under CLAUDE.md § Who decides; PROVISIONAL)

**Decision: (b) not now. `TK-149` is not blocked by anything, but it is not a fix to land inside this
session. It is schedulable as its own session with `formal/` to itself, after a one-hour spike that
settles two design points §3 gets wrong or leaves open.** It does NOT need a Lean model of the SCC
fixpoint, so the owner's RISK-19 deferral (`tasks/TK-258-*.md`, owner words 2026-12-09) does not apply.

### 9.1 What I checked first-hand (READ, 2026-12-10, no build run)

- Root cause CONFIRMED. `ReconcileCorrect.lean::computedRefs` is `[]` on `.ttu`; `CascadeEnum.lean::hitsLeaf`
  and `CascadeStrataEnum.lean::enum2Base` (`leafConcretes ++ (computedRefs e).flatMap residueNamed`) read
  only `computedRefs e`; `enum2BaseD = enum2Base ++ storedDirectSubjects`; `ComputedOrDirect (.ttu _ _) = False`;
  `Spec/Semantics.lean::ttuLeaf` has the identity rule. `CascadeStrataAssemble.lean::enumJobs2At` runs
  `enumJob2D`. The probes were not re-run by me (UNVERIFIED here, the investigator's PROBE).
- **CORRECTION to §3 step 1** ("cands / negCands / uposCands all derive from that"): FALSE for `cands`.
  `enumJob2D.cands` is `((enum2Base ..).filter bare ++ freshDirectCands .. ++ edgeHolders ..).eraseDups`; it
  does not read `enum2BaseD`. Appending to `enum2BaseD` alone widens `negCands`/`uposCands` only, alice's edge
  would still be missed, and `mem_enumJob2D_cands` (every bare member of `enum2BaseD` is in `cands`) would
  become false. So the `enumJob2D` definition itself changes, and the three proofs that open with a literal
  `show ... (enum2Base.filter ++ freshDirectCands) ++ edgeHolders ...` break (`mem_enumJob2D_cands`,
  `w3dJobCoverage_enumJob2D` clause 1, and the `rcases (hcl | hcm) | hcr` splits in `w3cJobValid_enumJob2D`).
- **CORRECTION to §3 step 2** ("each already takes `hCO`/`hcd`"): FALSE for four sites.
  `CascadeStrataAssemble.lean::w3cJobValid_enumJob2D`, `::enum2BaseD_name_ne_star`,
  `CascadeStrataEnum.lean::mem_enumJob2D_cands` and `CascadeStrataInv.lean::enumJob2D_negCands_subset` carry NO
  `ComputedOrDirect` hypothesis, so `simp [storedTtuCands_nil_of_computedOrDirect hcd]` cannot patch them. They
  need real, unconditional lemmas about the new list (every member star-free, the reach part bare), exactly as
  `storedDirectSubjects_name_ne_star` is unconditional. Only `checkFnR_eq_star_of_not_baseD` and
  `w3dJobCoverage_enumJob2D` do carry `hcd`. Four of these names are in `formal/audited_closure.txt`
  (load-bearing for the headline theorems per `TK-103`): `mem_enumJob2D_cands`, `enumJob2D_negCands_subset`,
  `w3cJobValid_enumJob2D`, `w3dJobCoverage_enumJob2D`.
- **Open design point §3 does not see.** In Python the pure ttu arm is a CLOSURE LEAF (`access.0`), and
  `processor.py::DeltaProcessor._reconcile` finds alice through the leaf's concretes, not by reaching the
  parent's target node; (b) is `_from_chain_keys`, (c) is `_ttu_target_upos_nodes`, which reads only TAINTED
  targets. §3's (a) (reach to `objNode ⟨pt,pn⟩ tr`) is a different enumeration that happens to coincide on the
  probes (REASONED). The twin of the shipped code is "nodes that reach `objNode ⟨dt,on⟩ <leaf name>`" over the
  def's leaf names. The implementing agent picks the twin of the Python, not the shorter Lean.
- Tree state: `.gate-runs/ledger.tsv` shows the `lean` phase FAILED twice today (13:32 and 14:45, +0800) after
  its last PASS at 05:58; `formal/CORRESPONDENCE.md` and `formal/correspondence_anchor_pin.txt` are modified by
  another row right now. `TK-103`/`TK-54` are committed (`ff18f19`, `10136c7`), so that part of §6 is stale, but
  `TK-103` added a new pin (`formal/audited_closure.txt`, verify.sh step 4a2) that this change must regenerate.
  A cold `lean` phase took 1843 s today.

### 9.2 Reasoning

1. **The goal is not served by rushing it.** The goal is graph index = set engine, with the oracle as referee.
   Python is right here and matches the oracle; the defect is in the Lean operational driver, on a shape no
   theorem covers, and it errs towards deny. Fixing it buys agreement of an unproven model on five fixtures and
   no new theorem. That is worth having (a model that under-reports is a model of something other than the
   shipped code), but it is not worth a red `formal/` tree on the day seven other rows integrate.
2. **The change is to load-bearing definitions.** `enum2BaseD` and `enumJob2D` are pinned in
   `formal/headline_definitions.txt` and sit under four names in the audited closure. A wrong edit is loud
   (build red), but it is red for everyone, and the lean gate is already red on this tree for another reason;
   two causes of red in one phase cannot be told apart cheaply.
3. **The sizing came in low, again.** Two of §3's three "only a simp" claims fail on a first-hand read (9.1).
   M is still my estimate, but M with real proof work at 4-6 sites and three Lean-mutation sabotages, each a
   rebuild: a session, not "a few hours beside other work".
4. Plan B stays rejected (XL, moves the three headline statements). Plan C stays rejected as the fix (it
   stops the driver answering and fixes nothing).

### 9.3 What it takes (the row's next action)

Run as the ONLY `formal/` writer, on a tree whose `lean` phase is green before the first edit.

1. Spike, 1 hour, no proof edits: write the new candidate list as a standalone `def` in a probe file under
   `formal/probes/`, `#eval` it on the five TK132 fixtures plus the attribution control (§1 probe 2), a
   multi-parent case, a star parent, a tainted ttu target and a two-stratum case, and compare to Python's
   `_reconcile` candidates. This settles leaf-name reach versus target reach, and says which unprobed shapes
   still diverge. Land the table in this doc.
2. Choose between Plan A (edit `enumJob2D` in place, 9.1 corrections applied) and Plan A' (below) on the
   spike's evidence.
3. Lean: the new list with an unconditional star-free lemma and a bare-part lemma, the nil lemma under
   `ComputedOrDirect`, `enumJob2D` (all three fields), then the sites in 9.1. Rebuild
   `CascadeStrataEnum`, `CascadeStrataAssemble`, `CascadeStrataInv`, `CascadeStrataEdge`, `ShadowBattery`,
   `FullScope`, `Audit`.
4. Pins: `headline_definitions.txt` (2 rows move, new rows), `audited_theorems.txt` and `Audit.lean` (additions),
   `audited_closure.txt` through the `TK-103` probe, the generated counts block, `CORRESPONDENCE.md` §0/§7.
   `headline_statements.txt` must NOT move; if it does, stop, that is Plan B by accident.
5. Conformance: flip `test_residual_public_diff_is_exactly_the_c4_rows` to equality, add the spike's fixtures
   outside `GRAPH_FRAGMENT`, pin every shape that still diverges positively. Sabotages S1-S4 of §3, literal red
   output in the docstrings.
6. `bash formal/verify.sh lean`, then the conformance tiles, one phase per command.

Stop rule: if step 3 needs a new hypothesis on any name in `audited_closure.txt`, or step 4 moves a statement
pin, stop and write it up; do not widen the fragment to make it build.

### 9.4 Open calls (for the lead)

- **Plan A versus Plan A' (UNVERIFIED, not sized).** A' leaves `enumJob2D` and every audited proof untouched:
  a new `enumJob2DT` (with the ttu candidates) used by the `zcli` graph driver, plus one theorem
  `enumJob2DT = enumJob2D` under `ComputedOrDirect`, the same move as `enumJob2D_eq_enumJob2`. It costs zero
  proof patches if the driver's cascade takes its job enumerator as a parameter, and a parallel driver chain if
  `enumJobs2At` is hard-wired (I did not read `Cli.lean` or the cascade driver). It is the more legible form:
  the proved definitions stay byte-identical and the theorem says where the two coincide. A costs the 9.1
  sites but keeps one enumerator. The spike agent reads the driver and decides.
- **Priority.** I leave the row SOMEDAY (owner-accepted rerank, ASK-13, DEC-22). The owner asked for it to be
  done if doable; it is doable in a dedicated session, so promoting it is the owner's call, not mine.
