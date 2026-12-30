# CORRESPONDENCE.md — the Lean-model ↔ Python-implementation map

Phase 6 item 2 (plan C2/C3; `HANDOFF.md`'s dated resume blocks — the section
once called "The next task" no longer exists). This is the auditable
backbone of the claim "the Python implementations are pinned to the Lean models
by the conformance harness": every load-bearing Lean definition, the Python
mechanism it models, and the harness gate that observes the two agreeing.

**What this table is NOT** (plan §7 honesty): a proof about the Python code.
The theorems are about the Lean models; the pin to Python is *empirical*
(`verify.sh` step 5). **Nothing here says, or may be read as saying, that the
Python is verified.** Where a spec and the code disagree on a name, the code wins.

---

## 0. How to read a row (anchor convention — rebuilt 2026-07-26, ZT-P4-1)

**Rows are keyed on SYMBOLS, not line numbers.** The previous revision of this
file stamped its Python citations "as of 2026-07-12" as `file.py:319-342`. By
2026-07-26 the zero-trust review measured **4 of ~45 Python citations accurate and
~35 pointing at unrelated code**, with §5 (the cascade) 100% wrong — an auditor
following it landed in `_write_derived`, `_gc_subject_node` and
`_keys_referencing`. The drift rate is ~3,000 lines per two weeks; during the
few hours of *this rebuild alone* `src/zanzibar/graphindex/invariants.py` went from 414 to 652
lines under a concurrently-running fix. **No manually-maintained line number
survives that.** So:

* A Python anchor is <code>path/file.py&#58;&#58;Qualified.Symbol</code>, using Python's
  `__qualname__` nesting (`Oracle.check.direct_leaf` is the closure `direct_leaf`
  defined inside the method `Oracle.check`). This resolves by `ast` parse, is
  stable under insertion/deletion anywhere else in the file, and *fails loudly*
  when the symbol is renamed — which is the fact an auditor actually needs.
* A Lean anchor is <code>Path/File.lean&#58;&#58;Decl</code> with the declaration's full name
  (`GraphIndex/ReconcileStars.lean::GraphState.reconcileResidueKey`).
* **No line numbers appear in the tables.** Where a row needs positional detail
  it names an inner step by its in-code comment marker (e.g. `_reconcile` step
  (2c)), which travels with the code.
* Renames are recorded explicitly rather than silently repaired — a rename tells
  an auditor more than a corrected offset. See the rename ledger at the end of §5.
* §9's mechanical anchor check **LANDED 2026-07-27** as
  `formal/conformance/anchor_check.py`, run by `formal/verify.sh` in the `lean`
  phase (step 4c). Every `file::symbol` anchor below is asserted to resolve on
  every gate run, and the anchor COUNT is floored so deleting rows fails too. It
  keeps this file *navigable*, not *true* — a resolvable anchor can still head a
  wrong claim (see §2's `check` row), so the freshness date still governs the
  CLAIMS; it no longer governs the pointers.

**Anchors below were re-derived against the working tree on 2026-07-26** — after
the same day's `ZT-P0-1` (N3-elision withdrawal), `ZT-P1-1`/`ZT-P1-2`/`ZT-P1-7`
guard hardening, and `verify.sh` gate-floor changes — and are now **verified
mechanically on every gate run** by the §9 checker (`anchor_check.py`, landed
2026-07-27): every anchor parsed and resolved, with floored counts — the live tally
is printed by each `lean`-phase gate run and echoed in `FINAL_REVIEW.md`'s generated
counts block (when measured 2026-07-29: 397 anchors, 0 unresolved). That is a claim about
*navigability only* (every named symbol exists, in the named file); it says
nothing about whether a row's correspondence claim is true. §2's `check` row is
the standing proof that a resolvable anchor can still head a wrong claim.

### Conformance gates (`formal/verify.sh` step 5, `formal/conformance/`)

**The inventory counts are GENERATED, not restated here** — `corpus.SCHEMAS`,
`corpus.GRAPH_FRAGMENT` (`object_wildcard` is still the one excluded), the
spec-scope total across the FOUR dicts (`SCHEMAS` + `TTU_USERSET_SCHEMAS` +
`SELF_REFERENTIAL_SCHEMAS` + `MULTI_STRATUM_SCHEMAS`, the last being
`three_strata_chain`, spec-side ONLY — the Lean operational model's cascade is a fixed
two rounds, so a 3-stratum corpus can never enter `GRAPH_FRAGMENT`), and the
per-file test counts all live in `FINAL_REVIEW.md`'s generated counts block,
re-checked by `verify.sh` step 4e. This paragraph kept its own copies, and by
2026-08-09 they had gone stale three times (a "6 files / 17 corpora / 15
in-fragment / 330 tests" set, then "2026-07-26: 20 / 19 / 13 files / 356 tests",
then the 2026-07-29 re-measurement — 24 / 23 / 33 / 15 files / 465 tests — which
later corpus additions falsified as well). The three
files marked ✚ below were entirely undeclared here before 2026-07-29, and one of them
(`test_conformance_remove.py`) *is* the whole legacy `conf-heavy` phase.

| gate | compares | corpora |
|---|---|---|
| `test_conformance_spec.py` | Lean `sem` (zcli) vs `tests/oracle.py` vs real `SetEngine` | all spec-scope (four dicts) |
| `test_conformance_random.py` | same, randomized stores | random |
| ✚ `test_conformance_generated.py` | same, over GENERATED schema shapes outside the curated corpora (seeded re-implementation of the hypothesis generator) | generated |
| `test_conformance_graph.py` | Lean **operational graph model** (zcli mode `"graph"`) vs real `WildcardIndex`+`DeltaProcessor`, and vs `sem` | every `GRAPH_FRAGMENT` corpus |
| `test_conformance_state.py` | Lean graph model **FINAL STATE** (zcli mode `"graph-state"`) vs the Python index's final SQL rows (the pair sets and `Residue`, via `Node`), projections per `extractor.py` | every `GRAPH_FRAGMENT` corpus |
| ✚ `test_conformance_remove.py` | **the entire legacy `conf-heavy` phase.** Interleaved add/remove streams DRIVEN through the real `SetEngine` (not a rebuild) vs `sem` on the final store vs oracle | remove streams |
| `test_conformance_remove_graph.py` | zcli `"ops"` streams (`graphRunOps`) vs the real graph index vs oracle, ANSWER level | `GRAPH_FRAGMENT` minus `direct_arm_exclusion` |
| ✚ `test_conformance_direct_arm.py` | Python-only (no zcli) both-`SetOps` 3-backend differential + exhaustive small-store attack on the Direct-arm-under-exclusion corpus | `direct_arm_exclusion` |
| `test_conformance_nary_strata.py` | Python-only (no zcli) `>= 3`-stratum graph differential + the `wildcard_userset` bridge pins — the shapes the Lean operational model cannot reach | `MULTI_STRATUM_SCHEMAS` / `TTU_USERSET_SCHEMAS` |
| `test_grid_independence.py` | the shared grid is read off the PRODUCTION parser, not the encoder's oracle parse (incl. a sabotage test) | every curated corpus + every generated schema |
| `test_conformance_enum.py` | **exhaustive small-scope enumeration**: spec vs oracle vs set engine vs real graph index on ALL stores ≤ K tuples | **6** fragment shapes, **1021** stores, per-shape **K = 3 or 4** (counts + tuple-space sizes asserted); since `TK102` (2026-10-12c) also **1** out-of-fragment shape, `derived_userset_subject` (K=3, 697 stores; spec + graph on 119 renaming-orbit representatives, which leaves 116 stores' own write orders (44 write-sequence classes, measured 2026-10-12c) undriven through the graph, pinned by `formal/conformance/test_conformance_enum.py::_ORBIT_ORDER_UNDRIVEN`; graph leg a declared Python-only differential, no Lean claim) |
| ✚ `test_conformance_enum_state.py` | STATE-level analog of the enumeration, on a deterministic sample, same P1–P7 projections | same 6 shapes |
| `test_conformance_enum_objstar.py` | **exhaustive** enumeration of the stores the enum module cannot emit: every store up to K holding a `T:*` OBJECT write (`TK101`, 2026-10-04). spec vs oracle vs set engine, plus the real graph index where it admits the schema (Python-vs-agreed, NOT theorem-backed: object-star stores are outside `GRAPH_FRAGMENT`) | four object-wildcard shapes; `boolean_exclusion` is refused by every backend since TK-320 (pins the shared refusal, enumerates nothing, its sizes are no longer asserted); for the other three, spaces, K, store counts, graph admission and `*`-moved answer counts pinned in `_SHAPES` |
| `test_cli_mode.py` | zcli mode dispatch fails closed | minimal |
| `test_runner_retry.py` (gate tooling) | `runner.invoke_zcli`'s pre-`main` retry never masks a real fault | — |
| `test_sorry_scan.py` (gate tooling) | `sorry_scan.py` catches `sorry`/`admit`/`sorryAx`/`native_decide`/`axiom` (post-`ZT-P2-3`) | — |

**zcli exit codes (measured from `Cli.lean`'s header + dispatch):** `0` answers or
state printed · `1` usage / JSON parse / decode error · `2` a graph op failed its
gate (write admission or remove guard) · `3` graph state not drained · `4`
unrecognized mode · **`5` an `"ops"` stream passed in spec, fragment or leaf-rules
mode** (`Cli.lean`'s header and its three `pure 5` dispatch arms; re-read 2026-10-23,
`TK152` item 3). The previous
revision listed only 0–4 in this section while §6 described rc 5 — the file
contradicted itself; both places now say 0–5.

> ⚠ **There is no rc for "out of the proved fragment", and mode=graph answers anyway
> (adjudicated 2026-08-14).** `Cli.lean`'s mode=graph refuses only on rc 2 (an op
> failed admission or its remove gate) and rc 3 (not drained). It does **not** gate on
> `GraphAdmission` / `W4Fragment`, so an out-of-fragment schema gets a confident answer
> with **rc 0**. The property was already recorded at `formal/conformance/corpus.py`
> (the `GRAPH_FRAGMENT` header) as "silently compares two models that no theorem
> relates"; what was added on 2026-08-14 is a **measured wrong answer** rather than a
> warning about unrelatedness. On `access: viewer from parent but not banned`
> (a `.ttu` leaf inside a derived def, which
> `GraphIndex/ReconcileCorrect.lean::ComputedOrDirect` maps to `False`), with
> `viewer(alice, folder:f1)` and `parent(f1, doc:d1)`:
>
> ```
> zcli mode=spec   -> [true]   rc=0
> zcli mode=graph  -> [false]  rc=0     <- the Lean operational model under-reports
> oracle / both SetOps / real WildcardIndex+DeltaProcessor -> true
> ```
>
> Attribution controls: hoisting the TTU out of the derived def, and dropping the
> exclusion, both restore agreement — so it is the `.ttu`-inside-a-derived-def clause
> and not the TTU or the exclusion alone. **Direction:** the model *under*-reports, so
> for authorization this is fail-CLOSED; the "open" is only that the driver emits an
> answer instead of refusing. **Blast radius today: none** — a controls-validated scan
> of all 25 `GRAPH_FRAGMENT` corpora finds zero with a TTU inside a derived def, and
> mode=graph is driven only from that set, so no green test is silently comparing this
> shape. Closing it properly needs a decidable fragment pre-check, which does not
> exist: `W4Fragment` has no `admissionB`-style boolean form. Real work, not a flag.
>
> **2026-12-11 (`TK-149`): the measured wrong answer above is FIXED; the "no rc for out of
> the fragment" half STAYS TRUE.** `Cli.lean`'s graph modes now run the TTU-widened driver
> `GraphIndex/TtuDriver.lean::graphRunT` / `GraphIndex/TtuDriver.lean::graphRunOpsT` / `GraphIndex/TtuDriver.lean::drainedBT`, which adds the
> candidate and scheduling sources a `.ttu` arm inside a derived def needs, so the example
> above now answers `[true]` in mode=graph (and its state equals Python's,
> `formal/conformance/test_conformance_tk149_ttu_derived.py`). On `ComputedOrDirect` schemas
> the T-driver is PROVED equal to the old one (`GraphIndex/TtuDriver.lean::graphRunAuxT_eq`,
> `GraphIndex/TtuDriver.lean::drainedBT_eq`); off them it is conformance-tested, not proved. §7.7 has the entry.

**Tracked as board row `DW-1` (SOMEDAY, its own leg; nothing is blocked meanwhile).**
Worth actually attempting rather than assuming: the analogous decidability question for
`ttuStarFree` part (iv) was assumed to be a possible hard blocker for two days and turned
out to be **NO-BLOCK, machine-checked** (2026-08-16) — a bounded quantification over finite
lists with an already-`Bool`-valued conjunct. Try that same shape here before concluding
`W4Fragment` is undecidable. ⚠ The direction here is fail-CLOSED (the model under-reports),
so this is a driver-honesty item, **not** a live authorization risk. **Completion
criterion:** an `admissionB`-style boolean form for `W4Fragment` plus its soundness
equivalence lemma, wired as a zcli `mode=graph` pre-check that REFUSES an out-of-fragment
schema instead of answering.

**2026-09-23d — the decider EXISTS, and the completion criterion above is revised in one
place.** `GraphIndex/FragmentDecide.lean::w4FragmentB` decides `W4Fragment` EXACTLY
(`w4FragmentB_iff`, both directions), and the `Decidable` instance follows from it. Its
evidence is two positives, ten per-field controls, and a 14-mutation sweep recorded in the
module. `zcli mode="fragment"` (`Cli.lean::fragmentJson`) reports the verdict per field,
together with Lean's `taintedKeys`. `formal/conformance/test_conformance_fragment.py` holds
every `_THEOREM_BACKED` corpus inside the fragment, pins the verdict on all curated corpora
against an independent Python derivation, and pins `isDerived ≡ compute_taint`.

(i) There was never an `admissionB`. `GraphAdmission` has no decider, and `W4Fragment`'s
completeness did not need one.

(ii) **`mode="graph"` does NOT refuse an out-of-fragment input — decision, not omission.**
`formal/conformance/test_conformance_graph.py::_DIFFERENTIAL_ONLY` exists to run exactly such corpora as an
implementation differential, and a refusal would abolish the category. The driver-honesty
goal is met by REPORTING scope next to answering. Owner of the rest of the row: `DW-1`,
map `docs/dw1-decidable-w4fragment-2026-09-23.md`.

**2026-09-23e — the report reaches the PYTHON side, and `DW-1` is closed.**
`src/zanzibar/schema/reports.py::w4_fragment_report` is the production twin of `w4FragmentB`. It is a
pure per-field report over the raw `SchemaAST` and a store, and it changes no behaviour.
Being a hand-written mirror, it is held to the decider field for field by
`formal/conformance/test_conformance_fragment.py::test_production_report_equals_lean`, over
every curated corpus plus the re-created scope-pin probes
(`formal/conformance/w4_scope_probes.py::SCOPE_PROBES`). On a red, the PYTHON is what gets
fixed. The two sides read different parsers (`encode.py` goes through the oracle's), so
attribute a red to parser vs mirror first. `W4FRAGMENT_SCOPE` rows now name it in a
`reported_by` column. Still unreported: the `GraphAdmission` half (`TK104`).

**2026-09-25 — `GraphAdmission` is decided too (`TK104`), so (i) above is superseded.**
`GraphIndex/AdmissionDecide.lean::graphAdmissionB` decides `GraphAdmission` EXACTLY
(`graphAdmissionB_iff`), and `headlinePremiseB_iff` decides the whole headline premise
`GraphAdmission S T ∧ W4Fragment S T`. The one non-bounded field, `RewriteRanked` (an
existential over rank functions), is decided by a canonical longest-walk candidate
(`rkF`, tabulated as `rkL`) and `rankCheck_rkF_iff`. `zcli mode="fragment"` now also emits
`"admission"` (per field) and `"inPremise"`. The Python twin is
`src/zanzibar/schema/reports.py::graph_admission_report`, and it covers only the two fields the
sizing found SILENT (`matchDecl`, `ranked`). Since `ASK-1` (2026-09-26) both parsers
REFUSE every violation of those two (`src/zanzibar/schema/parser.py::_validate_ast_consistency`), and
`formal/conformance/test_conformance_fragment.py::test_reported_failures_are_refused_by_both_parsers`
ties the refusal to the decider; the report reads the unchecked parse. The other twelve are refused by Python or
shadowed by a `W4Fragment` field (`formal/conformance/test_graphadmission_scope_pin.py::GRAPHADMISSION_SCOPE`;
since `TK-312` (2026-12-08) `strat` is MIXED: a cycle through `but not` is refused, a positive derived cycle is admitted
and shadowed by `computedOrDirect` (TTU loop) or `directArmsBare` (userset loop), so LOUD 12, MIXED 2).
It is held to the decider by
`formal/conformance/test_conformance_fragment.py::test_silent_field_mirror_equals_lean`.
Map: `docs/tk104-graphadmission-scope-2026-09-24.md`.


All answer-comparing suites share ONE query grid
(`formal/conformance/grid.py::grid`): targets are the stored-tuple cross product
PLUS every schema-DECLARED `(type, relation)` paired type-aware with that type's
stored objects (so derived/boolean roots are queried on every corpus), and
subjects include userset-shaped `(relation, type, name)` over a bounded pool
(first 2 concrete names + a ghost per type). Star subjects stay bare-predicate;
the concrete-named userset queries sit inside the proved graph query scope
(`hqs` constrains only star-NAMED subjects).

---

## 1. The specification `sem` (Phase 0/2 — `Spec/`, `Core/`)

The spec is transcribed from the repository's INDEPENDENT oracle (which shares
no code with either backend).

**Independence — exactly what is and is not independent (ZT-P4-6; the grid half
FIXED 2026-07-27).** The blanket "three genuinely independent corners" phrasing
this section used to carry was **false at the schema-READING layer**. State it
per layer instead:

| layer | independent? | why |
|---|---|---|
| **evaluation** — Lean `sem` / `tests/oracle.py` / `SetEngine` / `WildcardIndex` | **YES** | four separately written evaluators sharing no code; this is the property the differentials actually rest on |
| **query grid** — which queries get asked | **YES, since 2026-07-27** | `formal/conformance/grid.py` now derives declared targets from `src/zanzibar/schema/parser.py::parse_schema_ast` (the PRODUCTION parser), not the oracle's. Pinned by `formal/conformance/test_grid_independence.py` (incl. a sabotage test: patching the oracle's parser must not move a grid) |
| **schema reading into Lean** — `formal/conformance/encode.py` | **NO** | `formal/conformance/encode.py::schema_to_json` still parses via `tests/oracle.py::parse_schema_ast`, so the Lean corner is fed by the ORACLE's parse. `encode.py`'s own docstring is honest about it; this is the residual. ⚠ Corrected 2026-10-04 (`TK114`): the call is `tests/oracle.py::parse_schema_ast_unchecked`, NOT the checked parse, so the encoder deliberately bypasses every checked-parse refusal (ASK-1, `TK106`, `TK108`, and `TK114`'s recursion through `but not`); Lean decides admission for itself. The unchecked parse still keeps the parse-level refusals, and since 2026-10-08 (`TK124`) that includes a schema declaring no `type`, or (the `TK127` follow-up, same day) types but no relation (`tests/oracle.py::_validate_declares_a_type`), so the encoder can no longer send Lean an empty schema. ⚠ 2026-10-14 (`TK137`): `TK137`'s undeclared-restriction-type refusal is a CHECKED-parse refusal (`tests/oracle.py::_validate_restriction_types_declared`), so the encoder bypasses it too; its header (`schema 1.1`, header lines standing alone) and `but not`-operand refusals are parse-level, so the unchecked parse keeps them. The parse body moved into the oracle's `_parse_schema_ast_declared` (which also returns the declared types); `tests/oracle.py::parse_schema_ast_unchecked` returns its AST |

Why the grid half mattered more than it looks: with a shared parse, a misparse
propagated into the Lean corner **and simultaneously deleted the query that
would expose it** (a relation the oracle fails to see is a relation nobody
queries). With the grid on the production parser, an oracle misparse now yields
a query that *can* expose it. The two parsers really are different code
(`formal/conformance/test_grid_independence.py::test_the_two_parsers_are_really_different_code`).
★ **CORRECTED 2026-10-03e (`P23`/`TK105`):** this used to say that on a duplicate `define`,
`tests/oracle.py` silently keeps the last while `src/zanzibar/schema/` raises. The oracle now
raises too, because the two checked parsers must accept the same schemas
(`tests/test_p23_parser_refusal_parity.py`). The test now shows the two are separate code by
its AST classes coming from different modules and by different refusal messages for the same
input (same test, `formal/conformance/test_grid_independence.py::test_the_two_parsers_are_really_different_code`). Re-measured 2026-07-29 over the **33** curated corpora
then present + 40 generated schemas: the two parsers' declared-key sets were identical, so the
swap changed **zero** grids (byte-identical `(subjects, targets)` on all **73**
cases) — that agreement is itself now gated
(`::test_declared_keys_agree_on_every_corpus` /
`::test_declared_keys_agree_on_every_generated_schema`), so a future divergence
surfaces as a named finding instead of a silently shrunken grid.
**Residual, unclosed:** `encode.py`. Closing it means re-encoding from the
production AST (a different `Expr` type: `src/zanzibar/schema/syntax.py::Direct` /
`::Computed` / `::TTU` / `::Union` / `::Intersection` / `::Exclusion`), which is
a real port, not a swap — the Lean corner would then be fed by the production
parser and the ORACLE would become the only reader of its own parse.

| Lean (`lean/ZanzibarProofs/`) | models | Python |
|---|---|---|
| `Core/Refs.lean::SubjectRef`/`::ObjectRef`/`::Tuple` | tuple/query layout | `tests/oracle.py::OracleTuple`; `src/zanzibar/schema/rules.py::RelationalTriple` |
| `Core/Schema.lean::Expr`/`::Schema` (binary `union`/`inter`) | the parsed DSL AST (n-ary ops left-folded) | `tests/oracle.py::ODirect`/`::OComputed`/`::OTTU`/`::OUnion`/`::OIntersection`/`::OExclusion`; the fold is `formal/conformance/encode.py::_fold_binary` |
| `Core/Store.lean::universeNames` | the query universe | `tests/oracle.py::Oracle._universe`, plus the per-query closures `::Oracle.check.universe` and `::Oracle.check.instances` |
| `Spec/Semantics.lean::restrictionMatches`/`::grantsOf` | direct-grant matching | `tests/oracle.py::Oracle.check._matching_objects` and `::Oracle.check.direct_leaf.restriction_matches` |
| `Spec/Semantics.lean::memberOfGranted` | transitive userset membership (∀⇒∃) | `tests/oracle.py::Oracle.check._member_of_granted` |
| `Spec/Semantics.lean::directLeaf` | `Direct` leaf evaluation (star + userset branches) | `tests/oracle.py::Oracle.check.direct_leaf` |
| `Spec/Semantics.lean::ttuLeaf` | stored-parent TTU rule | `tests/oracle.py::Oracle.check.ttu_leaf` |
| `Spec/Semantics.lean::evalE`/`::sem` (fuel `fuelBound`, multiplicative) | the oracle's recursive evaluation | `tests/oracle.py::Oracle.check.sat` / `::Oracle.check.sat_expr`. ⚠ **TK144 (2026-10-17):** `sat` now ORs OpenFGA's self disjunct ahead of `sat_expr`, so the oracle realises `semR` (the `Spec/SelfRelation.lean` row below), not `sem`. `sat_expr` is still `evalE`, and on a bare or star subject the oracle still answers `sem` (`Spec/SelfRelation.lean::semR_eq_sem_of_not_userset`) |
| `Spec/WellDef.lean::sem_fuel_stable` (T0a), `Spec/Stratify.lean::stratify_*` (T0b) | fuel-independence; stratification = no derived cycle | `src/zanzibar/schema/boolean.py::compile_boolean_schema` → `::_stratify`, raising `src/zanzibar/schema/errors.py::CyclicDerivedDependency` (a `ValueError` subclass). **Since `TK-312` (2026-12-08) the shipped `_stratify` accepts a positive recursive SCC and refuses only recursion through `but not`, so `stratify_*` describes a stricter compiler than the code on recursive schemas; the shape is outside `W4Fragment` and the gap is declared in §7.1 (the 2026-12-08 entry)** |
| `Spec/Confine.lean::StoreDeclared` | the **type-restriction clause** of write admission, carried as a PREMISE (not an algorithm twin) | `src/zanzibar/setengine/engine.py::SetEngine._validate` step (2) |
| **`Spec/SelfRelation.lean::semR`** / `::stepR` / `::semAuxR` / `::selfHit` (TK144, 2026-10-17) | **THE SPEC since TK144**: `step` plus OpenFGA's implicit userset self-relation, the disjunct OUTSIDE the rewrite (D2: the disjunct form) | `tests/oracle.py::Oracle.check.sat` (the disjunct `subject[2] != '...' and subject[1] != '*' and subject == key`); its set-engine twin `src/zanzibar/setengine/engine.py::SetEngine._check_eval.sat` |
| `Spec/SelfRelation.lean::semR_fuel_stable` (T0a for `semR`), `::semR_eq_sem_of_not_userset` (B1) | fuel-independence of the spec (C7 settled: the same `fuelBound`); on a bare or star subject `semR = sem` | the stratification refusal of the `sem_fuel_stable` row; B1 is the guard `subject[2] != '...' and subject[1] != '*'` |

**Since TK144 (2026-10-17) `sem` is the NON-reflexive base, not the spec.** No Python
evaluator answers it for a userset subject any more; it is what the derived residue
realises, because the delta processor's reconcile evaluates non-reflexively
(`src/zanzibar/graphindex/processor.py::_EvalContext`, `reflexive=False`), and every
pre-TK144 theorem about it stands. The headline claims are restated over `semR`
(`GraphIndex/SelfRead.lean`); the bridge between the two on an untainted query is
`GraphIndex/SelfBridge.lean::semR_untainted_userset`.

*Note:* every `oracle.py` citation in the previous revision was uniformly ~7
lines low (the file gained a header block); all seven are re-anchored above by
symbol, and `matching_objects` is really the nested `_matching_objects`.

## 2. The set-engine model (Phase 3, T1 — `SetEngine/`)

| Lean | models | Python |
|---|---|---|
| `SetEngine/MemberSet.lean::MemberSet` (`pos`/`stars`/`neg`) | the star-closed member-set algebra | `src/zanzibar/setengine/memberset.py::MemberSet`, with `::union` / `::intersect` / `::subtract` (and `::_normalize`, `::_starpop`, `::_ext`). **TK144 (2026-10-17):** the Python class also carries `ipos` / `ineg`, key-level sets for implicit self-relation usersets that have no interned id (read by `::MemberSet.contains_key`). The model has no such field. Only the top-level correction `src/zanzibar/setengine/engine.py::SetEngine._self_relation_corrected` sets them, so the algebra never sees a non-empty one |
| `SetEngine/Eval.lean::SetEngineModel.expandDirect` | direct expansion | `src/zanzibar/setengine/engine.py::SetEngine.expand.direct_expand` — a closure **nested inside `expand`** |
| `SetEngine/Eval.lean::SetEngineModel.expandTtu` | tupleset walk | `src/zanzibar/setengine/engine.py::SetEngine.expand.ttu_expand` — likewise nested inside `expand` |
| `SetEngine/Eval.lean::SetEngineModel.expandStep`/`::expandAux` | the fuel-bounded expander | `src/zanzibar/setengine/engine.py::SetEngine.expand.do` / `::SetEngine.expand.do_expr`. **TK144 (2026-10-17):** `do` changed only to record the keys it visits. It still expands NON-reflexively, which is what this row models; the self-relation is applied afterwards, at the top level, by `::SetEngine._self_relation_corrected` (the `SetEngine/SelfRelation.lean` rows below) |
| **`SetEngine/Eval.lean::SetEngineModel.check`** | **NOT an algorithm twin — see the row note below** | answer-for-answer against `src/zanzibar/setengine/engine.py::SetEngine.check`; the shape-level twin is `::SetEngine.expand`. ⚠ **TK144 (2026-10-17):** `SetEngine.check` now answers `semR`, so on a concrete userset subject its answer-for-answer partner is `SetEngine/SelfRelation.lean::SetEngineModel.checkR` (row below). On a bare or star subject the two models agree (`setEngine_correct`, `setEngine_correctR` and `semR_eq_sem_of_not_userset` together). `expand` is the shape twin of `expandAux` up to its final self-relation correction (the row above) and, since TK-304 (2026-11-23), a last top-level listing prune, `src/zanzibar/setengine/engine.py::SetEngine._declared_members`: a member, star or exclusion whose `(type, predicate)` `check` refuses as a subject (`src/zanzibar/schema/readcheck.py::lists_subject_shape`) is dropped. Only a userset a TTU reached on a type that does not declare the target is such a member; it has no members of its own, and `expandAux` keeps it |
| `SetEngine/Correct.lean::setEngine_correct` (T1) | — the theorem: model `check` = `sem` | pinned empirically by `test_conformance_spec.py` (`sem` vs real `SetEngine`), `test_conformance_random.py`, `test_conformance_generated.py`, `test_conformance_enum.py`, `test_conformance_remove.py` |
| `SetEngine/SelfRelation.lean::SetEngineModel.expandStepR` / `::SetEngineModel.checkR` (TK144) | the set engine with the self-relation: the node's own token joins its expansion OUTSIDE the rewrite | answer-for-answer against `src/zanzibar/setengine/engine.py::SetEngine.check` (its `sat` disjunct). The Python `expand` is NOT this shape: it expands non-reflexively and then corrects at the top level, each candidate decided by `check` (`::SetEngine._self_relation_corrected`), because its ids are interned handles and a self token may have none -- those go to the key channel `src/zanzibar/setengine/memberset.py::MemberSet` `ipos` / `ineg` |
| `SetEngine/SelfRelation.lean::setEngine_correctR` (T1 for the spec) | model `checkR` = `semR`, unconditionally | the spec-mode conformance suites, which since TK144 compare the oracle with `semR` |

**The `check` row, stated honestly (rewritten 2026-07-26, ZT-P4-2a).** The
previous revision's row read "`SetEngineModel.check` | `SetEngine.check`", which
asserted an algorithm-twin relationship that **does not hold**:

* Lean's `SetEngineModel.check` builds the query node's **entire `MemberSet` by
  pure fuel recursion** (`expandAux` to `fuelBound S T`) and then probes it once
  with `containsShape`. `Eval.lean`'s own header says so — *"Like `sem` (and
  unlike the real engine's Tarjan-lowlink memo), the model is **pure fuel
  recursion** — agreement with the memoized engine is asserted by conformance,
  not by matching control flow"*. **The Lean file declared this; this table did
  not.**
* Python's `SetEngine.check` (its evaluator, since TK-228, is `src/zanzibar/setengine/engine.py::SetEngine._check_eval`, which `check` calls with no shared memo) is a **short-circuiting boolean DFS** with a
  Tarjan-lowlink memo (`src/zanzibar/setengine/engine.py::SetEngine._check_eval.sat`,
  `::SetEngine._check_eval.sat_expr`, `::SetEngine._check_eval.direct_leaf`,
  `::SetEngine._check_eval.member_via_usersets`, `::SetEngine._check_eval.ttu_leaf`). It
  never materializes a `MemberSet` at all.
* The Python function that *is* the shape twin of the Lean definition is
  **`SetEngine.expand`** — same set-at-a-time algebra, same `union`/`intersect`/
  `subtract` folds, same direct/TTU leaves. **No conformance gate drives
  `expand`.** (`SetEngine.lookup_reverse` renders `expand`, and
  `tests/test_lookup_oracle.py` pins it against the brute-force oracle — but that
  is a Python↔Python differential inside `tests/`, not part of `verify.sh`'s
  Lean-facing conformance.) **TK144 (2026-10-17, re-read):** both statements still hold.
  `check` is still the DFS, with one more disjunct in `sat` (the self hit). `expand` is
  still the shape twin up to its final top-level self-relation correction (the `expand.do`
  row above), and `lookup_reverse` renders the corrected `expand`.
  **TK185 (2026-11-20, re-read; decision DEC-16 §6).** `SetEngine.check`, `expand` (its
  top-level call only) and `lookup_reverse` gained two BOUNDARY preconditions, both outside
  the modelled algorithm and both raised before any evaluation: an arity check (the
  `src/zanzibar/setengine/engine.py::_long_form_only` decorator: a wrong argument count is a
  `TypeError`) and the read refusal (`src/zanzibar/schema/readcheck.py::refuse_undeclared_subject`
  and `::refuse_undeclared_object`: a read naming an undeclared type, relation or subject
  relation raises `UndeclaredTypeOrRelation`). The modelled body after them is unchanged,
  so every statement in this section still holds for every query the methods answer. The
  models are answer-level over declared queries; the set engine now answers no undeclared
  query at all, and the conformance harness records each such refusal, pinned, in
  `formal/conformance/backends.py::checked_set_answers`. No Lean change. The three anchors'
  content pins moved with these lines and were regenerated after this reading.
  **TK-304 (2026-11-23, re-read; docs/tk304-prune-undeclared-usersets-2026-11-23.md D1).**
  `SetEngine.expand`'s top-level call (the same boundary as the preconditions above) now ends
  with a listing prune, `src/zanzibar/setengine/engine.py::SetEngine._declared_members`, after
  the self-relation correction: a member whose `(type, predicate)` the read refusal rejects is
  dropped, so `lookup_reverse` and `Store.expand` never list a key `check` refuses. The
  recursion (`expand.do` / `do_expr`, the `expandAux` twin) is unchanged and unpruned. Such a
  member is a userset `T:n#p` reached by a TTU on a tupleset type `T` that declares no `p`;
  the model keeps it, so the model's `expand` is the Python's plus those usersets, which have
  no members (no write can name them). Every `check` statement is untouched. No Lean change;
  the `::SetEngine.expand` content pin was regenerated after this reading.

So what T1 + the gates actually earn is: **answer-for-answer equality across an
algorithm boundary, netted empirically.** The theorem says the *model's* answers
equal `sem`; the harness observes that the *shipped, differently-structured*
evaluator returns the same booleans on the corpora. That is a real and useful
pin — it is what would catch a memoization bug — but it is not "the Lean
definition describes the code that runs", and it is weaker than the
correspondence the graph side has for `reconcile`/`cascade`. Two consequences
worth an auditor's attention: (a) a bug reachable only through the *expansion*
path and invisible at `check` answers is out of the net; (b) the fuel bound is
modeled, the memo is not, so a memo-induced early exit is caught only if it
changes an answer on a corpus query.

**Also unmapped on this side (see §7 for the full list):** set-engine write
admission (`src/zanzibar/setengine/engine.py::SetEngine._validate` steps (1) and (3),
`::SetEngine._would_cycle`, `::SetEngine._ensure_flow_graph`,
`::SetEngine._flow_reaches`) and the `::Interner` id-recycling
layer.

## 3. The graph-index state and reads (T2 — `GraphIndex/State.lean`)

| Lean | models | Python |
|---|---|---|
| `GraphIndex/State.lean::GraphState` (nodes/edges/residue/outbox/watermark) | materialized closure + residue + delta stream | `src/zanzibar/graphindex/models.py::Node` (identity/keying), `::Residue` (symbolic `(stars, neg)` — plus a `version` column with **no Lean counterpart**, §7), `::DeltaOutbox`; helpers in `src/zanzibar/graphindex/outbox.py`; the pairs in `src/zanzibar/graphindex/pairsets.py::PairSets`, read back by `src/zanzibar/graphindex/pairstore.py::iter_pairs` |
| `GraphIndex/State.lean::GraphState.reach` / `::reachB` (fuel = node count) | the O(1) closure probe | `src/zanzibar/graphindex/core.py::ReachabilityIndex.check_reachable_by_id` / `::ReachabilityIndex.check_reachable` (`indirect_edge_count > 0`) |
| `GraphIndex/Closure.lean::DirectGraph`, `::pathCount`, **`::pathCount_addEdge` / `::pathCount_removeEdge` (T4)** | ref-counted path-count closure maintenance — **the hottest correctness surface, and it had NO row until 2026-07-26** | `src/zanzibar/graphindex/core.py::ReachabilityIndex._add_direct_edge_unsafe` → `src/zanzibar/graphindex/overlay.py::Overlay.change_direct` (the edge's own row) and `src/zanzibar/graphindex/overlay.py::Overlay.change_block` (the products `phat a u * phat v b`, a block of subjects x objects), and `src/zanzibar/graphindex/core.py::ReachabilityIndex._remove_edge_locked`; since 2026-12-25 also `::ReachabilityIndex._change_edges_from_unreached`, many edges to one object at once (§7.1). The rows are changed in memory and sent when the write call ends (§7.1, the overlay entry). **Honest caveat:** T4 is proved on `DirectGraph` — a bare `structure DirectGraph where dcount : V → V → Nat`. `DirectGraph` occurs in **exactly one file** (`Closure.lean`) and that file mentions `GraphState` **zero times**; there is **no theorem connecting `pathCount` to `GraphState.edges`**. So the ref-counted closure arithmetic is **inspection-pinned to the closed form, not chain-integrated**: the chain's own theorems never invoke T4 |
| `GraphIndex/State.lean::GraphModel.probeNonDerived` (≤4 probes) | untainted read | `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_internal` — the probe assembly (`::WildcardIndex._check_internal.key`, probes 1–4 into one row-value `IN`). Split out of `::WildcardIndex.check` 2026-08-21 (BL-2): the public entry now carries a leaf-family deny fence the model's query space never exercises; the probe algorithm is byte-identical. ⚠ **TK144 (2026-10-17):** `_check_internal` gained a `reflexive` flag (default `True`, the public read). With `reflexive=False`, or on a bare or star subject, the probe assembly is still the four probes modelled here. On a concrete userset with `reflexive=True` it adds the self-relation's seed probes (`seed_keys` / `w_seed_keys`), which `GraphIndex/SelfRead.lean::GraphModel.checkRAux` models (rows below). **2026-12-25 (`TK-349`):** inside ONE lookup the last step, "is any of these pairs in the closure", can be answered from closure rows that lookup has already read (`src/zanzibar/graphindex/wildcard.py::WildcardIndex._read_once`, §7.3); a `check` of its own asks the database, or, inside a write call, the rows that call holds (`src/zanzibar/graphindex/overlay.py::Overlay`, §7.1) **TK-380 (2026-12-27):** outside a write the same probes are sent as ONE statement that also looks the node ids up (`src/zanzibar/graphindex/checkreads.py::any_pair`, the witness test of a seed `w_any` folded in), so the answer is of one moment; the Lean probe reads one state and needs no change. |
| `GraphIndex/State.lean::GraphModel.probeDerived` (edge probe → `stars`∖`neg`, `upos`; edge hit skips `neg` — I6) | derived read path | `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_derived`, reading `::WildcardIndex._residue_state`. ⚠ **TK144 (2026-10-17):** that is now the read for a bare or star subject, and for every subject when `reflexive=False` (the reconcile, the invariants, I9). A concrete userset subject on the public read answers True for itself; else, since `TK-356` (2026-12-27), this same stored read, except on the keys `src/zanzibar/schema/selfmoves.py::UsersetMoves.moved` names, where the definition is evaluated by `src/zanzibar/graphindex/wildcard.py::WildcardIndex._derived_read_eval` (challenge C5). `GraphIndex/SelfRead.lean::GraphModel.checkRAux` still describes the evaluation on every key (rows below, §7.5 item 5) **TK-380:** outside a write the edge probe, the residue and the subject's id are one statement (`src/zanzibar/graphindex/checkreads.py::derived`). |
| `GraphIndex/State.lean::GraphModel.check` (route by `isDerived`) | `WildcardIndex._check_internal` | `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_internal` (routes `(o_type, relation) ∈ schema_info.derived_families` to `::WildcardIndex._check_derived`). The public `::WildcardIndex.check` is modeled by `GraphModel.checkPublic` in the row below — **as of 2026-08-28 the fence is IN the model**; before that it was recorded here as "outside the modeled query space", which was true only while nothing minted leaf names. **TK144 (2026-10-17):** the routing is unchanged; the reflexive read, which routes the same way, is `GraphIndex/SelfRead.lean::GraphModel.checkR` (rows below) |
| **`GraphIndex/Fence.lean::GraphModel.checkPublic`** (leaf-family deny, else `check`) | **the PUBLIC read — the BL-2 fence, modeled** | `src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` (the public entry; answers `False` for every leaf-family name and delegates the rest to `::WildcardIndex._check_internal`). Landed 2026-08-28 (`P3` leg 7) so the PUBLIC headline can stay UNGUARDED once 4c-ii mints leaf nodes: the leaf case is discharged by the fence, not by a hypothesis on the caller. ⚠ **Corrected 2026-09-02d — this sentence said "the headline", unqualified, and 4c-ii made that false of one row.** It holds for `graph_correct_public` (statement byte-identical, row 28) and for `correct_applies` / `w3d2E_correct_applies` (rows 46/56, which discharge the guard in place off the `split` they already carry). It does NOT hold for the INTERNAL `FullScope.lean::graph_correct` (row 27), which is stated over the unfenced `GraphModel.check` and therefore has no fence to discharge from: it gained `hql : publicOfLeaf S q.object.type q.relation = none` when the flip landed, and that is the ONE statement-pin row the whole co-landing moved. Pinned apart in Python by `tests/test_reg18_leaf_name_read_leak.py`; non-vacuity in Lean by `FullScope.lean::W4WitnessDirect.fence_changes_answer` (the four `publicOfLeaf` polarity pins do NOT catch a fence removal — only that one does). ⚠ **TK144 (2026-10-17):** `WildcardIndex.check` now delegates with `reflexive=True`, so its twin is `GraphIndex/SelfRead.lean::GraphModel.checkPublicR` (the same fence, then `checkR`; rows below). `checkPublic` is that read with the self-relation off, and on a bare or star subject the two are equal by definition (`checkRAux` falls through to `check`) |
| `GraphIndex/SelfBridge.lean::seedRels` (TK144) | the self-relation's SEED relations: declared untainted relations whose node at the subject's object holds the subject through computed arms (computed as `semR` on the empty store) | `src/zanzibar/schema/compiler.py::_self_seed_table` (`SchemaInfo.self_seeds`, the transitive closure of the compiled Computed Rules). Python's table also names compiled LEAF predicates; the model's derived read abstracts a leaf as a read of its public operand, exactly as `GraphState.checkFnR` already does (§7.5) |
| **`GraphIndex/SelfRead.lean::GraphModel.checkRAux`** / `::GraphModel.checkR` (TK144) | **the reflexive read**: base read on a bare/star subject; on a concrete userset, untainted = base read OR seed-node hit OR base read from each seed subject; derived = self hit OR the definition evaluated with reflexive operand reads (challenge C5) | `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_internal` (the `seed_keys` / `w_seed_keys` probes) and `::WildcardIndex._check_derived` (the `reflexive` branch) -> `::WildcardIndex._derived_read_eval` -> `src/zanzibar/graphindex/processor.py::_EvalContext` with `reflexive=True`. ⚠ Since `TK-356` the Python takes that path only on the keys the self-relation can move and reads the residue on the others; the model evaluates all of them (§7.5 item 5, NOT proved). Gaps in §7.5 |
| `GraphIndex/SelfRead.lean::GraphModel.checkPublicR` | the reflexive PUBLIC read (the `BL-2` fence, then `checkR`) | `src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` |
| `GraphIndex/SelfRead.lean::graph_correctR` / `::graph_correct_publicR` / `::backend_equivalenceR` / `::exclusion_effectiveR` / `::no_ghost_grantR` (TK144) | T2b / T3 / T6 over `semR`, under exactly the bundles of the unsuffixed theorems, proved FROM `graph_correct` | the graph-mode conformance suites (`test_conformance_graph.py`), whose two self-relation corpora (`selfrel_cross_object`, `selfrel_cross_object_no_admin_restriction`) are decided in-premise by `zcli` mode `"fragment"`; non-vacuity `GraphIndex/SelfWitness.lean::SelfWitness.driver_flip` |
| `GraphIndex/State.lean::GraphAccepts` | decision-15 compile-scope rejection | `src/zanzibar/schema/compiler.py::_reject_object_wildcard_scope` (object wildcards on derived + wildcard usersets over derived) and `::_reject_doubly_bridged_shapes` (a literal `T:*#p` userset restriction that is also an object-wildcard shape), raising `src/zanzibar/schema/errors.py::UnsupportedByGraphIndex` / `src/zanzibar/schema/errors.py::DoublyBridgedShapeError` (F1/F2, spec-deviations 2026-07-17). Each only NARROWS the admissible schema space — no modeled algorithm change (`GraphState.admitEdge` untouched) |
| `GraphIndex/State.lean::Quiescent` | outbox drained at the commit boundary (I10) | `src/zanzibar/graphindex/processor.py::DeltaProcessor.audit_fixpoint`; `src/zanzibar/graphindex/invariants.py::_check_outbox_sanity` |
| **`GraphIndex/State.lean::Inv`** | **8 named clauses — relabeled below; the old "I1–I3 structural + I6 ×4" label overclaimed** | `src/zanzibar/graphindex/invariants.py::check_invariants` + `::_check_derived_invariants` + `::_check_residue_rows` |

**The `Inv` row, stated honestly (rewritten 2026-07-26, ZT-P4-2b).** The previous
revision labeled `Inv` *"8 clauses: I1–I3 structural + I6 residue hygiene ×4"*.
Its eight fields are `schemaEq`, `nodeEnc`, `edgesClosed`, `acyclic`,
`negStarCovered`, `negEdgeFree`, `uposEdgeFree`, `uposNegDisjoint`. Mapping them
onto the Python I-series:

| Lean clause | Python invariant | coverage |
|---|---|---|
| `schemaEq` | — | modeling bookkeeping (the state was built for `S`) |
| `nodeEnc` | node encoding (`name == '*' ⟺ variant ≠ plain`) | full |
| `edgesClosed` | I1, **endpoint existence only** | partial — I1's *count algebra* (`indirect ≥ direct`, `indirect > 0`, no negative direct) is NOT modeled |
| `acyclic` | I2 | **full — the only fully-modeled invariant** |
| `negStarCovered` / `negEdgeFree` / `uposEdgeFree` / `uposNegDisjoint` | 4 of I6's sub-clauses | partial (see below) |
| — | **I3 (bridge hygiene/completeness)** | **not a clause at all.** Lean's own `Inv` docstring concedes: *"The path-count algebra (I1's `p ≥ d`), refcounts (I13), and the full bridge completeness (I3) … are not restated here"* |

**Python additionally enforces, with nothing modeling it:** I3 (bridge
justification, completeness AND exclusivity, both directions), I4 (namespace
classification of `'.'`-predicate leaf families), I5 (derived-flag exclusivity),
I7 (residue-version monotonicity), I10 (outbox sanity), I13 (`reference_count`
== direct-edge degree), and **eight further I6 sub-clauses** the model does not
carry: residue→missing-node, residue on a non-derived relation, `residue.relation`
vs its node, empty-row-persisted, stars outside declared subject shapes, dead
node id in `neg`, wildcard node in `neg`, userset `neg` subject implicit — plus
the `upos` mirrors (dead id, non-userset node, star-covered, implicit).
**The `upos` dead-node-id clause is precisely the one that catches `ZT-P0-1`.**

So the correct label is: **`Inv` = node encoding + I1-endpoints + I2 + four of
I6's twelve-odd sub-clauses.** Roughly one-and-a-bit of the eleven invariants
Python runs. The omissions are now listed in §7 rather than left implicit.

## 4. The write path (`GraphIndex/Write.lean`, `ObjStarWrite.lean`, `UsStarWrite.lean`, `RulesWrite.lean`, `Cascade.lean`)

| Lean | models | Python |
|---|---|---|
| `GraphIndex/Write.lean::GraphState.admitEdge` (`a ≠ b` ∧ no back-path) | cycle rejection | `src/zanzibar/graphindex/core.py::ReachabilityIndex._add_edge_locked` (self-edge `ValueError`, then the reverse-reachability `ValueError`), reached under `::ReachabilityIndex._lock_store` + `::ReachabilityIndex._require_live_nodes` via `::ReachabilityIndex.add_edge_by_id` / `::ReachabilityIndex.add_edge` |
| `GraphIndex/Write.lean::GraphState.writeDirect` | one guarded closure-edge insert | `src/zanzibar/graphindex/wildcard.py::WildcardIndex.add_tuple` → `::WildcardIndex._add_tuple_trusted` → `src/zanzibar/graphindex/core.py::ReachabilityIndex.add_edge` / `::ReachabilityIndex.add_edge_by_id` |
| **`GraphIndex/ObjStarWrite.lean::GraphState.bridgedConcrete` / `::GraphState.ensureBridges` / `::GraphState.writeWild`** | **object-wildcard (out-)bridge materialization — an EXISTING Lean model that this file never listed** | `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_bridges` (out-bridge half), `::WildcardIndex._bridge_degree`, `src/zanzibar/graphindex/overlay.py::Overlay.nodes_of` (the concrete nodes of a shape); shapes from `src/zanzibar/schema/rules.py::SchemaInfo.bridged_out_shapes` |
| **`GraphIndex/UsStarWrite.lean::GraphState.bridgedInConcrete` / `::GraphState.ensureInBridges` / `::GraphState.writeUsStar`, `::Schema.isSubjectWildcardUserset`** | **wildcard-userset (in-)bridge materialization — likewise previously unlisted** | `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_bridges` (in-bridge half), teardown via `::WildcardIndex._strip_bridges` / `::WildcardIndex._maybe_remove_bridges`; shapes from `src/zanzibar/schema/rules.py::SchemaInfo.bridged_in_shapes` and `::SchemaInfo.subject_wildcard_shapes` |
| **`GraphIndex/UsStarWrite.lean::Schema.isStarTuplesetThrough`** (added 2026-08-14, part (i) of the `ttuStarFree` lift) | the star-tupleset TTU **through-shape** half of the bridged-in set: a TTU `p from ts` whose tupleset relation carries a bare wildcard `[t:*]` derives the subject shape `(t, p)`. Previously declared out of scope, and that declaration WAS the hole that made `graph_correct` FALSE without `W4Fragment.ttuStarFree` | `src/zanzibar/schema/compiler.py::derive_schema_info`'s SECOND loop (`src/zanzibar/schema/syntax.py::_iter_ttus` + `src/zanzibar/schema/syntax.py::_iter_directs`, `r.wildcard and r.predicate == '...'`), feeding `src/zanzibar/schema/rules.py::SchemaInfo.subject_wildcard_shapes` |
| **`GraphIndex/RulesBareStar.lean::TtuStarFreeW`** (MOVED there 2026-09-14i, body byte-unchanged — the elimination sites are all upstream of `TtuStarWide.lean`, which imports `GraphIndex/Exec.lean` and so `FullScope.lean`) **/ `GraphIndex/TtuStarWide.lean::ttuStarFreeWB` / `::removeGateBW`** (2026-08-16, part (iv) groundwork — **NOT WIRED**) | the WIDENED `ttuStarFree`: a stored star-subject tuple matching a TTU arm is admitted **iff the through-shape it produces is bridged in**. `GraphIndex/TtuStarWide.lean::ttuStarFreeWB_iff` is the machine-checked answer to part (iv)'s standing blocking question — the widened predicate IS decidable by a `Bool` function, because `GraphIndex/UsStarWrite.lean::Schema.isSubjectWildcardUserset` already is | Python declares that shape in `src/zanzibar/schema/compiler.py::derive_schema_info` and `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_bridges` builds the in-bridge, so the widened condition says "Python would bridge this". ⚠ `FullScope.lean::W4Fragment`'s `ttuStarFree` field is UNCHANGED and must stay so until part (ii) composes `GraphIndex/UsStarWrite.lean::GraphState.ensureInBridges` into the rule-routed write path — the 2026-08-10 refutation stands until it does. ★ **UPDATE 2026-09-14: part (ii) has now composed it** (`P6` step 3b — `GraphIndex/LeafRules.lean::GraphState.writeRulesRaw` folds `GraphIndex/UsStarWrite.lean::GraphState.writeBridgedOne`), so the PRECONDITION is met and the 2026-08-10 refutation no longer blocks the widening. The field is still UNCHANGED: widening it is part (iv), PARKED as `TK-277` (owner 2026-09-15d) and declared a standing model-scope limit in §7.6, and nothing in step 3b touched `TtuStarFreeW` |
| `GraphIndex/RulesWrite.lean::RRule` / `::exprArms` / `::schemaRewrites` (**taint-filtered** — derived keys emit no arms; the LEAF half is `GraphIndex/LeafRules.lean::leafRewrites`, leg 7 step 4c-i) | compiled Computed/TTU rewrite rules, fanned out ONLY for untainted keys | `src/zanzibar/schema/rules.py::_rewrite_rule`, `src/zanzibar/schema/compiler.py::_emit_expr`; the taint routing is the `if (object_type, relation_name) not in tainted: _emit_expr(...)` loop in `src/zanzibar/schema/compiler.py::compile_ruleset`, mirrored by `S.defs.filter (!isDerived …)` in `schemaRewrites` (added 2026-07-17 — see §7) |
| `GraphIndex/RulesWrite.lean::rewriteClosureRaw` | the write fan-out worklist, before dedup | `src/zanzibar/schema/rules.py::RuleSet.apply`'s expansion (dispatch built by `::RuleSet._build_dispatch`, candidates by `::RuleSet._candidates`) |
| `GraphIndex/RulesWrite.lean::rewriteClosure` | the write fan-out worklist **incl. the dedup** (2026-08-08, §7.2 item 6) | `src/zanzibar/schema/rules.py::RuleSet.apply` in full — its `processed` set is the dedup AND the termination mechanism, so this is not an optional mirror |
| `GraphIndex/RulesWrite.lean::mem_rewriteClosure_iff` | dedup is membership-transparent | — (model-internal bridge; no Python counterpart) |
| `GraphIndex/Cascade.lean::GraphState.writeLoggedOne` / `::GraphState.removeLoggedOne` / `::GraphState.writeLoggedRules` (`:190-191`) / `::GraphState.removeLoggedRules` (`:340-341`) | routed write + delta row per accepted flip. ★ **BOTH logged legs fold the SAME leaf-routed list since 2026-09-05** (4c-ii step (α) for the write leg, step R5 for the remove leg): `(rewriteClosureL S (rawWriteTuples S t)).foldl …` — stage 1 is `GraphIndex/Leaf.lean::rawWriteTuples` (the raw write re-addressed onto its storage-bearing leaves), stage 2 is `GraphIndex/LeafRules.lean::rewriteClosureL` (closure under `schemaRewritesL = schemaRewrites ++ leafRewrites`). The write leg's unlogged evalEq twin is therefore `GraphIndex/LeafRules.lean::GraphState.writeRulesRaw`, NOT `GraphIndex/RulesWrite.lean::GraphState.writeRules`. Folding the PLAIN `GraphIndex/RulesWrite.lean::rewriteClosure` on the remove leg while the write leg folded the L closure was a MODEL BUG (the minted leaf edge survived a write-then-remove — "the edge leak"); the legs are symmetric in Python, so they are symmetric here | `src/zanzibar/schema/rules.py::RuleSet.apply` + per-triple `src/zanzibar/graphindex/wildcard.py::WildcardIndex.add_tuple` / `::WildcardIndex.remove_tuple`; delta rows made by `src/zanzibar/graphindex/overlay.py::Overlay._set` (one per pair that starts or stops being reachable, kept in order) and written by `src/zanzibar/graphindex/overlay.py::Overlay._send_flips`. **The leg symmetry is a fact about Python, not a modelling choice:** `src/zanzibar/store/apply.py::_apply_row` (`:62-66`) picks `fn = widx._add_tuple_trusted if row.op == 'ADD' else widx._remove_tuple_trusted` and THEN runs one `for d in ruleset.apply(triple): fn(...)` — the fan-out is computed once, OUTSIDE the ADD/REMOVE choice, so the retraction retracts byte-for-byte what the write materialised |
| **`GraphIndex/Leaf.lean::leafPred` / `::isLeafPred` / `::leafNode`** (leg 7 step 3, 2026-08-09; MAPPED 2026-08-14 — previously unrecorded) | leaf-family addressing: `R.i` naming, the dot-carrying test, and the leaf object node | leaf names minted `f'{relation}.{counter[0]}'` pre-order over persisted leaves by `src/zanzibar/schema/boolean.py::_build_plan_tree`; the dot-carrying scan is I4 in `src/zanzibar/graphindex/invariants.py::_check_derived_invariants`. `'.'` is reserved in declared relation names by `src/zanzibar/schema/parser.py::_validate_ast_references`, which is what makes leaf nodes provably distinct from bare ones (no new axiom — `Core/Schema.lean::relNameOK`) |
| **`GraphIndex/Leaf.lean::PLeaf` / `::persistedLeaves` / `::unionSpineLeaves` / `::atomLeaves` / `::derivedAnywhere`** (leg 7 step 4c-pre, 2026-08-15; **ALLOCATION ORDER CORRECTED TWICE — 2026-08-16 and 2026-08-16b**) | the leaf-family ALLOCATION. ⚠ **The 2026-08-15 "pre-order over persisted-leaf positions" reading was measured WRONG.** Python stops at each maximal PURE subtree and MERGES it: all `Direct` restrictions into ONE storage leaf allocated FIRST, then all other members into ONE closure leaf. ⚠⚠ **And a binary recursion over the encoded AST is ALSO wrong**: an impure union's left spine must be FLATTENED, never merged (`GraphIndex/Leaf.lean::unionSpineLeaves`) — see §7.2's n-ary-allocation entry for why. A leaf's index is its position in that order | `src/zanzibar/schema/boolean.py::_build_plan_tree`'s `build` (`alloc` the only minting site) via `::_is_pure` and its nested `_split_pure`. Measured 2026-08-16: `(a or b) but not banned` → `r.0 = {a,b}` / `r.1 = banned` (not three leaves); `(a or [user]) but not banned` puts the storage leaf at index 0 ahead of `a`; and (2026-08-16b) `a or b or c or safe` with `safe` derived → THREE leaves, where a binary recursion merged them into one. ⚠ **The "82/82 derived keys agree" validation this row used to carry is RETRACTED (2026-08-16b)** — that diff consumed Python's n-ary AST, not the left-folded tree Lean receives, so it was blind to the spine defect on the in-fragment corpus `nary_union_derived4`. Re-run over the BINARIZED AST the corrected model is 0-disagreement; the retracted instrument is written up in `docs/sabotage-procedure.md` |
| **`GraphIndex/Leaf.lean::isPure` / `::splitPure` / `::unionAll` / `::pureLeaves` / `::isTaintedUserset`** (the corrected allocation's parts, 2026-08-16) | purity (boolean-free AND derived-free), the pure-subtree flattening, the at-most-two-leaves emission, and the tainted-userset test that peels `[T#P]` restrictions into their own storage leaves | `src/zanzibar/schema/boolean.py::_is_pure` and `::_build_plan_tree`'s nested `_split_pure` / `build` non-pure-`Direct` arm (`PDerivedUserset`, Python `LeafFamily.kind = 'userset-storage'`). ⚠ The userset split is REACHABLE FROM A LIVE FIXTURE — `tests/fga_schemas/userset_over_derived.fga::doc#editor` — where the pre-2026-08-16 model routed the userset subject to the wrong leaf. ★ **Since 2026-10-14 (`TK132`) the `.ttu` case tests the tupleset's PARENT TYPES** (`GraphIndex/Leaf.lean::ttuParentTypes`, the twin of `Spec/Stratify.lean::exprRefs`' taint walk): the target must be underived on EVERY type the tupleset admits, which is `src/zanzibar/schema/boolean.py::_is_pure` over `src/zanzibar/schema/boolean.py::_member_types` (`all`, not `any`: `GraphIndex/LeafRules.lean::LeafRuleWitness.lrMix_mixed_parent_drop`, with the Python `any` control in `formal/conformance/test_conformance_leaf_rules.py::test_python_side_sabotages_are_caught`). The cross-type shape now allocates as in Python (`GraphIndex/LeafRules.lean::LeafRuleWitness.lrXt_cross_type_kept`). HISTORY, kept per §8: until 2026-10-08 the case used the type-agnostic `derivedAnywhere` and was backed by a Python refusal (the exclusivity pass's own name test; measured 2026-08-16, `ValueError: Rule then-pattern carries a derived subject predicate`); `TK126` keyed both I5 checks (`src/zanzibar/schema/compiler.py::_validate_ttu_tuplesets`, the exclusivity loop in `src/zanzibar/schema/boolean.py::compile_boolean_schema`) on `(type, relation)`, the backing went, and the model dropped an arm Python kept (§7.1 `TK126` entry, CLOSED by `TK132`). The cascade proofs that used to read a leaf fact off the old test now take it as the explicit carry in the next row |
| **`GraphIndex/LeafRules.lean::LeafTtuTargetsUnderived`** (`TK132`, 2026-10-14) — an HONEST carry, not an admission narrowing | every leaf rule's TTU target is derived on NO type (`GraphIndex/Leaf.lean::derivedAnywhere`). It is the leaf-layer fact the cascade termination chain consumes (`GraphIndex/LeafRules.lean::ttuTargetsSatL_ne_of_noTtuTarget` and `::rewriteClosureL_subject_pred_ne_of_noTtuTarget` take it as `hLTU`), promoted from a theorem to a premise because under the faithful `isPure` it is FALSE in general (`GraphIndex/LeafRules.lean::LeafRuleWitness.hLTU_load_bearing`, at `SlXt`). Discharged on `W4Fragment`, where it is vacuous, by `GraphIndex/CascadeStable.lean::leafTtuTargetsUnderived_of_computedOrDirect` (which needs `NodupKeys`: `GraphIndex/FragmentDecide.lean::LeafRuleWitness.leafTtuTargetsUnderived_needs_nodup`). Headline statements that carry it: `GraphIndex/CascadeStrata.lean::runCascade2_no_abort` and `::cascade2_drains`. ★ **CORRECTION 2026-11-25 (salvaged from the read-only review of `TK132` commit `22d4b16`, made 2026-10-14 and kept only in gitignored scratch until now):** the headline pair is not the whole list. The one-stratum audited theorems `runCascade_no_abort` and `cascade_drains` in `GraphIndex/Cascade.lean`, and the stratum fence `round2_key_reads_derived` in `GraphIndex/CascadeStrataSettle.lean`, take `hLTU` as well (READ first-hand 2026-11-25: each signature carries `(hLTU : LeafTtuTargetsUnderived S)`). They are named here, not anchored, so this correction adds no row to `formal/correspondence_anchor_pin.txt` | **none — Python imposes nothing.** `SlXt` and TK126 variants `D` / `D_nested` are admitted and served (oracle-checked, `tests/test_tk126_ttu_target_name_collision.py`), and the carry is FALSE on them. ⚠ **That is a SCOPE LOSS for the two headline statements, accepted on purpose**: they no longer cover `D` / `D_nested` / `SlXt`, and their earlier nominal coverage was coverage of a model that was not the code. A typed repair that buys it back (a store-level declaredness premise plus a type-aware closure lemma, design L-B) is deferred to `TK133` (`docs/tk132-lean-ispure-ttu-target-2026-10-14.md`, "Decision 2026-10-14"). ★ **CORRECTION 2026-11-25 (same `TK132` review, 2026-10-14):** the scope loss is the whole CLASS, not the three shapes listed above: a TTU arm kept as a pure leaf in a derived def whose target NAME is derived on some type. That includes the `TK119` witness `W3_merged_computed_ttu`, whose Lean twin `SlW3` (in `GraphIndex/LeafRules.lean`) meets the `NoTtuTarget` and `NoBridgedDerived` twins while the carry is FALSE on it. UNVERIFIED here: that is the reviewer's report of a 2026-10-14 `lake env lean` probe whose output was never saved, not re-run. The same review also found that putting `_is_pure` back on the old NAME test turns exactly `TK126:D`, `TK126:D_nested`, `TK126:SlXt` and `WIT:W3` red, each diff the exact mirror of the deleted pre-`TK132` expected value (also reported, not re-run). The permanent sabotage asserts only the red SET |
| **`GraphIndex/Leaf.lean::leafPublic` / `::publicOfLeaf`** (the (α)-fork leaf→public map, 2026-08-15) | INDEX-AGNOSTIC by construction — the dot-free prefix, never a literal `".0"` (scope doc §11.5, control C2); `publicOfLeaf_rawWriteRels` is the round trip `affectedKeys`' own-key branch will consume at step 4c | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` — the `isinstance(fam, LeafFamily)` arm recovers `fam.owner_relation` from the compiled table; the model's analogue of that table is `S.keys` + `isDerived`, exactly as §11.5 records |
| **`GraphIndex/Leaf.lean::rawWriteRels` / `::rawWriteTuples` / `::GraphState.writeDirectRaw`** (leg 7 step 4a, REWORKED 2026-08-15 on measurement) | the RAW write fan-in-expanded onto every MATCHING storage-bearing leaf at its allocation index — BOTH kinds route, the merged `Direct` block (`PLeaf.storage`) and a tainted userset restriction's own leaf (`PLeaf.userset`, Python `LeafFamily.kind = 'userset-storage'`); `PLeaf.closure` leaves are rule-fed (§ the 4c-i row) and take no raw write. The TUPLES are forked, not the write path. Replaces the 2026-08-09 single-target index-0 `rawWriteRel`, which was measured wrong in index (Python mints `approver.2`) AND arity (an overlapping-restriction write lands on BOTH storage leaves) | `src/zanzibar/schema/rules.py::RuleSet.apply` re-addresses via `::replace_relation` once per matching `RewriteFilter` (the fan-in expansion, deduped), then the ordinary write runs per triple, so `GraphIndex/Write.lean::GraphState.writeDirect` stays byte-identical; subject matching mirrors `Spec/Semantics.lean::restrictionMatches` |
| **`GraphIndex/LeafRules.lean::keyLeafRewrites` / `::leafRewrites` / `::schemaRewritesL`** (leg 7 step **4c-i**, 2026-08-16) | the LEAF-PROVENANCE rule layer: each derived key's CLOSURE leaves compile to ordinary rewrite rules whose target is the minted leaf name, at its allocation index. This is the half `GraphIndex/RulesWrite.lean::schemaRewrites` deliberately omits (its taint filter). Provably disjoint from it — `GraphIndex/LeafRules.lean::schemaRewrites_leafRewrites_disjoint` — because untainted rules target declared (dot-free, by `WF`) names and leaf rules target minted ones | `src/zanzibar/schema/boolean.py::_emit_leaf_expr` (Computed/TTU → `::_rewrite_rule(expr, object_type, leaf)`; `Direct` → `RewriteFilter`, i.e. the storage routing modelled by `rawWriteRels`). **Differential-checked against the Lean definition ITSELF since `TK119` (2026-10-14)** by `formal/conformance/test_conformance_leaf_rules.py`: `zcli mode="leaf-rules"` (`Cli.lean::leafRulesJson`) prints `schemaRewrites S` and `leafRewrites S` as separate halves, and each must equal the `Rule`s `src/zanzibar/schema/compiler.py::compile_ruleset` emits, as a MULTISET (a duplicated arm counts) with the untainted order and the within-key leaf order equal too, on every curated corpus, every `tests/fga_schemas/*.fga` fixture, `formal/conformance/corpus.py::LEAF_RULE_WITNESSES` and `formal/conformance/corpus.py::TK126_SERVED_SCHEMAS`; a Python compile refusal is a failure, never a skip. Non-vacuity is pinned BY NAME (leaf-TTU, merged-leaf and duplicated-arm witnesses) plus a floor on matched non-empty leaf halves, and the module carries a permanent Python-side sabotage (`formal/conformance/test_conformance_leaf_rules.py::test_python_side_sabotages_are_caught`). Rule order ACROSS derived keys is not compared: Python walks `sorted(tainted)`, the model walks declaration order, so the `schemaRewritesL` docstring's "order mirrors `compile_ruleset`" holds within a key only. Since `TK132` (2026-10-14) there is NO exception: the four sources of the former `TK132` shape (a TTU arm in a derived def whose target NAME is derived on some type the tupleset does not admit; until then positively pinned to their exact diffs, which all vanished on the `TK132` tree) are ordinary agreeing sources, the set of disagreeing sources must be EMPTY, and the permanent sabotage puts `_is_pure` back on the old NAME test and asserts that exactly those four go red (`formal/conformance/test_conformance_leaf_rules.py::_is_pure_name_test`). A second, state-level instrument compares the materialized leaf-row edges on the same shapes (`formal/conformance/test_conformance_tk132_leaf_rows.py::test_leaf_rows_equal`). The 2026-08-16 one-off probe this test replaces only ever compared single-`computed`-arm closure leaves: no corpus or fixture source has a leaf TTU rule or a merged closure leaf, on either side (`docs/tk119-leaf-rules-differential-2026-10-14.md`) |
| **`GraphIndex/LeafRules.lean::rewriteClosureL` / `::rewriteClosureRawL` / `::rewriteClosureAuxL` / `::rewriteStepL`** (2026-08-16) | the rewrite closure over the FULL rule set, generalised from one seed to the seed LIST the fan-out produces; `GraphIndex/LeafRules.lean::rewriteClosureRawL_singleton` collapses it to `GraphIndex/RulesWrite.lean::rewriteClosureRaw` on an untainted schema | `src/zanzibar/schema/rules.py::RuleSet.apply`, read as two stages: the `RewriteFilter` fan-in expansion builds `seeds`, then the `processed`-deduped worklist fires every matching `Rule` to a fixpoint. The dedup is per-`apply` and therefore spans the whole seed list |
| **`GraphIndex/LeafRules.lean::GraphState.writeRulesRaw`** (2026-08-16; **"NO CALLER YET" until 2026-09-05** — it is now the evalEq twin of the re-pointed logged write path, cell 3) | the leaf-routed rule write: fan-out, then closure under the leaf-aware rules, then today's `writeDirect` per triple. `GraphIndex/LeafRules.lean::writeRulesRaw_untaintedSchema` proves it IS `writeRules` on any schema with no derived key | `src/zanzibar/schema/rules.py::RuleSet.apply` + `src/zanzibar/graphindex/wildcard.py::WildcardIndex.add_tuple` per expanded triple. ★ **THE FLIP LANDED 2026-09-05 (step 4c-ii + step 7), and it corrects this row's own prediction.** The row said re-pointing `GraphIndex/Cascade.lean::GraphState.writeLoggedOne` / `GraphIndex/RulesWrite.lean::GraphState.writeRules` at this def was step **4c-ii**. What actually landed: `GraphState.writeLoggedRules` (`GraphIndex/Cascade.lean`) now folds `rewriteClosureL S (rawWriteTuples S t)` — the leaf-routed closure — instead of `rewriteClosure S t` over public relation names, and this def is its evalEq twin. `writeRules`, `rewriteClosure` and `reachedByRules_edge_sound` are UNCHANGED. Step 7 co-landed: P6 is retired (next row) |
| **projection `P6`** — `formal/conformance/extractor.py::_edge_projection` — ★ **RETIRED 2026-09-05** | the leaf-family copy the model did **not** have until the flip; leg 7 step 7 retired the projection. The branch is DELETED from the cascade and the `"P6"` ledger key with it (option (a): key removed, not kept at 0 — a retired filter must not publish a permanent zero). P7 is **NOT** renumbered | Was Python-side ONLY: the filter dropped leaf edges before comparison. Since the flip the model emits them, so leaf rows reach the compare arm of `diff_states`. Landing criterion MET, measured 2026-09-05 over the 25 in-fragment corpora — pre-retire `{'corpora': 25, 'raw': 498, 'P1': 233, 'P2': 0, 'P6': 76, 'compared': 189}`, post-retire `{'corpora': 25, 'raw': 498, 'P1': 233, 'P2': 0, 'compared': 265}`, i.e. `compared` is exactly the old `compared + P6`; conformance collected count unchanged at 515. Replacement positive pin: `test_leaf_rows_reach_the_compare_arm` in `formal/conformance/test_conformance_state.py`, floor `_MIN_LEAF_COMPARED = 76` (sabotage 2026-09-05: re-inserting the P6 branch reddens it with `76 leaf-family row(s) are dropped by a projection other than P1`) |
| `GraphIndex/Cascade.lean::GraphState.nextDeltaId` / `::GraphState.pushDelta` / `::GraphState.maxOutboxId` | outbox append / autoincrement cursor | `src/zanzibar/graphindex/models.py::DeltaOutbox` + `src/zanzibar/graphindex/outbox.py::outbox_watermark` / `::outbox_rows` / `::drain_deltas`. The stream is modeled for WRITES only: a build of the whole index in one step puts one `SNAPSHOT` row in it, which no Lean definition has, and the readers raise `SnapshotRequired` on a range that holds one (§8, 2026-12-24 entry). **Where the code differs:** the model's outbox is the cascade's input and is always written. The code writes rows only for a store whose change log is on (off by default, `src/zanzibar/store/build.py::set_change_log`), and the cascade never reads them: it is fed in memory (the `frontierRows` row, §5; §8, 2026-12-30) |
| **`GraphIndex/CascadeStrata.lean::untOccCount`** (`:687`) and its shrink law `::count_removeLoggedRules` (`:716`) — ★ **RE-POINTED 2026-09-05 by step R5** | the R3 ref-count RHS: `Σ_{t ∈ T}` occurrences of edge `(a,b)` among **`rewriteClosureL S (rawWriteTuples S t)`** (was: the plain `GraphIndex/RulesWrite.lean::rewriteClosure S t`). With both logged legs folding the L closure, THIS is the `(S,T)` function of the reachable state — at a minted-leaf target the state count and the sum are both `1`, where the plain sum gave `0`; at a public derived target R3's own `isDerived` guard excludes the edge. Summing the plain closure while the legs fold the L closure is precisely what made R3 false on a write-only flip, so the two had to move together; forking `untOccCount` per leg was explicitly refused (the legs are symmetric, one function suffices). The shrink law needed no structural rework — it is list-generic, opening with `generalize rewriteClosureL S (rawWriteTuples S t) = us` (`:722`) | no direct twin: this is the model-internal statement of the ref-counted edge representation `src/zanzibar/graphindex/core.py::ReachabilityIndex` maintains (`Edge.direct_edge_count`); the empirical counterpart is the untainted-arm multiplicity compare in `formal/conformance/extractor.py::diff_states` |

*Renames/moves found in this section:* `_add_edge_locked` was cited at
`core.py:319-342`; that range later held the batch writer of P2, a different function.
2026-12-25 (`TK-349` step 3): `_emit`, `_flush_outbox`, `_add_direct_edge_unsafe_impl`,
`_add_db_edges_unsafe`, `_add_indirect_edges_batch_unsafe`, `_change_edges_piece`, `_closure_rows`,
`_evict_node` and `_name_entity` of `src/zanzibar/graphindex/core.py::ReachabilityIndex`, `_concrete_nodes_of_shape` of
`WildcardIndex` and `_sync_residue_refs` of `DeltaProcessor` are gone. What they did is in
`src/zanzibar/graphindex/overlay.py::Overlay`: `_set` / `_send_flips`, `change_direct`, `change_block`, `read_into` / `read_block`,
`kill`, `_name_entities`, `nodes_of` and `_send_records`.
2026-12-26 (`TK-366`, rows removed 2026-12-29 by `TK-372`): the pairs are read by
`src/zanzibar/graphindex/pairfacts.py::SetPairs`, which the `Overlay` holds, and written by
`src/zanzibar/graphindex/pairwrites.py::SetWrites`; `_set`, `change_direct` and `change_block`
decide the counts.

## 5. The delta processor / cascade (T2 reconcile half + T5 — `ReconcileStars.lean`, `ReconcileDiff.lean`, `Cascade.lean`, `CascadeStrata.lean`)

**This whole section was 100% wrong in the previous revision** (`ZT-P4-1`) and is
rebuilt from the current source. `src/zanzibar/graphindex/processor.py` has grown ~469 lines
since the citations were stamped and was rewritten again on 2026-07-26.

| Lean | models | Python |
|---|---|---|
| `GraphIndex/ReconcileStars.lean::wildcardShapes` — **BOTH passes since 2026-09-14h** (`declared ++ through`) | the subject-wildcard shape set → the star fold's candidate list | `src/zanzibar/schema/compiler.py::derive_schema_info` **in full**, feeding `src/zanzibar/schema/rules.py::SchemaInfo.subject_wildcard_shapes`; consumed at `src/zanzibar/graphindex/processor.py::DeltaProcessor.__init__` (`self.subject_shapes = sorted(widx.schema_info.subject_wildcard_shapes)`) by `::_EvalContext.leaf_stars`. ⚠ Modelled pass 1 ONLY until 2026-09-14h, while this row named the two-pass Python function — the drift that made a phantom userset subject answer wrongly (§7) |
| `GraphIndex/ReconcileStars.lean::declaredWildcardShapes` — pass 1 | wildcard shapes carried by a literal `[T:*]` / `[T:*#p]` restriction | `src/zanzibar/schema/compiler.py::derive_schema_info`'s FIRST loop (`:990-995`). **`FullScope.lean::W4Fragment`'s `wsBare` field is stated over THIS**, not over the combined list, so the fragment did not shrink when the second pass landed — `FullScope.lean::sxThruDerived_wsBare_over_full_list_fails` is that decision made red-on-regression |
| `GraphIndex/ReconcileStars.lean::throughShapes` — pass 2 | star-tupleset TTU through-shapes, as a LIST | `src/zanzibar/schema/compiler.py::derive_schema_info`'s SECOND loop (`:1001-1009`). The enumeration twin of the decision procedure `GraphIndex/UsStarWrite.lean::Schema.isStarTuplesetThrough`; the two are pinned equal by `GraphIndex/TtuStarWide.lean::mem_throughShapes_iff_isStarTuplesetThrough`, so this development's **two** independent transcriptions of one Python loop cannot silently disagree again |
| `GraphIndex/ReconcileStars.lean::GraphState.coveredFn` | star-subject coverage read | `src/zanzibar/graphindex/processor.py::_EvalContext.leaf_stars` (probes each declared shape with `'*'` as the subject NAME) and `::DeltaProcessor.member_stars` / `::DeltaProcessor.residue_stars` |
| `GraphIndex/ReconcileStars.lean::GraphState.reconcileResidueKey` (wholesale `stars`/`neg`/`upos` recompute) | the full-object recompute | `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile` steps (1) stars fold via `plan.stars_fn`, (0) the subjects incl. from-chain (`::_SetContext`, `::DeltaProcessor._from_chain_keys`), then `::DeltaProcessor._record_answers` (2b) `neg` and (2c) `upos` wholesale. **Since 2026-12-24 (`TK-349` step 2)** `neg` is taken over ALL listed subjects, not over a separate negative-candidate list: a covered subject whose answer is false sits in a negative leaf or in an operand's `neg`, so it is the same set (argued; netted by `tests/test_tk349_set_evaluation.py`) |
| `GraphIndex/ReconcileStars.lean::GraphState.reconcileKeyC` / `::GraphState.reconcileStarsKey` (residue-THEN-edges) | the ORDER: residue written before the edge audit | `src/zanzibar/graphindex/processor.py::DeltaProcessor._record_answers` — step (3) `::DeltaProcessor._store_residue` upsert precedes the step-(4) edge writes |
| **`GraphIndex/ReconcileDiff.lean::GraphState.reconcileStarsKeyD`** (and `::GraphState.reconcileKeyD`) — the DIFFING pass (stale-edge retraction) | want/have edge diff | `src/zanzibar/graphindex/processor.py::DeltaProcessor._record_answers` computes `want = should and not covered` for each listed bare-entity subject, compares against the object's direct edges (`::_SetContext`, read once through `src/zanzibar/graphindex/overlay.py::Overlay.read_into` / `::Overlay.read_block`), and in step (4) adds, then removes, the differences via `src/zanzibar/graphindex/processor.py::DeltaProcessor._write_derived_people` (together since 2026-12-25, §7.1; one by one through `::DeltaProcessor._write_derived` where a batch is not allowed). **The definition lives in `ReconcileDiff.lean`, which this file never named** |
| `GraphIndex/CascadeStrata.lean::GraphModel.graphRecR` / `::GraphState.checkFnR` / `::GraphState.coveredFnR` — the ROUTED operand read | untainted → closure probe; derived → residue read | `src/zanzibar/graphindex/processor.py::_EvalContext` (`::_EvalContext.leaf_check` → `WildcardIndex._check_internal`, the unfenced probe entry — the public `check` denies leaf names since BL-2, 2026-08-21; `::_EvalContext.derived_check`/`::_EvalContext.derived_stars` → `::DeltaProcessor.derived_check` → `WildcardIndex._check_derived`; `::userset_*`, `::ttu_*`, `::tupleset_ttu_*` for the other leaf kinds), plus `::DeltaProcessor.member_check`. **TK144 (2026-10-17, re-read after the anchor-pin regeneration):** `_EvalContext`, `::DeltaProcessor.derived_check` and `::DeltaProcessor.member_check` gained a `reflexive` flag defaulting to `False`, and the cascade, the I9 audit and the invariants never pass `True`, so THIS row (the non-reflexive routed read) is unchanged. `member_check` now calls `WildcardIndex._check_fenced(reflexive=False)` instead of the public `check`, because the public read became reflexive; the fence it gets is the same. The reflexive use of the same context is the read-time C5 evaluation, modelled by `GraphIndex/SelfRead.lean::GraphModel.checkRAux` (§1 rows) |
| `GraphIndex/Cascade.lean::affectedKeys` (**two branches**; own-key branch `:542-546`) | delta → dirty derived keys. ★ **The own-key branch dirties the PUBLIC key, since 4c-ii (2026-09-05)**: on a leaf-tagged, non-star delta it emits `(d.node.type, R, d.node.name)` where `R` comes from `GraphIndex/Leaf.lean::publicOfLeaf S d.node.type d.node.pred` — the leaf→public map, index-agnostic by construction — and emits NOTHING when that is `none` (an untainted family has no derived own-key, `GraphIndex/Leaf.lean::publicOfLeaf_untainted`). Before the flip the model had no leaf predicate to recover a public name from | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` — the `isinstance(fam, LeafFamily)` own-key branch (`:1416-1422`), which builds exactly `key = (o_type, fam.owner_relation, o_name)`, i.e. `fam.owner_relation` from the compiled `namespace` table IS `publicOfLeaf`'s Python twin (with its `raise InvariantViolation` on a wildcard-object delta) — and `::DeltaProcessor._fan_out`'s `edge.via == 'computed'` arm. **Models 2 of ~6 Python channels — see §7** |
| `GraphIndex/State.lean::Delta.leaf` | the outbox row's LeafFamily-vs-DerivedFamily provenance | in Python the family type `self.compiled.namespace.get((o_type, o_pred))` decides the branch inside `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` — there is no stored provenance column; the Lean tag is a modeling device for a collapsed state space |
| `GraphIndex/CascadeStrata.lean::GraphState.roundScope` over `GraphIndex/State.lean::Delta.scope` (`TK-349`, 2026-12-25): the subjects of the round's rows, closed backwards over the edges (`GraphIndex/CascadeStrata.lean::backClose`), or everyone | WHOM a dirty key is re-evaluated for | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` and `::DeltaProcessor._schedule`. **The model is coarser: one scope per ROUND, Python one per KEY** (§7.1). Its completeness is `GraphIndex/CascadeStrata.lean::scopeFor_roundScope`; the per-key join is a stale ALLOW in the model, `GraphIndex/ScopeWitness.lean::ScopeWitness.per_key_is_unsound` |
| `GraphIndex/CascadeStrata.lean::W3cJob.restrict` / `GraphIndex/ReconcileStarsComplete.lean::W3cJob` field `scope` / `GraphIndex/CascadeStrata.lean::GraphState.residueRowR` | a named pass: only the named subjects are answered, the row's other entries are kept | `src/zanzibar/graphindex/processor.py::DeltaProcessor._record_answers` for a named set |
| `GraphIndex/Cascade.lean::GraphState.frontierRows`, `GraphIndex/CascadeStrata.lean::GraphState.frontierRowsAbove` / `::GraphState.frontierMax` | per-round outbox read + cursor | `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade` (`src/zanzibar/graphindex/overlay.py::Overlay.hear` per round). The code's frontier is NOT the outbox: it is a set of the changes of the transaction not yet taken, kept in memory and fed as the flips are sent or heard (`src/zanzibar/graphindex/overlay.py::Overlay._feed` into `src/zanzibar/graphindex/unheard.py::Unheard.add`, taken out by `src/zanzibar/graphindex/unheard.py::drain`). It has the model's rows as a SET of (subject, object) pairs, without order, multiplicity or action, and may hold more (writes a savepoint rolled back). Since `TK-383` `hear` gives them a chunk at a time and `src/zanzibar/graphindex/processor.py::DeltaProcessor._keys_heard` merges the maps of the chunks, everyone winning over names: held by `tests/test_tk383_outbox_chunks.py`, not proved. The superset argument is in §8, 2026-12-30 |
| `GraphIndex/CascadeStrata.lean::runCascade2` (two rounds + quiescence check; reject branch) | the in-transaction cascade | `src/zanzibar/graphindex/processor.py::DeltaProcessor.run_cascade` (a thin wrapper that opens the write call, `_write_call`, and one perf cache, `::DeltaProcessor._stored_cache_scope` (R6-10); neither is part of the modeled algorithm, §7.1 the overlay entry) → `::DeltaProcessor._run_cascade` (`rounds = len(self.compiled.strata)`; leftover ⇒ `raise InvariantViolation`). On a normal return it also clears the `TK3` cascade-owed mark (`src/zanzibar/graphindex/cascade_mark.py::clear`): call discipline, reads and writes only `session.info`, not modelled (2026-10-22). `run_cascade` takes no watermark: it hears every change of the transaction not yet heard (`src/zanzibar/graphindex/unheard.py::drain`), and what it took inside a savepoint is given back at the next drain if that savepoint was rolled back (`src/zanzibar/graphindex/unheard.py::_give_back`), session bookkeeping of a failed run, which the model has not |
| **T5** `GraphIndex/CascadeStrata.lean::runCascade2_no_abort` / `::cascade2_drains` | — the abort is dead code at ≤2 strata. Since `TK132` (2026-10-14) both statements also take the leaf carry `GraphIndex/LeafRules.lean::LeafTtuTargetsUnderived` (§4 row: vacuous on `W4Fragment`, false on `D` / `D_nested` / `SlXt`) | `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade`'s leftover raise. **The Lean abort condition is STRICTLY WEAKER than Python's — see the `_bumped` entry in §7** |
| `GraphIndex/CascadeStrataAssemble.lean::enumJobs2R1` / `::enumJobs2R2` | per-round key enumeration off the state | `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade`'s per-round `::DeltaProcessor._map_deltas_to_keys` + the `stratum_of` sort |
| `GraphIndex/CascadeStrata.lean::cascadeKeysAbove` (**deduplicated 2026-09-05b**: `(… .flatMap (affectedKeys S σ)).eraseDups`) | the round's dirty-key SET — each key reconciled once per round | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`'s `keys: dict` accumulator, which coalesces the frontier rows per key (its `processed_objects: set` went 2026-12-24, `TK-349`: pass 2 visits each changed object once instead). Before the dedup a key dirtied by `k` rows was reconciled `k` times, compounding §7.2 item 6 — §7.2 item 5c. Membership bridge: `GraphIndex/CascadeStrata.lean::mem_cascadeKeys_iff_above` |
| `GraphIndex/CascadeStrataEnum.lean::storedDirectSubjects` (**star-filtered 2026-07-28**) | the Direct-arm audit candidates read from the FIXED store, wildcard subjects excluded | `src/zanzibar/graphindex/processor.py::_SetContext`, which lists only nodes with `n.wildcard == ''`. Lean already mirrored this in `GraphIndex/CascadeEnum.lean::leafConcretes` (`u.name != STAR`); `storedDirectSubjects` was the outlier until leg 1 of the E-chain arc. **Consumed by the operational E-chain since leg 2 (2026-08-04)** — `enumJobs2At` runs `enumJob2D`; see `history/echain-widening-plan-2026-07-28.md` |
| `GraphIndex/CascadeStrataEnum.lean::freshDirectCands` | the CANDIDATE-level presence diff: a stored Direct-arm subject enters `cands` only if it is not already one (∉ `enum2Base`, ∉ `GraphIndex/CascadeEnum.lean::edgeHolders`) | `src/zanzibar/graphindex/processor.py::_SetContext` lists its subjects in a dict keyed on the subject, so re-contributing one is a no-op. **Distinct from the EDGE-level presence diff** (`::DeltaProcessor._record_answers`'s `want` against the edge holders), which the model still does not mirror — §7.2 item 6. **Since 2026-09-05b subsumed at the set level** by the whole-list `.eraseDups` on `cands` (next row); kept because `GraphIndex/CascadeStrataEnum.lean::mem_enumJob2D_cands` / `GraphIndex/CascadeStrataEnum.lean::w3dJobCoverage_enumJob2D` are stated against it |
| `GraphIndex/CascadeStrataEnum.lean::enumJob2D` (run by `GraphIndex/CascadeStrataAssemble.lean::enumJobs2At` since leg 2; **`cands` deduplicated 2026-09-05b**, as is `GraphIndex/CascadeStrataEnum.lean::enumJob2`'s) | the Direct-arm-widened per-key audit enumeration, and the per-round job list that now runs it, each job cut down to the round's scope since 2026-12-25 | `src/zanzibar/graphindex/processor.py::_SetContext`'s list of subjects — one entry per subject, which `.eraseDups` on the whole `cands` list now mirrors (§7.2 item 5c). **Behaviourally identical to the pre-leg-2 `enumJob2` on the `ComputedOnly` scope** — `GraphIndex/CascadeStrataEnum.lean::enumJob2D_eq_enumJob2`, a theorem, which is why no graph-state golden moved when it landed |
| `GraphIndex/ReconcileCorrect.lean::DirectArmsConcrete` | **no Python counterpart — a declared PROOF-SIDE scope carry** | Python ADMITS what this excludes: `define approver: [user, user:*] but not banned` compiles (`src/zanzibar/schema/compiler.py::derive_schema_info` collects the wildcard shape regardless of the enclosing boolean), and oracle == set engine == real graph index over the full grid. It is a **vacuity** boundary for the widened fragment, not a restriction on the implementation — the full argument is in the declaration's own docstring |

### Rename ledger for §5 (what an auditor should grep for)

| previously cited | now |
|---|---|
| `processor.py` `reconcile` | `DeltaProcessor._reconcile` — the public `DeltaProcessor.reconcile` survives as a two-line `with self._residue_cache_scope(), self._stored_cache_scope():` wrapper (perf P3 + R6-10) |
| `processor.py` `reconcile_subject` | `DeltaProcessor._reconcile_subject` — likewise, `src/zanzibar/graphindex/processor.py::DeltaProcessor.reconcile_subject` is now the wrapper (write call and cache). **Since 2026-12-24 (`TK-349` step 2)** `_reconcile_subject` is a set of one: the body is `::DeltaProcessor._reconcile_subjects` + `::DeltaProcessor._record_answers`, shared with `_reconcile`. The Lean comments that cite `_reconcile_subject`'s bare-entity tail or userset branch mean `::DeltaProcessor._record_answers` |
| `DeltaProcessor._incoming_concretes`, `_leaf_concretes`, `_derived_leaf_neg_ids`, `_ttu_target_upos_nodes` (Lean comments still name them) | `src/zanzibar/graphindex/processor.py::_SetContext`, since 2026-12-24 (`TK-349` step 2). Their one-at-a-time bodies live on in `tests/one_at_a_time.py`, the reference of the differential tests |
| `processor.py` `run_cascade` | `DeltaProcessor._run_cascade` — `src/zanzibar/graphindex/processor.py::DeltaProcessor.run_cascade` is now the wrapper: the write call (`_write_call`) plus `::DeltaProcessor._stored_cache_scope` (perf R6-10, 2026-08-20) |
| `processor.py:135` `__init__` `subject_shapes` | `DeltaProcessor.__init__` (the whole ctor moved) |
| `processor.py:58-62` `leaf_stars` | `_EvalContext.leaf_stars` |
| `processor.py:989-1027` `_map_deltas_to_keys` | `DeltaProcessor._map_deltas_to_keys` (still that name; the range now spans other code) |
| `processor.py:316` `_keys_referencing` / `:684` `_gc_subject_node` | `src/zanzibar/graphindex/processor.py::DeltaProcessor._keys_referencing` / `::DeltaProcessor._gc_subject_node` — **and neither has ever had a Lean counterpart** (§8.1, 2026-07-26) |

**The same stale line numbers were copied into the Lean docstrings**
(`ReconcileStars.lean`, `ReconcileDiff.lean`, `GraphIndex/Cascade.lean::affectedKeys` cites
`processor.py:989-1027`/`:991-1011`/`:993`/`:604-605`, `FullScope.lean`,
`UsStarWrite.lean`), so cross-checking the two artifacts could not detect the
drift — they drifted together. Those docstrings are **not** corrected here (this
rebuild deliberately touches no `.lean` file); treat a Python line number
appearing in a Lean docstring as unmaintained, and use this file's symbol
anchors instead. Fixing them is a separate, Lean-owning task.

## 6. The operational closure and the driver (W4 + Phase 6 — `FullScope.lean`, `CascadeStrataAssemble.lean`, `Exec.lean`, `Equiv.lean`)

| Lean | models | Python |
|---|---|---|
| `GraphIndex/CascadeStrataAssemble.lean::ReachedByW3d2E` = **`ReachedBy`** | the write path as *admitted write + same-transaction cascade* | `src/zanzibar/store/apply.py::advance_index` → `src/zanzibar/graphindex/processor.py::DeltaProcessor.run_cascade`; `tests/test_matrix.py` `GraphBackend.apply`. **"interleaved" is true of ONE of Python's two schedules — see the row note below**. Since `TK3` (2026-10-22) the same-transaction-cascade premise is CHECKED at the root commit for `WildcardIndex` writes on a boolean schema: `src/zanzibar/graphindex/cascade_mark.py::note_write` arms, `::clear` pays (a payment inside a savepoint is re-armed if that savepoint rolls back), and a `before_commit` hook raises `::CascadeNotRun`. It shows a cascade was CALLED, not that it was right. Bounds: a processor-flagged write to a derived-public family is exempt whoever set the flag (I5's fence is `_assert_derived_exclusivity`); the census-pinned test waiver `::_cascade_check_waived`; writes through a bare `ReachabilityIndex` and commits on the raw Connection are not seen. Since `TK-357` (2026-12-26) a cascade or apply step that raised after changing something also refuses the commit until a rollback (`src/zanzibar/_interrupt.py::refusing_after_a_change`): session bookkeeping, not modelled; the model has no failed run. Nor does it model a `reconcile` outside a cascade: the dependents it leaves are kept until the transaction ends (`src/zanzibar/graphindex/cascade_mark.py::keep_bumps`) and every cascade checks them |
| `FullScope.lean::Drained` (`:96`, `cascadeKeys S σ = []`) | outbox fully drained at commit boundary. **The text is unchanged by the flip but the CLAIM is strictly stronger since 2026-09-05**: `GraphIndex/Cascade.lean::cascadeKeys` (`:561`) is `frontierRows.flatMap (affectedKeys S σ)`, and the write legs now materialise minted-leaf edges, so the frontier carries leaf-tagged deltas whose own-key branch resolves through `GraphIndex/Leaf.lean::publicOfLeaf`. Pre-flip there were no such rows to be dirty — "drained" ranged over a strictly smaller frontier | boolean spec §7.8 / I9 `src/zanzibar/graphindex/processor.py::DeltaProcessor.audit_fixpoint`. In the code "drained" is about the unheard set (`src/zanzibar/graphindex/unheard.py::drain`), not about rows of the outbox |
| `FullScope.lean::GraphAdmission` (`wf`/`nodup`/`strat`/`ttuDirect`/`matchDecl`/`ranked`/`objWild`/`usWild`/`storeValid`/`ttuNotLeaf`/`directRestrNotLeaf`/`computedRefsNotLeaf`/`noLeafSubjects`/`keysNonempty` — `storeValid` WIDENED to `StoreValidRulesD` by E-chain leg 5, 2026-08-05, mirroring `RuleSet.apply` routing a public-name write onto a derived def's Direct leaf family; `ttuNotLeaf`/`directRestrNotLeaf`/`computedRefsNotLeaf` are the three syntactic readings of Python's ONE dot-lock, added by 4c-ii steps 9 and 10. ★ **TWO fields added 2026-09-05 by 4c-ii (THE FLIP), obligations (D) and (E)** — `noLeafSubjects` (`GraphIndex/LeafRules.lean::NoLeafSubjects`: no rule of the FULL leaf-routed set `schemaRewritesL` mints a leaf-named SUBJECT predicate; NOT derivable from the three dot-lock fields, refuted in-kernel by `GraphIndex/CascadeStable.lean::admissionNameShape_does_not_give_noLeafSubjects`) and `keysNonempty` (a declared relation name is non-empty — the object half, `LeafNode`'s E3 residual guard pushed back to its source; `Core/Schema.lean::relNameOK` forbids only `'.'`, so `WF` cannot supply it). Both are consumed only through `FullScope.lean::GraphAdmission.leafScope`, which assembles `GraphIndex/LeafRules.lean::LeafScope` — so no headline assumes anything new) | what compile+write admission guarantees | see field docs; e.g. `ttuDirect` ↔ `src/zanzibar/schema/compiler.py::_validate_ttu_tuplesets`, `matchDecl` ↔ `src/zanzibar/schema/rules.py::RuleSet.apply`'s raise on a raw write matching no declared restriction, `objWild` ↔ `src/zanzibar/schema/compiler.py::_reject_object_wildcard_scope`; ★ **`usWild` added 2026-09-13e (`TK68`) — the SUBJECT-wildcard twin of `objWild`, and a fidelity gap closed rather than a new assumption:** `UnsupportedByGraphIndex` survives for exactly TWO scope rejections, `objWild` mirrored the first and NOTHING mirrored the second, so the Lean admission predicate was strictly WEAKER than the shipped compiler and admitted schemas `compile_ruleset` refuses. `usWild` forbids a derived key from being a subject-wildcard *userset* shape (i.e. from carrying an in-bridge), mirroring BOTH disjuncts of `GraphIndex/UsStarWrite.lean::Schema.isSubjectWildcardUserset`: a literal `[T:*#p]` restriction over a derived `(T,p)` ↔ `src/zanzibar/schema/boolean.py::_build_plan_tree` (`:1881-1886`), and a star-tupleset TTU through-shape landing on a derived target ↔ `src/zanzibar/schema/compiler.py::_reject_object_wildcard_scope` (`:1484-1492`). Neither rejection can be dodged by an untainted container: `src/zanzibar/schema/boolean.py::_mentions` (`:1677-1678`) counts a userset restriction as a reference so `::compute_taint` taints the container, and an untainted TTU onto a derived predicate name is refused one check earlier by `src/zanzibar/schema/compiler.py::_validate_ttu_tuplesets` (`:1132-1145`). ★ **2026-10-08 (`TK126`): that check is now keyed on `(type, relation)`, not the predicate NAME** -- a TTU is refused only if a type its tupleset admits carries the target as a derived relation, which a checked parse cannot produce (`src/zanzibar/schema/boolean.py::compute_taint` taints such a container through the same member types). A target merely derived on some OTHER type is served. The argument above is unaffected: a container that can reach a derived target is tainted. Stated as `∀ k ∈ taintedKeys S` — a quantifier over a computed LIST, exactly `objWild`'s shape — so all SEVEN `GraphAdmission` construction sites discharge it `by decide`; `FullScope.lean::GraphAdmission.noBridgedDerived` turns it into the ∀-over-strings carry `GraphIndex/UsStarWrite.lean::NoBridgedDerived` that consumers want. **It is a NARROWING, machine-checked twice and not asserted:** `FullScope.lean::W4Witness.sxUsWild_other_admission_fields_hold` shows every other decidable field still holds where `usWild` fails, and — the sharp half, because `W4Fragment.wsBare` makes the literal disjunct identically false on the whole W4 fragment — `FullScope.lean::W4Witness.sxThruDerived_wsBare_holds_but_usWild_fails` shows `wsBare` HOLDING and `usWild` failing anyway through the purely schematic through-shape disjunct, which neither `wsBare` nor the store-indexed `ttuStarFree` constrains; `ttuNotLeaf`/`directRestrNotLeaf`/`computedRefsNotLeaf` ↔ `src/zanzibar/schema/parser.py::_validate_ast_references`'s `'.' in name and name != '...'` dot-lock, read at a TTU arm's target, a `Direct` restriction's predicate, and a `computed` operand respectively. **The two new fields are Python-enforced too, and that is what makes them scope claims rather than assumptions:** `noLeafSubjects` ↔ the same `::_validate_ast_references` walk — `src/zanzibar/schema/parser.py::_validate_ast_references.check_name` applied by the same function's `isinstance(e, TTU)` branch to BOTH `target_rel` and `tupleset_rel`, so no arm, untainted layer or leaf layer, can compile a dotted TTU target; `keysNonempty` ↔ **the parse-time empty-name lock in `src/zanzibar/schema/parser.py::parse_schema_ast` (the `if not relation_name` raise beside the `'.'` lock) and, independently, in `tests/oracle.py::parse_schema_ast` — both added 2026-09-06 (`TK55`), pinned by `tests/test_reg_empty_relation_name.py`. ⚠ This cell used to say the identifier charset (`_IDENTIFIER_RE`) rejected `""` "at parse time"; that was FALSE — `validate_write_identifiers` fires on the WRITE path only, both parsers accepted `define : [user]`, and a computed reference to the empty name (`define : viewer`) was reachable through a valid write on `viewer`, where the set engine answered `check=True` and the graph answered `False` (untainted) or refused the write in `DeltaProcessor._write_derived` (boolean). The write-path charset is still the ONLY guard for every OTHER out-of-charset declared name (`*`, inner whitespace, `#`, non-ASCII, >256 chars): those still parse and compile, and the graph refuses the write on the referencing relation while the set engine accepts it (probe 2026-09-06, `ParityEngine` raises `accept/reject disagreement`). ★ **CORRECTED 2026-10-03e (`P23`): that last sentence is no longer true.** Both parsers now refuse every declared type or relation name outside the write charset at parse time (`src/zanzibar/schema/parser.py::_validate_declared_name`, independent twin `tests/oracle.py::_validate_declared_name`; the JSON front end too), pinned by `tests/test_p23_parser_refusal_parity.py`. No Lean field was added: `Core/Schema.lean::relNameOK` still forbids only `'.'`, so the charset is a Python-side narrowing of the admitted inputs, not a model assumption** |
| `FullScope.lean::W4Fragment` (`computedOrDirect`/`directArmsBare`/`directArmsConcrete`/`computedOnlyOperands`/`noUnionDirects`/`twoStrata`/`wsBare`/`bareStar`/`ttuStarFree`/`term` — **TEN** fields since E-chain leg 5, 2026-08-05, split `computedOnly` into the first five; `rootB` was deleted 2026-07-17). (Until `P5`, 2026-09-23, T2a `graph_reached_inv` alone also took a `W4NarrowT2a` bundle — schema-wide `ComputedOnly` + narrow `StoreValidRules`; DELETED, so all graph-index headline theorems now take exactly this bundle + `GraphAdmission`: `docs/p5-negedgefree-under-leaf-routing-2026-09-23.md`) | — the HONEST carries: restrictions Python does NOT impose | `history/ROADMAP.md` "W4 — honest gaps" |
| `GraphIndex/TtuDriver.lean::graphRunT` / `GraphIndex/TtuDriver.lean::graphRunOpsT` / `GraphIndex/TtuDriver.lean::drainedBT` + `GraphIndex/TtuDriver.lean::graphRunT_check_eq_semR` / `GraphIndex/TtuDriver.lean::graphRunOpsT_check_eq_semR` / `GraphIndex/TtuDriver.lean::graphModeAnswersRT_eq_semR` (`TK-149`, 2026-12-11) | **the driver `Cli.lean`'s graph and graph-state modes run since 2026-12-11.** A parallel chain to `GraphIndex/Exec.lean::graphRun` whose cascade enumerates `.ttu` members of derived defs (`GraphIndex/TtuDriver.lean::enumJob2DT`, `GraphIndex/TtuDriver.lean::ttuCands`) and schedules their keys (`GraphIndex/TtuDriver.lean::affectedKeysT`, `GraphIndex/TtuDriver.lean::ttuKeysOf`), each for the round's scope, or for everyone when one of its parent tuples changed (`GraphIndex/TtuDriver.lean::scopeOfT`, `GraphIndex/TtuDriver.lean::tuplesetRow`). PROVED equal to the `Exec.lean` driver on every schema whose derived defs are `ComputedOrDirect` (`GraphIndex/TtuDriver.lean::graphRunAuxT_eq`, `GraphIndex/TtuDriver.lean::graphRunOpsAuxT_eq`, `GraphIndex/TtuDriver.lean::drainedBT_eq`), so the capstones are the TK144 ones transported, under the same premises; the two rows below still describe the proved chain. Off that shape: conformance-tested only (§7.7) | `src/zanzibar/graphindex/processor.py::_SetContext` / `src/zanzibar/graphindex/processor.py::DeltaProcessor._from_chain_keys` (candidates) and `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` / `src/zanzibar/graphindex/processor.py::DeltaProcessor._fan_out` (scheduling); driven by `formal/conformance/test_conformance_tk149_ttu_derived.py` |
| `GraphIndex/SelfRead.lean::graphModeAnswersR` / `::graphModeAnswersR_eq_semR` / `::graphRun_check_eq_semR` / `::graphRunOps_check_eq_semR` (TK144) | **the driver's read since 2026-10-17**: `Cli.lean`'s graph mode prints `graphModeAnswersR` (the reflexive PUBLIC read), and spec mode prints `semR`. The capstones name that read, so "every printed verdict is `semR`" names the function called; `graphModeAnswersR` is statement-pinned for the reason `graphModeAnswers` is | as the row below; the Python graph index's public read is the reflexive `src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` |
| `GraphIndex/Exec.lean::graphRun` + `::graphRun_reached` / `::graphRun_check_eq_sem` + `::graphModeAnswers` / `::graphModeAnswers_eq_sem` | the conformance driver IS the chain (theorem, not analogy). **Since 2026-08-28c the driver's read is the PUBLIC one**: `Cli.lean` prints `graphModeAnswers`, whose body is `GraphModel.checkPublic`, and the capstones are stated over that same read — so "every printed verdict is `sem`" names the function actually called. `graphModeAnswers` is statement-pinned for exactly that reason (its sabotage: reverting the read left all 495 conformance tests green) | driven against `WildcardIndex` by `test_conformance_graph.py` (verdicts) and `test_conformance_state.py` (final state, zcli mode `"graph-state"`; the dump code in `Cli.lean` is driver-level, its projections documented in the mode header + `formal/conformance/extractor.py`). **Read correspondence:** `checkPublic` ↔ `src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` (the fenced public entry, `BL-2`), NOT `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_internal` — which is what `GraphModel.check` models. ⚠ **Corrected 2026-10-17 (TK144): `Cli.lean` now prints `graphModeAnswersR`, not `graphModeAnswers`** (the row above). The live read correspondence is `checkPublicR` ↔ `WildcardIndex.check`; `checkPublic` / `graphModeAnswers` are the non-reflexive base that `graphModeAnswersR_eq_semR` is proved from |
| `GraphIndex/Exec.lean::GraphOp` + `::graphRunOps` + `::removeGateB` + `::graphRunOps_reached` / `::graphRunOps_store` / `::graphRunOps_check_eq_sem` | the op-stream driver over the chain, add/remove **interleaved per op** | zcli graph/graph-state modes take an optional `"ops"` stream (absent ⇒ the legacy add-only `graphRun`, byte-identical; spec mode rejects `"ops"` with **rc 5**, `test_cli_mode.py`); driven against the real graph index by `test_conformance_remove_graph.py` (ANSWER level, differential vs oracle on the erased store) |
| `Equiv.lean::backend_equivalence_direct` … `::backend_equivalence_w3d2` (+ `exclusion_effective_*`, `no_ghost_grant_*`), and the unsuffixed `FullScope.lean::backend_equivalence` | **the entire "the two backends agree" claim — T3/T6. This file listed NEITHER until 2026-07-26** | pinned empirically by the 4-way validation matrix (`tests/test_matrix.py`) and the ParityEngine (`tests/parity.py`); on the Lean-facing side by every gate that compares `sem` against both backends. `Equiv.lean` is a per-stage LADDER kept deliberately (each rung is separately axiom-audited, so removing one changes the gate's report count); the CURRENT claim is the `FullScope.lean` pair. **⚠ The two are stated over DIFFERENT reads since 2026-08-28c** — the unsuffixed `FullScope.lean` trio is over the PUBLIC `GraphModel.checkPublic`, the ladder stays over the unfenced `GraphModel.check`. That is deliberate, not drift: each rung is a historical record of what was proved at its stage over the internal layer (this file's own header: "each rung kept exactly as proved at its stage"), and the internal layer is what `check` models |

**The `ReachedByW3d2E` row, stated honestly (rewritten 2026-07-26, `ZT-P4-2c`).**
The previous revision described this as "the synchronous v1 write path: admitted
write + same-txn cascade, **interleaved**". Python has **two schedules**, and the
proof covers only the first:

* **Interleaved (sync, `Store(sync=True)` — the default).**
  `src/zanzibar/store/_store.py` inlines the apply step into every write, so
  `src/zanzibar/store/apply.py::advance_index` receives a one-row `rows_hint`: one
  op, then one cascade. **This is the modeled schedule.**
* **Batched (async, `Store(sync=False)` → `src/zanzibar/store/_store.py::Store.catch_up`,
  and `build_index`).** `advance_index` runs `for row in rows: _apply_row(...)`
  over the **whole batch** and only THEN calls `proc.run_cascade()` — one
  cascade for N log rows. A `remove` at batch position 2 therefore executes
  against a state that is **provably NOT drained** (rows 0–1's outbox deltas are
  still above the watermark, unreconciled).

`GraphIndex/Exec.lean::removeGateB` gates the remove constructor on, among other things,
`cascadeKeys S σ = []` — i.e. **a drained prior state** — which is exactly what
the batched schedule does not provide. So: **the proved execution schedule is
not the one production runs under the async/bulk paths**, and
`GraphIndex/Exec.lean::graphRunOps` drives only the interleaved schedule.

**Do not overstate this.** It is a **model-scope gap, not a known bug.** Python's
cascade is written to consume a whole batch's frontier in one run
(`_run_cascade` takes every change of the transaction not yet heard
and loops `len(strata)` rounds), and
the batched path is netted empirically by `tests/test_connectedstore*.py` and the
hypothesis add/remove-restoration campaign. What is missing is a *proof* for that
schedule: nothing in the Lean tree quantifies over "apply N ops, then one
cascade". Widening `ReachedByW3d2E` (or adding a batched constructor) is the
honest fix; until then this row's "interleaved" is a scope statement, not a
description of every deployment.

**Related §7 correction:** §7's "Scoped removes" bullet claimed the remove scope
is *"exactly Python's behavior (`TupleSource.remove` rejects a not-present
tuple)"*. That justifies the `t ∈ T` conjunct only. `removeGateB`'s **other**
conjunct, `cascadeKeys = []` (drained-ness), has **no** counterpart in
`TupleSource.remove` — tuple PRESENCE and DRAINED-NESS are different properties.
The bullet is corrected in place below.

## 7. Known intentional divergences (model ≠ code, by design)

### 7.1 Cascade-model gaps (three added 2026-07-26 — they were previously undeclared)

* **NEW 2026-12-25 (`TK-349` step 3) - Python works out a whole write call in memory and sends its
  rows once; the model has one state and no database.** `src/zanzibar/graphindex/overlay.py::Overlay` holds the rows a call
  has read and changed; the pairs it writes through `src/zanzibar/graphindex/pairwrites.py::SetWrites`. Every read of the write (`src/zanzibar/graphindex/core.py::ReachabilityIndex._write_call`,
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_internal`,
  `src/zanzibar/graphindex/processor.py::_SetContext`, the cascade's frontier) asks it first and the database only for
  what it does not know; `src/zanzibar/graphindex/overlay.py::Overlay.send` writes what is left at the end. The model's
  `GraphState` is that joined view, so no Lean definition describes code that is gone: the sums of T4,
  the order residue-then-edges, the rounds and the frontier are the same, in the same order (READ).
  What has NO model, and is argued in the docstrings and held by tests only:
  (1) that the joined view equals the state the same steps would have written: memory first,
  `src/zanzibar/graphindex/overlay.py::Overlay._add`, and rows of a node or an object that is gone are left out of what is
  read; (2) that the end of the call, `src/zanzibar/graphindex/overlay.py::Overlay.send`, writes that state: an edge counted
  up and down to nothing is never written, one that went and came back gets a new row for its old one
  (`src/zanzibar/graphindex/overlay.py::Overlay._set`), an outbox row is written, in order, so a consumer
  sees the same rows as before; (3) that a reader outside the call never meets an open one
  (`src/zanzibar/graphindex/overlay.py::_before_statement`, `::_before_commit`), and that a call cut off half way is
  dropped and its commit refused; (4) the sending in between when `src/zanzibar/graphindex/overlay.py::PAIRS_IN_MEMORY`
  pairs wait. The processor also NAMES what an evaluation will read before it starts
  (`src/zanzibar/graphindex/processor.py::DeltaProcessor._declare`), and a read that was not named raises
  `src/zanzibar/graphindex/overlay.py::UndeclaredRead` (`src/zanzibar/graphindex/overlay.py::Overlay.closed`): the model's evaluation
  reads the whole state, so it has no such refusal, and a refusal only ever aborts a write.
  Nets: `tests/test_tk349_overlay.py` (worlds, routes, three bounds, rows and outbox rows, one
  sabotage per rule), `tests/test_tk349_small_bound.py`, the matrix, the hypothesis campaign and
  `formal/conformance/`.

* **REWRITTEN 2026-12-25 (`TK-349`) - both Lean drivers now reconcile SCOPES, as Python has since
  2026-12-24; the model's scope is coarser.** A job re-evaluates the round's changed subjects and
  keeps everyone else's edge and residue entry. **Proved, inside `GraphAdmission` + `W4Fragment`:**
  the headline chain runs on the scoped cascade with its statements unchanged. The scope holds
  everyone a leg could have moved (`GraphIndex/CascadeStrata.lean::scopeFor_roundScope`), a leg changes nothing for anyone else
  (`GraphIndex/CascadeScopeLegs.lean::ChgLogged.offEq`), and everyone a round leaves out is already
  right (`GraphIndex/CascadeScopeLegs.lean::OffScopeOK`, carried along the chain by
  `GraphIndex/CascadeStrataAssemble.lean::reachedByW3d2E_toC_offScope_d`).
  **The exact remaining gap.** (1) The proof is about ONE scope per round: the back-closure, over the
  round's start state, of the subjects of all its rows. Python's
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` joins the names of one OBJECT's rows and
  `::DeltaProcessor._fan_out` hands them on per KEY. Python's smaller scope is argued and fuzzed, not
  proved: it rests on the closure writing one row per flipped pair while it changes, and the model has
  no such rows. Rebuilding the pairs from the state AFTER a write makes the per-key join a stale ALLOW
  (`GraphIndex/ScopeWitness.lean::ScopeWitness.per_key_is_unsound`, a store inside the fragment,
  `GraphIndex/ScopeWitness.lean::ScopeWitness.trap_in_fragment`). (2) A model job hands on its whole
  scope; `src/zanzibar/graphindex/processor.py::DeltaProcessor._bump` names only those whose answer changed. (3) The two sides
  choose EVERYONE by different rules; the table below lists every one. (4) No model at all: the `userset` grant arm, the residue bump, the subject-GC
  rescan, the dead-node barrier
  (`src/zanzibar/graphindex/processor.py::DeltaProcessor._residue_records_dead_id`), star tupleset parents, recursive components.
  (5) Outside the fragment (a derived def with a from-clause) the scoped driver of
  `GraphIndex/TtuDriver.lean::graphRunT` is only compared with Python, §7.7.
  Nets for the Python scope: `tests/test_tk349_named_scopes.py`, `tests/test_tk349_scope_fuzz.py`,
  and the settle pass, which stays whole-object.
  **Who says EVERYONE, complete (READ on both sides, 2026-12-25).** Python widens ONE key, the
  model the whole ROUND, except in the tupleset row. Every widening is sound; what can go wrong is
  a Python rule with no counterpart, where the model does not show why Python needs it.

  | Python | the model |
  |---|---|
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._nameable`: the row's subject is a star | same trigger: a star in the round's closure (`GraphIndex/CascadeStrata.lean::GraphState.roundScope`); wider, since a star that only REACHES a changed subject also counts |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._nameable`: the subject is a userset whose node is gone | none: the model never deletes a node |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`: a stored userset on a `userset-storage` leaf | no rule of its own: the userset is one more member of the closure. Outside the fragment (`W4Fragment.directArmsBare`) |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`: a tupleset feeder (a parent came or went) | same rule, same key: `GraphIndex/TtuDriver.lean::tuplesetRow`. In the T driver only; inside the fragment no derived def has a from-clause |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`: a target feeder reached through a STAR parent | none: star tupleset parents are not modelled |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`, arm A: residues that hold a deleted subject's id | none: no node ids, no node deletion |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._bump`: the residue write changed the stars | covered from the other side: a scoped job leaves the stars standing (`GraphIndex/CascadeStrata.lean::GraphState.residueRowR`), so only an unscoped job can move them, and its own row is unscoped |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._bump`: a changed id has no node | none: no node ids |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subjects`, the dead-node barrier: a named subject lost its node and the residue holds a dead id | none: no node ids, no node deletion |
  | `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade`: the settle pass re-runs every leftover key whole-object | none (`TK73` entry below) |
  | recursive components are solved whole-object, a depth level at a time | none (`TK-312` entry below) |
  | no such rule | an unscoped row (written by an unscoped job) widens the next round |
  | no such rule | the closedness check in `GraphIndex/CascadeStrata.lean::GraphState.roundScope` fails |

  **Multiplicity moved with it.** A job adds one copy of a derived edge per re-evaluation of its
  subject (§7.2 item 6), and unchanged subjects are no longer re-evaluated, so on every ledger
  corpus the model now holds ONE copy, as Python does (RUN 2026-12-25: 22 rows, all 1).
  The golden of
  `formal/conformance/test_conformance_state.py::test_derived_arm_multiplicity_ledger` was
  regenerated for it the same day; its old floor on stacked rows is replaced by a control store
  (`formal/conformance/test_conformance_state.py::test_edge_counts_channel_is_not_clamped`).

* **NEW 2026-12-26 (`TK-349` part B) - one evaluation serves many keys.**
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade` hands the keys of one
  stratum of a round together to `src/zanzibar/graphindex/blocks.py::evaluate`, which reads them
  in pieces, decides every key of a piece from that one snapshot by set algebra over the compiled
  plan (per person the set of objects, or per object the set of people), and then writes: every
  record, every new edge, every edge that goes, the unused nodes. The model's jobs run one after
  another in `GraphIndex/CascadeStrata.lean::runCascade2`; keys of one stratum read no answer of
  each other, so what is decided and stored per key is the modelled pass, and **no Lean
  definition changes**. Argued, and netted by `tests/test_tk349_blocks.py` and
  `tests/test_tk349_set_evaluation.py` (rows and outbox equal to one object at a time); not
  proved. Four things differ from a run of single passes: a node is collected after all keys of
  the piece, not after its key; so the dead-node barrier can fire only across pieces; the
  order of outbox rows within a stratum differs (their multiset does not); and all additions of a
  piece are written before its removals, so at the path-count bound
  (`src/zanzibar/graphindex/core.py::MAX_PATH_COUNT`) a move that single passes accept can be
  refused with `PathCountExceeded`, depending on where the pieces are cut (pinned by
  `tests/test_tk349_blocks.py::test_a_move_at_the_path_bound_is_refused_when_one_piece_holds_both`).
  The model has no path bound.
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile` and
  `::DeltaProcessor._reconcile_subjects`, to which the rows of §5 point, still run for the settle
  pass, the data cycles of a recursive component, the `fixpoint` tier, `audit_fixpoint` (every
  key) and `backfill` (every key of a relation that is not recursive). Since `TK-383` the other
  keys of a recursive component go through the blocks too, in a cascade and in `backfill`, the
  keys of one depth level at once, each whole-object (the `TK-312` entry below).

* **NEW 2026-12-24 (`TK-349` step 2) - Python reads everything one object needs for all its
  subjects first, then evaluates them.** `src/zanzibar/graphindex/processor.py::_SetContext` reads
  the operands' nodes, residues and closure rows once; the plan's own `check_fn` / `stars_fn` then
  run over it per subject, exactly as the model runs `checkFnR` per candidate. So `and` / `or` /
  `but not`, the pass order (residue, then edges) and the recorded state are the modelled ones and
  no Lean definition changes. Two things differ from the model's fold. (1) All answers are taken
  BEFORE the first write of the pass; the model's fold and the earlier Python re-read between
  subjects. Inside the proved fragment no plan reads its own object's relation, so this is the
  same; in a recursive component it is the ordinary simultaneous step of a monotone iteration.
  (2) The list of subjects is minimal: a subject absent from it has the star's answer at every
  leaf. Both are argued, not proved. The nets are `tests/test_tk349_set_evaluation.py` (state,
  outbox rows and changed flags against `tests/one_at_a_time.py`; every live key subject by
  subject against `src/zanzibar/graphindex/processor.py::_EvalContext`) and `formal/conformance/`.

* **NEW 2026-12-25 (`TK-349` step 3a) - Python writes the derived edges one object gains, then
  those it loses, each as ONE batch; the model writes one edge after the other.**
  `src/zanzibar/graphindex/core.py::ReachabilityIndex._change_edges_from_unreached` (entered from
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._write_derived_people`, also by the over-delete of a recursive
  component) takes only subjects without an ancestor. For such a subject the T4 product
  `phat a u * phat v b` has no `a` but the subject itself, so an edge changes its own rows on the
  object and on what the object reaches, two edges never touch one row, and the fold over the edges
  is their sum in any order: the final counts are the closed form's. Refusals are asked before the
  first write of a piece and keep the one-edge bounds (the fan-out cap is per EDGE, not on the sum).
  This independence of the edges is argued, NOT proved: no Lean definition changes, and none states
  it. Nets: `tests/test_tk349_edge_batches.py` (rows, outbox rows and refusals against one edge at a
  time) and `formal/conformance/`. The order of the outbox rows is modelled nowhere as part of the
  state; it differs from before only in a pass that both adds and removes.

* **NEW 2026-12-08 (`TK-312`, `DEC-25`) - positive recursion through derived relations has no Lean model.** `src/zanzibar/schema/boolean.py::_stratify` now accepts a strongly connected component of derived relations whose internal edges are all positive (it refuses an SCC with a `but not` edge, behind `src/zanzibar/schema/parser.py::_validate_stratified_negation`), and `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade` solves each such SCC as a least fixpoint after its lower strata drain (since 2026-12-25, `TK-349`: its keys are taken inputs first and evaluated in place, only below keys that changed, and only a DATA cycle is cleared and derived again; until then the whole downstream region was. Since 2026-12-28, `TK-383`, the keys of one DEPTH LEVEL that do not read themselves are evaluated together by `src/zanzibar/graphindex/blocks.py::evaluate`, which reports the keys whose stored answer changed (`src/zanzibar/graphindex/processor.py::DeltaProcessor._scc_levels`); a data cycle is still solved key by key. `tests/test_tk383_levels.py` holds rows and outbox equal to the solve one key at a time, `tests/one_at_a_time.py::per_key_solve_scc`). That order is argued in the docstring of `_solve_scc` and held by `tests/test_tk349_ordered_solve.py` (rows of the old solve, the oracle, seven sabotages), not proved. Lean's `Spec/Stratify.lean::stratify_*` (T0b, "stratification = no derived cycle") therefore describes a STRICTER compiler than the shipped one on recursive schemas, and `GraphIndex/CascadeStrata.lean::runCascade2` has no SCC branch. Nothing proved becomes false: the shape stays outside the proved fragment through `W4Fragment.computedOrDirect` (a derived relation with a from-clause, the TTU loop) or `W4Fragment.directArmsBare` (a derived `[T#p]` userset arm, the userset loop), NOT through `twoStrata` (measured 2026-12-09: `twoStrata` holds on a positive TTU loop and on a userset loop, because `src/zanzibar/schema/reports.py::w4_fragment_report`'s `'twoStrata'` counts only computed refs and not TTU targets; a loop of computed refs alone is refused at parse time by ASK-1; pinned by the `strat` row of `formal/conformance/test_graphadmission_scope_pin.py::GRAPHADMISSION_SCOPE`), and for every in-fragment schema `_run_cascade` runs the unchanged one-pass wave (the park loop is empty). `formal/conformance/test_conformance_fragment.py` keeps `w4_fragment_report` and the Lean `W4Fragment` decider agreeing the shape is out. `src/zanzibar/graphindex/processor.py::DeltaProcessor.audit_fixpoint` additionally compares a recursive SCC against a from-scratch solve (a self-supporting cycle is a reconcile-fixpoint, so I9 alone cannot see it); that has no Lean counterpart. That solve takes one part at a time and `reconcile` for each key, with no depth level and no block, so it judges what the blocks wrote (`TK-383`; `tests/test_tk383_levels.py::test_the_audit_sees_what_the_blocks_wrote_wrong`). `src/zanzibar/graphindex/processor.py::DeltaProcessor.backfill` solves each recursive SCC as a cascade does, blocks included, and `src/zanzibar/store/build.py::_materialise` takes the non-bulk constructor for a schema with a recursive SCC even when `bulk=True` (`BuildReport.constructor` says `'incremental'`), because the bulk backfill has no fixpoint. Modelling the SCC fixpoint is the XL leg: a SOMEDAY note on `TK-258` (whose `twoStrata` cap this is), not part of TK-312. The new processor methods (`_solve_scc`, `_solve_cycle`, `_clear_derived_key`, `_scc_dependents`, `_scc_inputs`) are named here in prose only; the plan is `docs/tk312-scc-fixpoint-plan-2026-12-08.md`.

* **★ NEW 2026-09-17 (`TK73`) — reconcile-time node GC is a THIRD dirty-key source
  with no model, and the Python's terminal quiescence check no longer has
  `runCascade2`'s shape.** A reconcile's step (5) may collect a recorded-subject
  node (`src/zanzibar/graphindex/processor.py::DeltaProcessor._gc_subject_node`). That demotes the node, which lets
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._maybe_remove_bridges` strip the star
  in-bridge, and the ref-counted closure contraction **emits outbox rows** — after
  the round's frontier snapshot, and on the last budgeted round nothing drains
  them. The rows are honest *balanced retractions* (an external
  `src/zanzibar/graphindex/outbox.py::drain_deltas` replica must see them) but membership-
  **neutral**, so the derived key they map back to is already at its fixpoint.
  The old check tested a syntactic proxy ("no outbox row above the final frontier
  maps to a derived key") for the semantic property it wants ("no derived key is
  stale"), and late GC emission pulls the two apart — a live `InvariantViolation`
  on a legal schema. `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade` now ends
  in a bounded **settle-and-assert**: reconcile each leftover key once and raise
  iff that reconcile was **not** a fixpoint (the I9 property), recording the
  verdict on `src/zanzibar/graphindex/processor.py::DeltaProcessor`'s `self._settle`
  (`src/zanzibar/graphindex/processor.py::SettlePass`) — an instance attribute, so it is named
  in prose rather than anchored, exactly as `self._bumped` is below.
  **On the Lean side this path does not exist at all.**
  `GraphIndex/CascadeStrata.lean::W3cJob.applyLoggedR` is `(j.applyDR S T σ).pushDelta
  (objNode ⟨j.dt, j.on⟩ j.R) j.R` — the modelled reconcile emits exactly ONE
  coalesced row at its OWN derived key, with no GC and no bridge-strip step. So
  `cascade2_drains` / `runCascade2_no_abort` are **not** falsified by the witness:
  §8.1 already declares "Node GC + flag lifecycle AS AN ALGORITHM" an unmodeled
  region, naming these same symbols, and `ZT-P0-1` and `BL-1` are two prior bugs
  found inside it. `TK73` is the third. ⚠ What IS new is that the Python's terminal
  check is now a *semantic* assertion where `runCascade2`'s is structural — the
  round budget `len(self.compiled.strata)` is unchanged, deliberately (a
  `rounds + 1` budget makes the witness green **and silently repairs genuine
  staleness**, measured). Full record, including the sabotage that chose between
  them: [`docs/tk73-cascade-quiesce-gc-2026-09-17.md`](../docs/tk73-cascade-quiesce-gc-2026-09-17.md).

* **★ NEW — the `_bumped` residue-version channel is a SECOND dirty-key source
  with no model (`ZT-P4-3a`).** `src/zanzibar/graphindex/processor.py::DeltaProcessor` carries
  `self._bumped`, appended by **`::DeltaProcessor._store_residue`** on every
  residue upsert/delete that a dependent relation can read (through `::DeltaProcessor._bump`,
  which names the subjects since 2026-12-24), fanned out per round in
  `::DeltaProcessor._fan_out_bumped` (note this uses **`_fan_out`'s full via-set**,
  not just `'computed'`), and **folded into the post-loop quiescence check**
  before the `leftover` raise. It emits **no outbox rows at all**. On the Lean
  side, `GraphIndex/Cascade.lean::cascadeKeys` derives every key from `σ.frontierRows`
  (outbox rows above the watermark) and `GraphIndex/State.lean::Residue` has **no `version`
  field** — grep for `bumped` or `.version` across `lean/ZanzibarProofs/` returns
  **zero hits**.
  **The consequence, stated plainly: T5 (`runCascade2_no_abort` /
  `cascade2_drains`, "the abort is dead code at ≤2 strata") is a claim about a
  WEAKER abort condition than the one Python ships.** `runCascade2`'s reject
  branch fires iff `(frontierRowsAbove …).all (affectedKeys … = [])`; Python's
  fires iff *that* is empty **AND** the pending `_bumped` fan-out is empty. A
  version bump that dirties a key with no corresponding outbox row is invisible
  to the theorem and would abort the real transaction. T5 therefore does not
  entail "Python's abort is dead code".
  Since `TK-357` the channel also has a second source: bumps made OUTSIDE a cascade (a
  `reconcile` or `audit_fixpoint` by hand) are kept in `session.info` until the root
  transaction ends (`src/zanzibar/graphindex/cascade_mark.py::keep_bumps`) and merged into
  `_bumped` when `run_cascade` starts. Unmodelled too; it only adds keys.
  ⚠ **A pending perf lead would promote this section's other gap to the cascade's
  default path** (added 2026-09-10, `TK50`).
  `docs/perf-round6-audit-2026-08.md` records **A10** as the only one of its
  sixteen leads filed `algorithm change: yes`, and records that the cheap path
  A10 would route computed dependents onto —
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subject`, the §7 entry below
  with no Lean counterpart — means A10 does not update a modelled rule but makes
  an already-logged modelling gap the default. The pointer is one-way: **no file
  under `formal/` names A10.** Sequence A10 against any attempt to model this
  section, or the model gets written against a path A10 would replace.
* **★ CORRECTED — `affectedKeys` models 2 of ~6 delta→key channels
  (`ZT-P4-3b`).** The 2026-07-20c bullet below said `affectedKeys` *"now carries
  **BOTH** Python branches"*, which an auditor would take at face value. It
  carries both branches **of the two channels it models**. Reading
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` +
  `::DeltaProcessor._fan_out` today, the
  full channel list is:
  1. LeafFamily **own-key** (modeled), 2. `_fan_out` **`via='computed'`**
  (modeled), 3. the **subject-GC residue scan** (`{r.subject_node_id for r in
  rows}` → `::DeltaProcessor._keys_referencing` → everyone), 4. **tupleset-ttu dependents**
  of a LeafFamily object (REMOVED by `TK107`, 2026-10-05, see below), 5.
  **`compiled.tupleset_feeders`**, 6. **`compiled.target_feeders`** (its `'ttu'` arm),
  plus `_fan_out`'s own `'ttu'` / `'userset'` arms.
  ⚠ 2026-12-24: this count is about `affectedKeys` alone. The driver the command-line tool runs
  models two more, the tupleset feeder and the target feeder with the `'ttu'` arm
  (`GraphIndex/TtuDriver.lean::ttuKeysOf`, §7.7), proved inside the fragment (where they are
  empty) and tested outside. Unmodelled by both: the subject-GC rescan, the `'userset'` arm, the
  residue bumps, star tupleset parents and recursive components.
  ⚠ 2026-10-05 (`TK107`): every `'tupleset-ttu'` arm is gone, channel 4 with them, and so
  is the `target_feeders` arm that walked `_stored_parent_objects_of_entity`. They served
  `PDerivedTuplesetTTU` (a TTU over a TAINTED tupleset), which `TK106` made unreachable from
  a checked parse and `TK107` deleted; `src/zanzibar/schema/compiler.py::_validate_ttu_tuplesets` now refuses any
  non-direct tupleset, which is exactly `ttuDirect`. So three unmodeled channels remain.
  All the unmodeled channels are **out of `W4Fragment`** (`computedOnly` leaves
  admit no TTU/userset/tupleset dependency edges), so this is **scope-honest in
  substance** — no in-fragment run reaches them. The correction is to the
  *wording*, not the disposition.
* **★ The subject-level cheap path, and what of it is still unmodelled. 2026-12-25 (`TK-349`):** a
  job restricted to some subjects is modelled and proved (`GraphIndex/CascadeStrata.lean::W3cJob.restrict`, first entry of this
  section); the promotions, node writes and escalations listed below are not. The entry as filed:
  **it is unmodeled, and has gained real logic three times.** `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subject` is Python's per-subject
  invalidation path (chosen whenever a round's key carries a subject set
  rather than `None`). Lean models only the full-object reconcile
  (`reconcileStarsKey` / `reconcileStarsKeyD`); there is no per-subject
  constructor anywhere in the chain. This was recorded only in
  `formal/history/` until 2026-07-26. It is no longer a thin fast path:
  * **2026-07-17 (Fix B)** added **promote-on-record** to its userset branch (a
    recorded userset subject must be made explicit or core's implicit-GC drops it
    at rc-0 and dangles the residue reference) — a state-functional rule mirroring
    `_reconcile` step (2d).
  * **2026-07-26 (`ZT-P0-1`/`ZT-P0-2`)** added an **escalation to the full
    reconcile**: when the userset branch finds `s_node is None` it now returns
    `self._reconcile(object_type, rel, obj_name)` instead of silently no-oping.
    (The same day corrected the branch's "UNREACHABLE" comment, which was false —
    closure leaves DO store userset subjects.)
  * **2026-12-24 (`TK-349`)**: the same escalation for a BARE subject without a node, when the
    residue records an id whose node is gone (the dead-node barrier); and this path became the
    default for dependent keys (the entry at the top of this section).
  * **2026-12-24 (`TK-349` step 2)**: it evaluates a SET of named subjects
    (`src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subjects`) and shares its body with the full reconcile
    (`::DeltaProcessor._record_answers`): with names, the stars and the records of everybody else stand.
    The two escalations are one since then: whatever the subject's kind, a subject without a node
    sends the key to the full reconcile exactly when the residue records an id whose node is gone.
  A per-subject path that can escalate to a full reconcile and can mutate node
  flags is a real algorithm, and none of it is in the model.
* **★ NEW 2026-08-21 (BL-2) — stale Lean COMMENTS name `leaf_check` →
  `WildcardIndex.check`; the code now reads through
  `WildcardIndex._check_internal`.** The BL-2 fix split the facade's read entry:
  the public `src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` gained a leaf-family
  deny fence (a leaf-predicate query answers `False`/empty on every public
  surface), and the pre-existing probe body moved verbatim to
  `::WildcardIndex._check_internal`, which `src/zanzibar/graphindex/processor.py::_EvalContext.leaf_check` /
  `::_EvalContext.leaf_stars` now call directly (they are the only internal
  leaf-name readers, and fencing them would zero all boolean evaluation).
  **No modeled algorithm changed** — `GraphModel.probeNonDerived` /
  `GraphModel.check` describe `_check_internal` byte-for-byte, and the model's
  query space never contains a leaf-predicate key, so the fence is a domain
  restriction outside the fragment. But three Lean doc comments still assert
  the OLD identity by name: `GraphIndex/CascadeStrata.lean` (module header and
  the `graphRecR` doc comment, "`leaf_check` → `WildcardIndex.check`"),
  `GraphIndex/ReconcileWrite.lean` (module header, "`_EvalContext.leaf_check` =
  `widx.check`"), and `Audit.lean`'s W3d-2 narration ("`leaf_check` ->
  `widx.check`"). Comments only — no definition, theorem, or proof mentions the
  Python name. Logged here (this section is the declared home for model↔code
  drift) rather than editing the Lean sources in the BL-2 change, which touches
  `src/zanzibar/graphindex/` only; fold the comment fix into the next Lean-touching session.
  **RESOLVED 2026-08-28** — all four comment sites (the census found the
  ReconcileWrite header carries the identity twice, at its line 13 header and
  line 22 body, so "three comments" was four sites) now name
  `_check_internal` + the fence + `BL-2`: `CascadeStrata.lean` module header
  and `graphRecR` docstring, `ReconcileWrite.lean` header, `Audit.lean` W3d-2
  narration. Comment-only edits; `verify.sh lean` green after.

* **`Residue.version` is gated by nothing formal — now DECLARED as projection
  P7 (`ZT-P4-5(b)`, 2026-07-27).**
  `src/zanzibar/graphindex/models.py::Residue` carries a `version` column, incremented in
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._store_residue` and checked by I7 (monotonicity per residue
  row) in `src/zanzibar/graphindex/invariants.py::_check_residue_rows`.
  `formal/conformance/extractor.py::lean_graph_state` and `::python_graph_state`
  compare only `(stars, neg, upos)`. Until 2026-07-27 `version` was dropped
  **silently** — not one of the documented projections; it is now **P7**, stated
  with its reason in `formal/conformance/extractor.py`'s module docstring and at
  the drop site in `::extract_sql_state`.
  **The disposition is a MODELLING GAP, not a representation difference.**
  `GraphIndex/State.lean::Residue` is `⟨stars, neg, upos⟩` and has no version
  field (its own doc comment says so); `grep -rn 'version'
  lean/ZanzibarProofs/GraphIndex/` returns only that comment. So unlike P1–P5
  (the other five, since P6 retired 2026-09-05),
  where an argument recovers the dropped information from what remains, there is
  simply nothing on the Lean side to compare against. Consequence, stated
  plainly: **I7 is pinned only by `tests/` paranoia runs**, `Inv` has no clause
  for it, and `install_paranoia` is not wired into `Store`
  (`ZT-P1-3`). Modelling it (a monotone counter on `Residue` plus an `Inv`
  clause) remains open and is a real, if small, widening.
* **State-gate thinness (`ZT-P4-5(a)`, RE-MEASURED 2026-07-27; the numbers below
  replace the stale 2026-07-26 ones — 422/231/55/136 over 19 corpora).** The
  in-fragment corpus set had grown to **21** (`nary_union`, `nary_intersection`
  landed 2026-07-26). Driving `formal/conformance/backends.py::graphindex_drive`
  over `sorted(GRAPH_FRAGMENT)` and applying
  `formal/conformance/extractor.py::extract_sql_state`'s own filters:
  of **447** raw pair rows, **231** are dropped by P1 (closure-only), **0** by
  P2 (which still never fires), **62** by P6 (leaf-family copies), and **154** are
  actually compared. **All 235 `Node` rows are dropped by P5** — nodes are not
  compared at all; of those 235, 194 are endpoints/references of the compared
  state (hence implicitly pinned) and **41 are invisible to the gate entirely**.
  Only **5 of 21** corpora then (2026-07-27) produced ANY residue row (**11** rows total), so 16
  corpora compared two empty residue dicts — and every one of those 11 rows had
  `|stars| == 1` and `|neg| == 1`.
  > **★ SUPERSEDED 2026-08-05 — every figure in the paragraph above is STALE, and
  > the whole class is now GENERATED instead of narrated.** The live numbers are in
  > `FINAL_REVIEW.md`'s generated counts block ("State-gate projection ledger"),
  > produced by `formal/conformance/extractor.py::graph_fragment_ledger` and checked
  > by `verify.sh` step 4e. **Read them there; do not restate them here.** For the
  > record, the drift: 21 → **23** corpora, 447 → **477** raw rows, 231 → **233**
  > P1, 62 → **73** P6, 154 → **171** compared, 235 → **266** `Node`, 11-over-5 →
  > **13-over-6** residue rows. Only the P2 zero survived. The residue claim above
  > is now false in the right direction — `residue_rich` contributes `(2,2,1)` and
  > `(2,2,0)` and `taint_union_userset_arm` a `(1,1,1)`, so 11 of 13 rows were then (2026-08-05)
  > `|stars|=|neg|=1`, not all of them.
  > The **194/41** `Node` endpoint split re-derives as **217/49**, but it is
  > deliberately NOT under the pin: unlike the edge ledger it has no in-repo
  > implementation to reuse, so "referenced" had to be reconstructed (edge endpoints
  > ∪ residue object nodes ∪ residue `neg`/`upos` subject nodes) and the number is
  > method-sensitive. Treat **266** as solid and 217/49 as provisional; pinning it
  > needs the definition written down first.
  > ⚠ **And the definition has to come from somewhere other than the script that
  > would measure it** (added 2026-09-10, `TK38`).
  > `formal/conformance/extractor.py::graph_fragment_ledger` counts `Node` rows
  > but classifies none of them — that absence *is* the "no in-repo implementation
  > to reuse" named just above. So a pin built on a reconstruction written for the
  > purpose would certify only that the reconstruction is deterministic, not that
  > "referenced" means anything. `docs/sabotage-procedure.md` gives the general
  > form: a check of the shape *"recompute X and compare to the recorded X"* tests
  > transcription, never classification. Write the predicate down independently
  > first, then pin against it.
  **Partly closed 2026-07-27:** the
  `residue_rich` corpus (in `GRAPH_FRAGMENT`, pinned by
  `formal/conformance/test_conformance_state.py::test_residue_rich_corpus_is_really_rich`)
  is the first with a multi-shape `stars`, a multi-subject `neg` and a `upos`
  member on two derived keys, so the residue comparison is no longer
  singleton-only; and
  `::test_python_nodes_are_all_justified` adds the one node-level property that
  is checkable at all (no orphan node rows, Python-side — 0 measured). The
  2026-07-17 note below conceded node-flag behavior is "invisible to the gate by
  construction"; that concession is now quantified here, in
  `formal/conformance/extractor.py`'s P5 paragraph, in `FINAL_REVIEW.md` §3 and
  in `ARCHITECTURE.md` §6.
  **P2 alone RE-MEASURED 2026-07-29** over the then-current **23**-corpus in-fragment
  set (`nary_union_derived4`, `residue_rich` landed since 2026-07-27): **477** raw
  pair rows, still **0** dropped by P2, and the compiled `bridged_in_shapes` /
  `bridged_out_shapes` sets were EMPTY on every one of the 23 — so the "P2 never
  fires" claim was measured against the corpus set as it stood then, not an
  older and smaller one (the generated ledger's P2 row now keeps the zero current). ~~The P1/P6/P5/residue figures above remain the 2026-07-27
  measurement over 21 corpora and are NOT re-measured here.~~ **All legs were
  re-measured 2026-08-05 and put under the pin — see the superseded-notice above.
  This sentence is why the pin exists: it correctly flagged the other legs as
  un-re-measured, and they then stayed that way for a week because flagging is not
  enforcing.**

* **★ ADJUDICATED 2026-07-29 — derived-edge MULTIPLICITY diverges: the model's
  cascade enumeration re-adds an edge it already holds, Python dedupes by node
  id. The verdict is below; the finding as filed on 2026-07-28 follows it
  verbatim, for provenance.**

  **Verdict: REAL, model-side, and confined EXACTLY to the derived arm. The gate
  hole is closed — not by fixing the model, but by splitting P3 so that the half
  which corresponds is now CHECKED and the half which does not is now MEASURED.**

  **1. What Python actually does — the filed finding understated it.** The filed
  text says Python "dedupes by node id", citing the `candidates`/`audit` dicts.
  True but not the operative fact: the operative fact is that
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._record_answers` writes a derived edge through a
  **presence diff** (wanted against the object's direct edges), so re-deriving an
  already-present derived edge is a total no-op — no row touched, no count
  bumped, `changed` stays False. Python's `direct_edge_count` on a
  processor-written derived row is therefore **always 0 or 1**, structurally.
  Measured 2026-07-29, over the 23 corpora then in `GRAPH_FRAGMENT`: all 18 such
  rows were exactly 1 (the live per-corpus figures are golden-pinned by the
  derived-arm multiplicity ledger, item 5 below).

  **2. The correspondence claim that is FALSE.** `GraphIndex/ReconcileDiff.lean`'s
  header states *"`GraphState.edges : List (NodeKey × NodeKey)` is ALREADY a
  multiset (list multiplicity == `direct_edge_count`)"*, and `Cli.lean`'s header
  used to justify the dump's edge de-duplication the same way. That equation
  **holds on the untainted arm and fails on the derived arm**, where Python is
  capped at 1 by (1) and the model compounds. It was stated without the split.
  Both docstrings are corrected.

  **3. Measured shape (2026-07-29, over the 23 corpora then in `GRAPH_FRAGMENT`).** Of 171
  compared edges: **153 untainted-arm, agreeing EXACTLY** — including the one
  genuinely non-unit case, `nary_union`'s three-arm fan-in onto the untainted
  `any_of`, where both sides say 3 — and **18 derived-arm, all diverging**,
  Python uniformly 1 against Lean 4 … **1013** (`two_stratum_cascade`). Note
  **the filed `1 → 2 → 4 → 8` understates the growth**: that is the shape with a
  single candidate at the key; with several it compounds superlinearly. There is
  **zero set-level asymmetry**, so the pre-existing equality gate was honestly
  green.

  **4. Does it affect a removal's drained state? NO — but by assembly, not by a
  theorem.** Derived edges are retracted only by `GraphIndex/ReconcileDiff.lean::GraphState.removeEdgePair`
  (filter-ALL), the else-branch of `GraphIndex/CascadeStrata.lean::reconcileKeyDR`, so a
  stacked derived edge is zeroed in one step — `ReconcileDiff.lean`'s header says
  the filter-all was chosen *as the compensation* for the stacking. The erase-ONE
  primitive `GraphIndex/ReconcileDiff.lean::GraphState.removeEdgeOne` is used only by
  `GraphIndex/Cascade.lean::removeLoggedOne`, whose targets are untainted under
  `StoreValidRules` + `ComputedOnly`
  (`GraphIndex/CascadeStrataSettle.lean::reachedByRulesAdmitted_edge_target_untainted`), a
  conjunct `GraphIndex/Exec.lean::removeGateB` decides at runtime. So multiplicity is
  inert for removal. **Caveat worth carrying: no single theorem states this** —
  it is assembled from filter-all + the erase-one domain restriction + the
  untainted count law `GraphIndex/RemoveOccCount.lean::reachedByW3d2E_untOccCount`. Reads are
  inert by construction (`GraphIndex/State.lean::reachB` is an `any` over the
  list, and `reach`'s fuel is `nodes.length + 1`, untouched by duplicate edges).

  **5. What was done about the gate.** `P3` is narrowed rather than dropped:
  * `Cli.lean` gained an **`edgeCounts`** field (`Cli.lean::edgeCountsJson`) —
    multiplicity previously died at `Cli.lean::canonJsonArr` *inside the Lean
    binary*, so before this the Python side could not have observed it even as a
    multiset. The `edges` array is unchanged.
  * `formal/conformance/extractor.py::diff_states` now compares
    `direct_edge_count`-weighted multiplicity **exactly on the untainted arm**,
    in both `test_conformance_state.py` (every `GRAPH_FRAGMENT` corpus) and
    `test_conformance_enum_state.py` (~257 sampled enumerated stores). This is
    net-new assurance: those 153 edges' multiplicity had never been compared.
  * the derived arm is pinned per corpus against a golden
    (`formal/conformance/derived_arm_multiplicity.json`, gated by
    `formal/conformance/test_conformance_state.py::test_derived_arm_multiplicity_ledger`), so the
    artifact's shape is a checked quantity. **This supersedes the E-chain plan's
    §D.6 probe** — Leg 2 is *expected* to move these numbers, and the ledger will
    say so and by how much, automatically.
  * the exemption boundary is computed from the SCHEMA
    (`formal/conformance/extractor.py::derived_relations` and
    `formal/conformance/extractor.py::_classify_edges`). No per-pair flag is stored to
    cross-check it with (`TK-372`, 2026-12-29).

  **5b. Update 2026-08-04 (E-chain Leg 2) — the ARC-LOCAL half is discharged, and the
  ledger did not move.** The `n ↦ 2n+1` growth the filed text below attributes to
  `enumJob2D` is closed by
  `GraphIndex/CascadeStrataEnum.lean::freshDirectCands`, a presence diff on the
  Direct-arm contribution to `cands` — NOT by the `.dedup` the E-chain plan prescribed,
  which sits in the wrong place (the duplicate is between `storedDirectSubjects` and
  `GraphIndex/CascadeEnum.lean::edgeHolders`, not inside
  `GraphIndex/CascadeStrataEnum.lean::enum2BaseD`). It mirrors Python's id-keyed
  `candidates` dict at the CANDIDATE level, and leaves the edge-level question in item 6
  exactly where it was. Consequence for the ledger: **unmoved.** With the filter defeated
  as a control, one corpus moves — `direct_arm_exclusion`, `golden=[16, 1]
  observed=[31, 1]` — so the ledger does observe the leg; the widening is simply
  state-inert with the filter in place, on every in-fragment corpus. (It is the only
  corpus that could move: the other 22 are `ComputedOnly`, where
  `GraphIndex/CascadeStrataEnum.lean::enumJob2D_eq_enumJob2` makes the change an
  identity.) This also supersedes the E-chain plan's §D.6 expectation that Leg 2 would
  break the golden "by construction" — see that file's §C.2.

  **5c. Update 2026-09-05b (P3 landing) — TWO more list-vs-set gaps closed, and the ledger
  MOVED on every row.** The P3 flip doubled a derived-arm stacking that was already
  exponential in the number of adds (`two_stratum_cascade`, `alice → approver`: control
  `2, 13, 46, 204, 1013`, post-flip `4, 26, 92, 408, 2026`, and ten conformance tests hit
  `formal/conformance/runner.py`'s `_ZCLI_TIMEOUT_S`). Two places where the model kept a LIST that Python keeps as
  a SET, each compounding through item 6's fold:
  * `GraphIndex/CascadeStrata.lean::cascadeKeysAbove` is now
    `((σ.frontierRowsAbove n).flatMap (affectedKeys S σ)).eraseDups` — the mirror of
    `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`'s `keys: dict` and,
    then, its `processed_objects: set` (gone 2026-12-24, `TK-349`): a key is reconciled ONCE per round.
    `cascadeKeys_eq_above` (a `rfl` with no consumers) is replaced by
    `GraphIndex/CascadeStrata.lean::mem_cascadeKeys_iff_above`; the W3d-1
    `GraphIndex/Cascade.lean::cascadeKeys` stays a bare `flatMap` (consumed only as a set).
  * `GraphIndex/CascadeStrataEnum.lean::enumJob2` / `::enumJob2D` wrap `cands` in
    `.eraseDups` at the WHOLE list — the mirror of
    `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile`'s `candidates: dict[int, Node]`
    (`:916`) at the level 5b only mirrored for the
    Direct-arm contribution. `GraphIndex/CascadeEnum.lean::edgeHolders` is one entry per
    held EDGE, so an edge of multiplicity `m` fed `m` candidates into a fold that stacks
    one edge per candidate: that is the doubling. 5b's `freshDirectCands` filter is
    subsumed at the set level and kept only because `mem_enumJob2D_cands` /
    `w3dJobCoverage_enumJob2D` are stated against it; 5b's "filter DEFEATED" control
    (`golden=[16, 1] observed=[31, 1]`) is pre-dedup and would no longer move the ledger.
  Both are core `List.eraseDups` (first occurrence kept, Python dict order), NOT the
  Mathlib `.dedup` `rewriteClosure` uses below (last occurrence kept). Post-fix
  multiplicities `1, 2, 3, 4, 5` in 0.1 s; all 19 golden rows moved DOWN, control run first;
  `_MIN_LEDGER_STACKED` 19 → 18. Full record: `history/PROOF_STATUS.md` `2026-09-05b` §10.

  **6. Still open, deliberately.** The faithful model fix is to mirror Python's
  presence diff — add a `¬ hasEdge` conjunct to `reconcileKeyDR`'s fold guard.
  Not attempted here: it ripples through `reconcileStarsKeyDR_edge_char`,
  `count_reconcileKeyDR_of_ne` and the settledness stack, and the filter-all
  removal was designed around the stacking. **Do NOT instead "fix" it by making
  `GraphIndex/Write.lean::GraphState.admitEdge` reject a present edge** — that is
  the tempting global version and it would break the untainted arm, where
  multiplicity is load-bearing and now checked (`nary_union` would go 3 → 1). A
  second, opposite untainted-arm divergence is recorded in
  `GraphIndex/RemoveOccCount.lean`'s header (the model's `rewriteClosure` does
  not dedupe where `RuleSet.apply` does, so on a reconvergent schema the model
  over-counts); ~~**no corpus exercises it today**~~ — measured, all 153 untainted
  comparisons agree — and the new untainted compare is exactly the check that
  would catch it if one ever did. **Status 2026-09-05b: STILL OPEN**, but after 5c the
  residual is `+1` per reconcile of a key (linear in the number of rounds that dirty it),
  no longer a doubling per leg — `history/PROOF_STATUS.md` `2026-09-05b` §10.2.
  **Status 2026-12-25 (`TK-349`): STILL OPEN, and smaller again.** The residual is one copy per
  re-evaluation of THAT SUBJECT with a true answer; a write about somebody else no longer adds
  one. No ledger corpus stacks any more. The divergence is still real where one subject is
  re-evaluated twice (two writes about bob on `a or (b but not c)`: the model holds 2, Python 1),
  and that store is what shows the count reaches the comparison at all.

  **★★ CLOSED 2026-08-08 — the dedup LANDED and the divergence is gone.**
  `GraphIndex\RulesWrite.lean::rewriteClosure` is now
  `(rewriteClosureRaw S t).dedup`, mirroring `RuleSet.apply`'s `processed`
  worklist per stored tuple; `GraphIndex\RulesWrite.lean::rewriteClosureRaw`
  is the old body under its old name and
  `GraphIndex\RulesWrite.lean::mem_rewriteClosure_iff` is the bridge every
  membership-level consumer routes through. **Two corpora now exercise the
  shape** (`reconvergent_diamond`, `reconvergent_derived`), added in their own
  commit BEFORE the fix so the red was attributable; both now report
  `diff_states -> None`.
  Measured outcomes worth keeping:
  * The count stack needed **zero** proof rework, exactly as sized — 16 sites
    repaired (the pre-measured 15, plus `rewriteClosure_subset_restrict`, which
    consumed the definition through term-level defeq and so was invisible to a
    grep for the *tactic*; grep the identifier, not `unfold`).
  * **All 18 pre-existing derived-arm ledger rows are byte-identical**, because
    `.dedup` is the identity on a duplicate-free list. The change is surgical,
    and that was verified rather than assumed.
  * `nary_union`'s cross-tuple multiplicity **survives at 3** — the dedup is
    per-closure, never over the assembled edge list.
  * ★ Not predicted anywhere: the over-count was a real RUNTIME cost, not just a
    ledger inaccuracy. `reconvergent_derived` exceeded zcli's 120 s remove-stream
    budget before the fix and passes after it (derived-arm multiplicity
    `185 -> 52` at that corpus).
  * The self-contradiction that decided the adjudication is repaired in place:
    `GraphIndex/RemoveOccCount.lean`'s header now says the unit sentence was
    false when written and is true as of this leg, and its attack bullet is
    marked RESOLVED rather than deleted.

  *[The adjudication that produced the fix, retained.]*
  **★ ADJUDICATED 2026-08-08 — that second divergence is MODEL-side, and the
  disposition is to FIX THE MODEL (add a dedup to `rewriteClosure`), not to
  narrow a projection again.** Measured end-to-end through the real `zcli` for the
  first time: on `a := b or c ; b := d ; c := d ; d := [user]` with one write,
  `alice -> doc:d1#a` is `lean=2 python=1`, and `diff_states` emits the
  untainted-arm multiplicity line. **It is a UNIT divergence, not a retirement
  bug** — both sides retire correctly in a five-sequence add/remove battery, and
  answer parity is clean. Python counts LIVE RAW TUPLES; the model counts
  DERIVATION PATHS, which grows with schema shape (measured `1 → 2 → 4` for
  zero/one/two chained diamonds, fuel-stable).
  **Why model-side, decisively:** `GraphIndex/RemoveOccCount.lean`'s header
  *asserts Python's unit* — "`List.count (a,b)` IS the model's
  `direct_edge_count`" — and that sentence is FALSE on any reconvergent schema,
  while the same file's attack bullet already says so. The file contradicts
  itself and R3/R4's faithfulness claim rests on the wrong half (house rule 5).
  Fixing Python is not an option: its `processed` worklist dedup is the
  TERMINATION mechanism (`a: [user] or b ; b: a` compiles — only *derived* cycles
  raise — and would loop forever without it).
  **Why not the 2026-07-29 narrow-the-projection move that worked for the derived
  arm:** that was right *because* no honest edit made the derived arm green. Here
  `.dedup` matches Python element-for-element (verified on three schemas), and the
  count stack is **list-generic** (`count_removeLoggedRules` opens with
  `generalize rewriteClosure S t = us`), so `untOccCount`/R3/R4 need no proof
  rework.
  ★ **Re-pointed 2026-09-05 — that `generalize` line no longer reads that way, and
  the list-genericity it was cited for is exactly why it did not matter.** Since
  step R5 (the remove leg of THE FLIP) `GraphIndex/CascadeStrata.lean::count_removeLoggedRules`
  (`:716`) opens with `generalize rewriteClosureL S (rawWriteTuples S t) = us`
  (`:722`), because `GraphIndex/Cascade.lean::GraphState.removeLoggedRules` (`:340-341`)
  now folds the leaf-routed closure. `GraphIndex/CascadeStrata.lean::untOccCount` (`:687`)
  was restated over the same L closure. The 2026-08-08 sentence above is left as
  written (it was true of its tree); read it as an argument about the SHAPE of the
  proof — a `generalize` over whatever list the leg folds — not as a citation of
  current text.
  Narrowing again would also force the extractor to compute a
  path-weighted expectation — i.e. re-implement `rewriteClosure` in Python,
  destroying the harness's independence.
  **Sizing:** ~17 declarations — 15 mechanical `unfold rewriteClosure` sites via
  one `mem_rewriteClosure_iff` bridge, 2 list-equality sites; one session.
  ⚠ `List.dedup` keeps the LAST occurrence, so write order shifts; measured
  topological on the probes but not proved — first-occurrence dedup is the
  fallback. Full adjudication + corpus design + predicted red:
  `history/leaf-family-split-scope-2026-08-05.md` §10.5.

  *[Filed 2026-07-28, retained verbatim below.]*
  Found by the E-chain Leg-0 attack sweep (`history/PROOF_STATUS.md` 2026-07-28,
  probe D.1) while probing something else; it is **independent of that arc** and
  is recorded here on its own footing.
  **Mechanism (model side).** `GraphIndex/CascadeEnum.lean::edgeHolders` decodes
  the candidate set from the *existing* in-edges at the key, so every already-present
  copy is re-enumerated; `GraphIndex/CascadeStrata.lean::reconcileKeyDR` then folds
  `writeDirect` once per candidate; `GraphIndex/Write.lean::admitEdge` is
  `(a != b) && !reach b a` and does **not** reject an already-present `a→b`; and
  `GraphIndex/State.lean::addEdge` conses onto a `List`. Net: a derived edge's
  multiplicity **doubles per cascade leg** — measured `1 → 2 → 4 → 8` under the
  landed `enumJob2`. (Under the not-yet-landed `enumJob2D` it is `n ↦ 2n+1`,
  `1 → 3 → 7 → 15`, because `enum2BaseD` appends `storedDirectSubjects` without
  deduping — that half is an arc-local obligation, not a live divergence.)
  **Python side.** `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile` builds both
  `candidates` and `audit` as `dict[int, Node]`, keyed by node id — deduplicated
  by construction. So the counts genuinely differ.
  **Why no gate sees it.** `formal/conformance/extractor.py::lean_graph_state` and
  `::python_graph_state` accumulate edges into a `set` (projection **P3**), so the
  state gate compares edge *presence*, never *multiplicity*. This is the one
  projection where the usual "an argument recovers the dropped information"
  justification does **not** apply to a quantity the model actually varies.
  **Disposition: UNADJUDICATED, and deliberately not closed in the same pass that
  found it.** It is answer-benign as far as anything measured goes — `check` reads
  membership, not count, and every `check = sem` comparison run over this shape
  agreed — but "answer-benign" is exactly the class of claim this repo has had to
  retract before (the 2026-07-17 STATE-level divergence found in a situation
  previously dismissed as CHECK-level-safe). The two things it touches are
  `GraphIndex/RemoveOccCount.lean`'s occurrence-count invariant (verified to
  SURVIVE — `count_reconcileKeyDR_of_ne` is universally quantified over `cands`,
  and the D analogue of `enumJobs2At_Rnode_ne` was machine-checked) and the
  ref-counted edge representation the removal path depends on. **Open questions
  for whoever takes it:** does the model's multiplicity affect any *removal*
  sequence's drained state, and should P3 be upgraded to a multiset compare (which
  would make this fail loudly rather than be discovered by probe)?

  *[End of the 2026-07-28 filing. Both open questions are answered in the
  2026-07-29 verdict above: removal — no, by assembly (§4); multiset compare —
  yes on the untainted arm, golden-pinned on the derived arm (§5). A plain
  whole-set multiset compare was assessed (2026-07-29) and REJECTED: it went red on 18 of 171
  edges for a declared model artifact, and no honest edit makes it green short of
  the §6 model change.]*

* **★★ NEW 2026-08-16b — the binary `Expr` CANNOT represent Python's leaf ALLOCATION
  for a parenthesized nested union, and no fix in `GraphIndex/Leaf.lean` can close it.**
  `Core/Schema.lean::Expr` models n-ary `union`/`inter` as BINARY nodes, and
  `formal/conformance/encode.py::_fold_binary` LEFT-FOLDS the parsed n-ary chain into
  them. `Core/Schema.lean`'s header justifies that as faithful because union is
  associative and commutative — **true of `sem`, and FALSE of the leaf allocation leg 7
  models**. `src/zanzibar/schema/boolean.py::_build_plan_tree`'s `build` merges a union only when
  the WHOLE n-ary node is `::_is_pure`; otherwise it iterates `expr.children`. And
  `src/zanzibar/schema/parser.py::parse_schema_ast` does **not** flatten parentheses, so the nesting
  is semantically inert but allocation-significant. Measured 2026-08-16b on live compiles:

  ```text
  r: a or b or safe      ->  2 leaves   (a@0, b@1; `safe` derived, consumes no index)
  r: (a or b) or safe    ->  1 leaf     (the inner PURE union merges)
  r: a or (b or safe)    ->  2 leaves
  ```

  `_fold_binary` maps the first two to the **same** `Expr`, so any model over this AST is
  faithful to at most one of them. `GraphIndex/Leaf.lean::persistedLeaves` models the
  **FLAT** form — the only form any corpus writes and the only one the encoder can
  round-trip — via `GraphIndex/Leaf.lean::unionSpineLeaves`, which flattens an impure
  union's left spine rather than merging it. The choice is stated as a theorem,
  `GraphIndex/Leaf.lean::LeafWitness.smN_models_the_flat_form`, rather than left in prose;
  `::LeafWitness.smN_nary_spine` pins the corrected allocation at the in-fragment corpus
  shape.
  **Why this is DECLARED rather than fixed:** making the model faithful to both requires an
  n-ary `Expr`, which is a `Core/` trust-root change touching every downstream proof — far
  outside leg 7's scope, and it would perturb the spec side that the leg is explicitly
  designed to spare.
  **Why a doc note is not enough, and what replaces it:** projection **P6** used to drop
  leaf edges, so the divergence was invisible and would first appear as a
  `diff_states` failure the moment leg 7 step 7 retired P6 — i.e. after the whole 4c-ii
  cone was paid. ★ **That happened 2026-09-05**: the cone is paid, P6 is retired, and leaf
  rows now reach the compare arm, so this divergence is a LIVE `diff_states` comparison
  rather than a hypothetical one. The shape is therefore refused MECHANICALLY at
  `formal/conformance/test_conformance_state.py::test_no_corpus_nests_a_pure_union_inside_an_impure_one`
  (sabotage-verified: rewriting `nary_union_derived4`'s `a or b or c or safe` as
  `(a or b) or c or safe` makes it fail, naming the offending key). A corpus can no longer
  acquire the shape silently.
  ⚠ **How this was FOUND is itself the lesson**, and it is recorded in
  `docs/sabotage-procedure.md`: the instrument that validated the two preceding allocation
  fixes ("82/82 derived keys agree", retracted 2026-08-16b) transcribed the Lean rule into Python but fed it
  Python's **n-ary** AST rather than the left-folded tree the model receives. It was blind
  by construction, and so was the second, genuinely independent instrument
  (`GraphIndex/Leaf.lean::rawWriteRels` vs `src/zanzibar/schema/rules.py::RuleSet.apply`, 744/744 when it was run 2026-08-16b),
  which maps closure leaves to `none` and so cannot move on any closure-leaf allocation
  error at all.

* **★ NEW 2026-10-08 (`TK126`) — the TTU-arm PURITY test: the model asks by NAME, the
  code by `(type, relation)`, and since `TK126` the code compiles the shapes where they
  differ.** `GraphIndex/Leaf.lean::isPure`'s `.ttu` case uses
  `GraphIndex/Leaf.lean::derivedAnywhere` ("is this relation NAME derived on ANY type");
  `src/zanzibar/schema/boolean.py::_is_pure` asks whether `(t, target)` is tainted for a
  member type `t` of the tupleset. Until 2026-10-08 the disagreement was unreachable
  because both Python I5 checks (`src/zanzibar/schema/compiler.py::_validate_ttu_tuplesets`
  and the exclusivity loop in `src/zanzibar/schema/boolean.py::compile_boolean_schema`)
  compared NAMES too and refused every such schema (the `isPure` row in §4 said so). `TK126`
  keyed both checks on `(type, relation)` to serve the OpenFGA idiom where every type defines
  its own `viewer` (variants B/C/D, `docs/tk126-ttu-target-boolean-name-2026-10-07.md`), so
  the model and the code now ALLOCATE differently on, e.g.,
  `GraphIndex/LeafRules.lean::SlXt`: the model drops the TTU arm (`banned` takes leaf 0,
  `lrXt_cross_type_drop`), while Python keeps it as the closure leaf `access.0` with
  `banned` at `access.1` (probed 2026-10-08; pinned by
  `tests/test_tk126_ttu_target_name_collision.py::test_slxt_python_allocation_matches_the_model`,
  then named `test_slxt_python_allocation_is_the_recorded_gap`).
  **Why it is DECLARED, not fixed here:** it is unobservable inside `W4Fragment`. `isPure`'s
  `.ttu` case is evaluated only on a derived def's subtree, and
  `FullScope.lean::W4Fragment`'s `computedOrDirect` field bans a `.ttu` inside a derived
  def, so no headline theorem's premise reaches the branch; B, C and D are served but
  outside the fragment (B/C fail `term`, whose `NoTtuTarget` is still NAME-keyed; D fails
  `computedOrDirect`), and their equivalence evidence is differential only (ParityEngine,
  `Store` sync/async, `build_index` bulk/incremental, `rebuild_index`, lookups --
  the same test module). **The fix is a follow-up row** (filed 2026-10-08 under `TK126`):
  make the `.ttu` case use the tupleset's parent types, as `Spec/Stratify.lean::exprRefs`
  already does for taint, and re-plumb the `derivedAnywhere` use sites (the `SlXt` attack
  pins invert). Widening `term` itself to `(type, relation)` is a separate, larger item.
  ✓ **CLOSED 2026-10-14 by `TK132` — FIXED in the model; this entry is kept as history.**
  `GraphIndex/Leaf.lean::isPure`'s `.ttu` case now asks over `GraphIndex/Leaf.lean::ttuParentTypes`,
  and the `SlXt` pin inverted to `GraphIndex/LeafRules.lean::LeafRuleWitness.lrXt_cross_type_kept`.
  The leaf rules agree with Python on every swept source
  (`formal/conformance/test_conformance_leaf_rules.py::test_mismatching_sources_are_none_and_sweep_is_not_vacuous`)
  and the leaf-row STATE agrees on `SlXt`, `D`, `D_nested` and two controls
  (`formal/conformance/test_conformance_tk132_leaf_rows.py::test_leaf_rows_equal`). It was not
  "re-plumbing only": the cascade termination proofs read a leaf fact off the old test, so
  that fact became the explicit carry `GraphIndex/LeafRules.lean::LeafTtuTargetsUnderived`
  (§4 row; it costs `runCascade2_no_abort` / `cascade2_drains` their coverage of `D` /
  `D_nested` / `SlXt`, deferred to `TK133`). What `TK132` does NOT fix: the Lean `graph`
  mode still under-reports these shapes by one public edge and two residue rows (the
  2026-08-14 class, §0), now row `TK149` and positively pinned by
  `test_residual_public_diff_is_exactly_the_c4_rows` in the same module.
  ✓ **That residual is FIXED 2026-12-11 by `TK-149`** (§7.7): the old pin went red on the
  rebuilt zcli as built to, and is replaced by the agreement pin
  `formal/conformance/test_conformance_tk132_leaf_rows.py::test_public_rows_and_residues_equal`.

### 7.3 Load-bearing Python surfaces with NO Lean model (added 2026-07-26)

These were neither mapped nor declared. None is a bug; each is a place where an
auditor must know the pin is a Python↔Python differential, not a Lean twin.

* **The bitmap engine (added 2026-12-25, `TK-332`).** `src/zanzibar/bitmapengine/` and
  `BitmapStore` (`src/zanzibar/store/bitmap.py`) are a third evaluator over the same tuples, with their
  state in the `zanzibar_bm_*` tables. **Nothing in Lean describes them, and no theorem covers
  them**: not lookup (`src/zanzibar/setengine/evaluator.py`), not `check` and "who
  can" (`src/zanzibar/bitmapengine/objects.py`), not the upkeep of the rows
  (`src/zanzibar/bitmapengine/storage.py`). The equivalence theorems are about the set
  engine and the graph index only. What stands in for a proof, all Python to Python:
  - agreement with the independent oracle, the set engine and the graph index over full query grids:
    `tests/test_matrix.py`, `tests/parity.py` (so every test that uses `ParityEngine`),
    `tests/test_lookup_oracle.py`, `tests/test_hypothesis.py`;
  - its own nets: `tests/test_bitmap_objects.py`, `tests/test_bitmap_engine_parity.py`,
    `tests/test_bitmap_admission.py` (which writes it accepts), `tests/test_bitmap_confluence_inherit.py`;
  - transactions, locks and several instances: `tests/test_bitmap_store.py`, `tests/test_bitmap_ha.py`;
  - at run time `src/zanzibar/store/bitmap.py::BitmapStore.verify`, on request: the stored rows
    against the tuples, then `check`, `lookup` and `lookup_reverse` against each other on a sample.

* **The id map and the bitmap answers (added 2026-12-25, `TK-318`).** `lookup_bitmap` on every
  backend is the plain lookup's answer, with each name replaced by a number. Lean has no numbers and
  no bitmaps, so this last step is unmodelled. For the graph index the numbers are in
  `zanzibar_index_entity_v2`, kept by `src/zanzibar/graphindex/overlay.py::Overlay._name_entities`
  and `src/zanzibar/graphindex/id_map.py::complete_id_map`, and started afresh by
  `src/zanzibar/graphindex/id_map.py::restart_id_map` in a build. The map is written beside the
  closure and nothing in the closure, the cascade or `check` reads it, so the graph theorems do not
  depend on it (REASONED). The contract is `src/zanzibar/bitmap_lookup.py::IdMapTable`: within one
  generation a name keeps its number and no number goes to a second name. A break of it could show a
  row to someone who may not see it. Pinned by `tests/test_tk318_lookup_bitmap.py` (against the
  oracle), `tests/test_tk318_bitmap_sql.py` (the SQL conditions) and
  `tests/test_bitmap_output_types.py`.

* **The async apply step's STALL marker and the read-path freshness fallback (added
  2026-10-02b, `TK111`).** `src/zanzibar/store/_store.py::Store.catch_up` now
  records any failure on the cursor row via `::Store._record_stall`, and
  `src/zanzibar/store/apply.py::advance_index` clears that marker when it advances the
  cursor. Neither change touches the apply SCHEDULE that the rows above and the
  sec 7.4 entries describe (the row loop, the cascade, the `rows_hint` fast path). All
  of those were re-read on 2026-10-02b when the anchor CONTENT pin flagged both bodies,
  and all still hold. The cursor, the stall and `Store._fresh_enough` (which
  untokened read is served by which backend) have NO Lean model. They are pinned
  Python-to-Python by `tests/test_tk111_stall_aware_freshness.py`, whose mutation sweep
  is in `docs/tk111-stall-aware-freshness-2026-10-02.md` sec 5.
  **TK-390:** on a `sync=True` store `Store._fresh_enough` also asks the database whether the
  log has rows past the cursor, before the index is read (`Store._at_log_head`). Also
  unmodelled; pinned by `tests/test_tk390_sync_read_behind_the_log.py`.
  **TK-392:** the cursor's position and stall are read as stored (`Store._stored_cursor`), never
  from the held `IndexCursor` object. Unmodelled; pinned by `tests/test_tk392_stalled_cursor.py`.
  **TK165 (2026-10-26):** `Store.catch_up` now ALSO clears the marker itself on a
  zero-row batch when the stall sits at `applied_log_id` and a head probe under the
  same lock finds no `TupleLog` id past it (a lag-0 stall; a poison row past the cursor
  is never cleared there), and it refuses a `batch` that is not `None` or an
  `int >= 1`. Re-read 2026-10-26 when the anchor CONTENT pin flagged the body: the row
  loop, the single cascade per batch and the `fanout_cap_suspended` window are
  unchanged, so this row, the batched-schedule row and the fan-out-cap row still hold.
  Python-only, pinned by `tests/test_tk165_idle_stall_clears.py`.
  **TK163 (2026-10-28):** `Store._record_stall`, after its stall commit, now re-raises a
  post-commit `InvariantViolation` the paranoia guard parked during that commit and
  attaches it to the original exception as a note. Re-read 2026-10-28 when the anchor
  CONTENT pin flagged the body: the stall is still recorded on any `catch_up` failure in
  its own transaction, and a failure to record is still a note, so this row holds.
  Python-only, pinned by `tests/test_tk163_post_commit_violation.py`.

* **Two resource REFUSALS on the add path that the model does not have (added 2026-10-03b,
  `TK111` + `TK112`).** Both raise an `src/zanzibar/schema/errors.py::IndexResourceLimit` before the
  first mutation, so an admitted write leaves no partial state. The T4 model
  (`GraphIndex/Closure.lean::pathCount_addEdge`) counts paths in an unbounded `Nat` and
  has no cap. The code refuses where the model would admit:
  - `src/zanzibar/graphindex/core.py::ReachabilityIndex._check_path_counts` raises
    `PathCountExceeded` when a closure row would exceed `MAX_PATH_COUNT`, the int4 storage
    ceiling, applied on both dialects. `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._refuse_overflow` applies the
    same bound in the bulk build.
  - `src/zanzibar/graphindex/core.py::ReachabilityIndex._region` raises
    `ClosureFanoutExceeded` (`ZT-P1-6a`, never mapped until now). Since 2026-10-03b it
    does so only outside `ReachabilityIndex.fanout_cap_suspended`; inside, it logs and
    proceeds. `src/zanzibar/store/_store.py::Store.catch_up` and the non-bulk
  branch of `src/zanzibar/store/build.py::_materialise` enter that window. That function is
  the build body shared, since 2026-10-04f (`TK121`), by `build_index` and
  `src/zanzibar/store/build.py::rebuild_index`.
  - 2026-12-25: the batch writer (`src/zanzibar/graphindex/core.py::ReachabilityIndex._paths_below`,
    `::ReachabilityIndex._check_path_counts`) asks both bounds too, each as for one edge (additions only).
  The arithmetic of every ADMITTED write is unchanged: the bound is a read-only pre-check
  over the region the write loads. **Corrected
  2026-10-22 (`TK158`):** on the sync path the bound is now two indexed `count(*)` queries
  (`src/zanzibar/graphindex/core.py::ReachabilityIndex._closure_region_counts`) taken
  BEFORE the region is loaded, after a one-row reverse-edge lookup so a cycle is still
  reported first; they are skipped while the cap is suspended. An admitted write's loads,
  cycle guard and expansion are unchanged, and when capped its loaded lengths are asserted
  equal to the counts (an `InvariantViolation` otherwise, reachable only on an
  I1-violating zero-count row). A resource refusal through `Store` is undone in memory
  (since 2026-12-23, `TK-341`, by the rollback itself: `src/zanzibar/setengine/write_journal.py::undo`
  replays the inverse through `apply_logged`, and
  `src/zanzibar/store/source.py::TupleSource.undo_last_admission` rebuilds if that did not run
  or failed) instead of
  rebuilding the evaluator; pinned by `tests/test_tk158_cheap_refusal.py`. The rows cited at sec
  3 (T4), sec 4 (`_apply_row`, `_add_indirect_edges_batch_unsafe`, `__init__`), sec 5's
  schedule bullets (`catch_up`), sec 7.4 P2 and P13 (`bulk_build`) were all re-read on
  2026-10-03b when the anchor CONTENT pin flagged their bodies, and all still hold. The
  refusals are pinned Python-to-Python by `tests/test_tk111_path_count_bound.py` and
  `tests/test_tk112_cap_policy.py`. The mutation sweep is in
  `docs/tk111-stall-aware-freshness-2026-10-02.md` sec 7.

* **Autoflush is below the model (2026-12-23, `TK-342`).** The Lean write path reads the state its
  previous step produced. On a caller's `Session(autoflush=False)` the Python did not: a
  `SELECT` missed rows the same write had staged, so the modelled algorithm ran on another
  state. `src/zanzibar/_autoflush.py::own_autoflush`, a decorator on the entry points, restores
  the assumption for every caller setting and changes nothing when autoflush is on. No body
  changed; the rows citing the decorated symbols were re-read that day when the anchor
  CONTENT pin flagged them, and all still hold. Pinned by `tests/test_tk342_autoflush_off.py`.
* **An interrupted step is below the model too (2026-12-23, `TK-347`).** A Lean step happens or
  does not. In Python a `KeyboardInterrupt` can stop one half way, and the next commit stored the half.
  `src/zanzibar/_interrupt.py::run_marked` / `::run_owned` refuse that commit, and
  `src/zanzibar/store/_store.py::Store._recover` puts a `Store` back to what is stored, so only
  whole steps are ever committed. The bodies the CONTENT pin flagged gained only this guard and the set
  engine's "part way through a change" flag; no modelled algorithm changed. The rows citing them
  were re-read that day and still hold. Pinned by `tests/test_tk347_interrupted_write.py`.

* **★ The CROSSABLE-SHAPE class, and the Lean wildcard leg could not have caught the
  2026-08-09 bug (added 2026-08-09).** Python's bridged-in set is WIDER than Lean's.
  `src/zanzibar/schema/rules.py::SchemaInfo.bridged_in_shapes` folds in **star-tupleset
  through-shapes** — a `[S:*]` bare tupleset used by a TTU derives the through-shape
  `(S, target)` (`src/zanzibar/schema/compiler.py::wildcard_userset_restriction_shapes`'s docstring is where that
  distinction is drawn). Lean's in-bridge test
  `GraphIndex/UsStarWrite.lean::Schema.isSubjectWildcardUserset` keys on a **literal**
  `T:*#p` restriction only. Consequence:

  > Lean's crossable set (`bridgedInConcrete ∩ bridgedConcrete`) is exactly
  > wildcard-userset ∩ object-wildcard — precisely the set
  > `src/zanzibar/schema/compiler.py::_reject_doubly_bridged_shapes` refuses at compile time. So
  > among admissible schemas Lean's crossable set is EMPTY, and the star-tupleset arm
  > where the divergence lived has **no Lean counterpart at all**.

  **★ SUPERSEDED IN PART, 2026-08-14 — the gap this bullet names is now HALF CLOSED.**
  "Python's bridged-in set is WIDER than Lean's" and "keys on a **literal** `T:*#p`
  restriction only" were true when written and are **no longer true of the definition**:
  part (i) of the `ttuStarFree` lift folded `src/zanzibar/schema/compiler.py::derive_schema_info`'s
  SECOND loop into `GraphIndex/UsStarWrite.lean::Schema.isStarTuplesetThrough`, and
  `Schema.isSubjectWildcardUserset` is now the disjunction of both loops — the same two
  loops Python has. The star-tupleset arm therefore **does** have a Lean counterpart now.
  Two things the closure does NOT yet buy, stated so nobody over-reads it:
  * ~~**It is inert on a live chain.**~~ ★ **NO LONGER TRUE — part (ii) LANDED 2026-09-14
    (`P6` step 3b).** This bullet read: *"`GraphState.writeRules` and
    `GraphState.writeLoggedRules` are bridge-free folds that never call
    `GraphState.ensureInBridges`, so no edge is materialized until part (ii). The predicate
    is right; nothing consumes it yet."* Half of that is now false and the surviving half is
    the DELIBERATE asymmetry, so read the replacement rather than the strikethrough:
    - `GraphIndex/LeafRules.lean::GraphState.writeRulesRaw` and, through it,
      `GraphIndex/Cascade.lean::GraphState.writeLoggedRules` now fold
      `GraphIndex/UsStarWrite.lean::GraphState.writeBridgedOne`, which runs
      `::GraphState.bridgePre` (hence `::GraphState.ensureInBridges`) before the guarded
      grant — Python's bridge-before-grant order in
      `src/zanzibar/graphindex/wildcard.py::WildcardIndex._add_tuple_trusted`. **Edges are materialized on
      the live path.** Red-to-green evidence, not assertion:
      `GraphIndex/LeafRules.lean::SlBridgeWitness.writeRulesRaw_creates_the_bridge` (with
      `::plain_fold_misses_the_bridge` spelling out the pre-re-point definition) and
      `GraphIndex/Cascade.lean::BridgedLegWitness.writeLoggedOne_creates_the_bridge`.
    - `GraphIndex/Cascade.lean::GraphState.removeLoggedOne` gained the matching release
      epilogue (`::GraphState.releasePostLogged`), mirroring
      `src/zanzibar/graphindex/wildcard.py::WildcardIndex._remove_tuple_trusted`'s
      `remove_edge_by_id` → `_maybe_remove_bridges` order. Round-trip pin:
      `GraphIndex/Cascade.lean::BridgedLegWitness.round_trip_returns_to_base`.
    - ⚠ **`GraphIndex/RulesWrite.lean::GraphState.writeRules` is STILL bridge-free, on
      purpose.** It is the PLAIN shadow rebuild `ReachedByRulesAdmitted` folds; its reverse
      cone is 40 modules against `writeBridgedOne`'s 24, and bridging it would re-open
      `checkFn_eq_sem_bs`. The asymmetry is what the whole `ShadowOver` layer exists to
      absorb, and it is why `GraphIndex/CascadeStable.lean::UntaintedShadow` had to gain a
      third extras disjunct (`::BridgeNode`). The consequence to carry: on the σ0 side a
      `wAny`-targeted edge cannot occur at all
      (`GraphIndex/CascadeStrataSettle.lean::reachedByRulesAdmitted_edge_target_ne_wAny`), which is
      exactly what pays for the `b.variant ≠ Variant.wAny` scope the R3 occurrence-count
      family now carries.
    - The `W4Fragment.ttuStarFree` widening (part (iv)) is a SEPARATE step, parked as `TK-277` (owner 2026-09-15d) and declared a standing limit in §7.6: the
      precondition it waited on — *"until part (ii) composes `ensureInBridges` into the
      rule-routed write path"* — is now MET, but the field itself is untouched.
  * **The blockquote's "crossable set is EMPTY" conclusion still holds on W1c**, but via
    `GraphIndex/UsStarClosure.lean::isStarTuplesetThrough_of_pureDirect` (the fragment has
    no TTU arms) rather than via the definition scoping the shape out. See the `ZT-P5-NEW`
    entry in §8 for the full restatement, and the ⚠ there that W4 is NOT covered.

  This is a fragment boundary, not model drift: nothing in `ObjStarWrite`/`UsStarWrite`
  became unfaithful when `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_bridges` grew its
  entity-middle half (`::WildcardIndex._ensure_entity_middles` / `::WildcardIndex._sync_entity_middles`, invariant
  **I14**), because the model never reached the shapes that half is about. Recorded
  because the *inference* an auditor would otherwise draw — "the wildcard write path has
  a Lean twin, so it is covered" — is false exactly where it mattered: the live
  under-report of 2026-08-09 (`docs/spec-deviations.md`) was invisible to the formal
  layer by construction, and was found by the Python hypothesis campaign instead.
  Closing it would mean modelling star-tupleset through-shapes in `UsStarWrite` — not
  scheduled, and no other claim depends on it.

* **★ The STAR TUPLESET PARENT on the derived read path (RC2, fixed 2026-08-11) — the
  graph chain excludes it by TWO standing hypotheses, so no Lean change is owed.**
  `src/zanzibar/graphindex/processor.py::DeltaProcessor.tupleset_parents` used to drop a stored `T:*`
  tupleset parent (`n.wildcard == ''`); it now splits the two subject shapes
  (`::DeltaProcessor._stored_tupleset_subjects`) and gives the star one the shape rule
  (`::DeltaProcessor.tupleset_star_types`; its derived-tupleset twin
  `derived_stored_star_types` was deleted by `TK107`, 2026-10-05) plus an ∃-expansion over instances, with the bulk build's in
  `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._compile_ttu` (since 2026-12-25). Neither half has a
  graph-side Lean counterpart, and the exclusions are explicit rather than accidental:

  > `GraphIndex/RulesBareStar.lean::TtuStarFree` fences out **every stored star-subject
  > tuple matching a TTU rewrite arm**, and `GraphIndex/RulesCorrect.lean::TtuTuplesetsDirect`
  > additionally requires every TTU's tupleset relation to be `directsOnly` — so a
  > *derived* tupleset relation, which is the whole of RC2's `tupleset-ttu` half, is not
  > expressible in the fragment at all. Both are carried as hypotheses on every
  > equivalence theorem in `Equiv.lean`.

  So nothing became dead code: `GraphIndex/RulesWrite.lean::applyRRule`'s `.ttu` case has
  no star arm and never claimed one.
  **★ The near-miss worth recording, stated carefully.** `TtuStarFree`'s own header
  records an attack-first `#eval` from 2026-07-11 on exactly this shape
  (`folder:* → doc:d6#parent`) finding `sem = true` against a rule-routed graph answer of
  `false` — the same *sign* as RC2's positive-TTU direction. That was a property of the
  LEAN write model (`writeRules` materialises no bridges at all) and is **not** evidence
  anyone had observed the Python defect: Python's UNTAINTED star-tupleset path was and is
  correct, via `src/zanzibar/graphindex/wildcard.py`'s materialised bridges, and is pinned green by
  `tests/test_ttu_tupleset_parent_types.py::test_rc2_positive_control_star_parent_on_untainted_tupleset`.
  What went unnoticed for four months is that the *derived* path reaches the same shape
  through the delta processor, which likewise materialises no bridge for it. **The
  transferable point: a shape fenced out of the model as "not covered here" is a standing
  hint about where the implementation is least watched** — the fence records where the
  easy argument fails, on both sides.

  **Direction of the fix: Python moved TOWARD the models, not away.**
  `_stored_tupleset_subjects`'s split is structurally
  `SetEngine/Eval.lean::parentMS` — star parent ⇒ `MemberSet.star (pt, targetRel)` unioned
  with the expansion over `instances` — and `Spec/Semantics.lean::ttuLeaf`'s `else` branch
  is the same rule. The `n.wildcard == ''` filter that was removed had no Lean counterpart
  on any side. This is the §8 "a correctness fix can also move Python toward the model"
  case, discharged here rather than in §8.1 because the region is fragment-excluded.

* **Set-engine WRITE ADMISSION — and it decides which stores the gates can
  enumerate.** `src/zanzibar/setengine/engine.py::SetEngine._validate` step (1)
  (object-wildcard gating) and step (3) (cycle rejection) →
  `::SetEngine._would_cycle` → `::SetEngine._flow_reaches` over the bridge-aware
  flow graph built by `::SetEngine._ensure_flow_graph` / `::SetEngine._flow_add_edge` /
  `::SetEngine._flow_remove_edge` / `::SetEngine._flow_pair` / `::SetEngine._shape_node_ref`. Since
  `TK-359` (2026-12-26) that graph holds, and the question walks, only edges that can lie on a
  loop (`src/zanzibar/setengine/engine.py::_loop_shapes`, `::SetEngine._loop_edges`, and
  `::SetEngine._stored_edges` for the edges of a stored tuple): the
  shapes `(type, predicate)` of the two ends lie on a cycle of the shape graph the declared
  restrictions and rewrite rules give, and wildcard bridges stay within one shape. Admission is
  meant to be unchanged; it is netted by `tests/test_tk359_loop_flow_graph.py` against the
  whole graph and the graph index, not proved. Only step (2)
  has any Lean counterpart, and even that is a **premise**
  (`Spec/Confine.lean::StoreDeclared`), not an algorithm twin. **This is
  load-bearing for the gates themselves:** it decides which writes the
  conformance drivers get to compare. No proof watches it. **Corrected 2026-09-27
  (`TK71`):** this bullet used to say the enum gate "silently shrinks", and it
  credited "132 of `two_stratum_cascade`'s 299 stores" as rejected. Both were
  wrong. The 132/299 figure is `group_userset`'s, a shape the enum module
  EXCLUDES, and it is pinned exactly by
  `tests/test_zt_p5_readjudication.py::test_zt_p5_group_userset_admission_domains_are_identical`.
  The enum module cannot shrink quietly either: a refusal there raises. A shrink
  is possible only where a driver ABSORBS a refusal, and each such driver now pins
  exactly how many it absorbs:
  `formal/conformance/test_conformance_remove.py::_assert_poisoned` (set engine and
  graph, per corpus × seed) and
  `formal/conformance/test_conformance_generated.py::test_generated_schema_zcli_parity`
  (zero refusals). Map: `docs/tk71-admission-survival-2026-09-27.md`.
* **`src/zanzibar/graphindex/processor.py::DeltaProcessor.backfill` and `::DeltaProcessor.audit_fixpoint`.**
  `backfill()` is the bootstrap/repair path (and the `bulk=False` reference side
  of the bulk gate — so NEITHER side of `build_index` is the modeled
  constructor; the bulk side is pinned to the model-driven state by
  `formal/conformance/test_conformance_bulk_state.py::test_state_bulkbuild_vs_pythongraph`,
  `P17`, 2026-09-06); `audit_fixpoint` is the I9 "a second reconcile changes
  nothing" check. The Lean chain models only incremental write+cascade;
  `Quiescent` states the drained condition but nothing models the audit sweep.
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._live_keys_of` (the key enumeration both
  use) is likewise unmodeled.
* **Graph-side `lookup` / `lookup_reverse` and the `_collect_*` family.**
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex.lookup`, `::WildcardIndex.lookup_reverse`,
  `::WildcardIndex._collect_residue_memberships`, `::WildcardIndex._collect_reachable`, `::WildcardIndex._collect_reverse`,
  `::WildcardIndex._classify_ids`; `src/zanzibar/graphindex/core.py::ReachabilityIndex.lookup_reachable` /
  `::ReachabilityIndex.lookup_reverse`. The cascade no longer computes invalidations with
  `lookup_reachable` (since 2026-12-24, `TK-349`): `src/zanzibar/graphindex/processor.py::DeltaProcessor._fan_out`
  (`'ttu'` and `'userset'` arms) and `::DeltaProcessor._map_deltas_to_keys` (`target_feeders`) read
  the same closure rows in one join, `::DeltaProcessor._objects_reached`. Closure-leaf candidates come from
  `src/zanzibar/graphindex/overlay.py::Overlay.read_into` (since 2026-12-25; `lookup_reverse` before 2026-12-24),
  which reads the whole closure of the leaf — the very fact that made the withdrawn N3
  elision unsound (§8.1). A bug in either of those two reads is a *write-path* bug.
  Pinned only by `tests/test_lookup_oracle.py` + the matrix. **TK144 (2026-10-17):** both
  surfaces also list implicit self-relation usersets now, through the key channel
  (`LookupResult.implicit_keys` / `implicit_excluded_keys`), which is equally unmodeled
  (§7.5 item 4). **`TK-349` (2026-12-25):** both decide usersets by a `check` each, and now
  read the rows those checks share once per lookup, on a private copy of the index
  (`src/zanzibar/graphindex/wildcard.py::WildcardIndex._read_once`). Since `TK-356` (2026-12-27)
  they decide far fewer: the stored answer is listed, and `check` corrects it only on
  `::WildcardIndex._usersets_to_decide` (reverse) and on the subject's own object and the moved
  keys (`::WildcardIndex._self_lookup`); §7.5 item 5. The usersets to decide in reverse are those
  a walk of the object's plan finds (`::WildcardIndex._userset_candidates`, closure rows from
  `src/zanzibar/graphindex/core.py::ReachabilityIndex._usersets_reaching`). The plan evaluation
  and the probes are the same code. That a kept row equals the row a second read
  would give rests on no commit in between, which `src/zanzibar/graphindex/wildcard.py::WildcardIndex._position` tests before and
  after; it is argued, not modeled. Since `TK-380` / `TK-387` no attempt is returned untested: every
  read of several statements goes through `src/zanzibar/graphindex/wildcard.py::WildcardIndex._at_one_moment`
  and after `TRIES_BEFORE_LOCK` discards is made where no commit can move the index
  (`src/zanzibar/graphindex/core.py::one_state`: PostgreSQL's store row `FOR SHARE`, or its own snapshot at REPEATABLE READ and above, SQLite's snapshot),
  or, where that cannot be had, refused after `LOOKUP_TRIES`; a person's `lookup` is one statement
  (`src/zanzibar/graphindex/wildcard.py::WildcardIndex._lookup_matching`). The model reads one state, which is what the code now does or
  refuses. Net: `tests/test_tk349_lookup_once.py`, `tests/test_tk380_rebuild_span.py`,
  `tests/test_tk387_writers_held_off.py`.
  **`TK-381` (2026-12-27):** what can X see reads only what can grant.
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._reached_sets` (through
  `src/zanzibar/graphindex/pairreads.py::reached`) lists what `_collect_reachable` lists, without
  loading nodes or reading leaf families, when nothing keeps the ids; the residue memberships of
  the subject are read from the reverse sets (`src/zanzibar/graphindex/pairreads.py::residue_grants`,
  `TK-382` below), and `lookup_bitmap` numbers node ids through
  `src/zanzibar/graphindex/id_map.py::numbers_of`. Unmodeled, as the rest of this entry. Compared
  with the reads they replace and the oracle by `tests/test_tk381_see_all.py`.
  **`TK-386` (2026-12-27):** `Store.lookup` filtered by type or relation no longer runs
  `lookup` and filters: `src/zanzibar/graphindex/wildcard.py::WildcardIndex._lookup_filtered`
  reads only objects of that kind (through
  `src/zanzibar/graphindex/pairreads.py::reached_of`), for a plain subject in one statement.
  Since `TK-380` the unfiltered `lookup` of a plain subject takes the same statement. Unmodeled; compared with `filter_result(lookup())` and the oracle
  by `tests/test_tk386_filtered_lookup.py`.
  **`TK-382` (2026-12-27):** the reverse index over `neg`, `upos` and `stars` of the residues
  is two tables of sets, written from each residue's change
  by `src/zanzibar/graphindex/residuesets.py::apply` (bulk: `::Collected`), asked by
  `::objects_naming` and `::recorders`, read for a subject by
  `src/zanzibar/graphindex/pairreads.py::residue_grants` and `::forward`
  (`upos | (stars - neg)`, the combination the row "derived read path" of §3 names, from the
  sets and not from the `neg` list), and compared with the residue rows both ways by
  `src/zanzibar/graphindex/pairaudit.py::check_residue_sets`. Unmodeled: the model has one
  residue map and no reverse index, so no Lean definition changes (REASONED), and nothing there
  says the sets equal the residues. That is checked, not proved, by
  `tests/test_tk382_ref_sets.py`.
* **The stored form of the closure, and its reads (`TK-369`, 2026-12-26; the only form since
  2026-12-29, `TK-372`).** Every store keeps its pairs as compressed sets
  (`src/zanzibar/graphindex/pairsets.py`). Checks and lookups read them through
  `src/zanzibar/graphindex/pairreads.py::has` (the probe of `GraphState.reach`, section 3),
  `::direct_count`, `::direct_subjects_of`, `::objects_of`, `::subjects_of`, `::userset_candidates`,
  `::forward` and `::reverse`. The model has one closure and no storage form, so no Lean
  definition changes (REASONED). That four chunked tables hold that closure, both directions
  agreeing, is tested and audited, not proved: `tests/test_tk369_pair_reads.py` compares each
  read with a count referee, the oracle and the set engine. A store that still holds rows in the
  tables of the retired row form is refused (`src/zanzibar/graphindex/pairstore.py::refuse_row_form`),
  never read as empty.
* **Writes to the sets (`TK-370`, 2026-12-27).** The `Overlay` sends the net change of each pair
  through `src/zanzibar/graphindex/pairwrites.py::SetWrites` to
  `src/zanzibar/graphindex/pairsets.py::PairSets.apply`. The counts, the cycle test, the residues,
  the cascade and the outbox's set of rows are what the model states (REASONED). The four-table
  representation has no Lean definition: `tests/test_tk370_pair_writes.py` compares it with a
  count referee, a fresh bulk build and the oracle, not proved.
* **The self-checks of the sets (`TK-371`, 2026-12-27).** `src/zanzibar/graphindex/invariants.py::check_invariants`
  and the conformance extractor read a store through `src/zanzibar/graphindex/pairstore.py::iter_pairs`,
  which takes its pairs from `src/zanzibar/graphindex/pairaudit.py::audited_pairs`. That audit also checks what
  only the storage form can get wrong: both directions hold the same pairs, each path count is the one the direct
  edges give, the family and `reach_where` sets, dead ids, empty rows. The state gate therefore reads the
  closure through Python code; a reader that lost a pair would show as a mismatch against Lean, not pass. No
  `derived` flag is stored: I5 is held at the write (`TK-388`, 2026-12-28), which refuses a direct edge into a
  derived relation from anything but the processor
  (`src/zanzibar/graphindex/core.py::ReachabilityIndex._refuse_stray_family`), and of one already stored
  `check_invariants` tells only two cases (an implicit node, a second direct edge). No Lean definition changes
  (REASONED: the modeled state is the pairs, not their storage, and the refusal admits every modeled write).
* **Node GC + flag lifecycle AS AN ALGORITHM.** The 2026-07-17 note below
  declares the `implicit`-flag *rule*; the *collection algorithm* is separate and
  unmodeled: `src/zanzibar/graphindex/processor.py::DeltaProcessor._gc_subject_node`,
  `::DeltaProcessor._gc_public_node`,
  `::DeltaProcessor._demote_released_node`, `::DeltaProcessor._any_residue_reference`,
  `::DeltaProcessor._keys_referencing`, `::DeltaProcessor._residue_references`,
  `::DeltaProcessor._has_incoming_direct_edge`, plus
  `src/zanzibar/graphindex/core.py::ReachabilityIndex.remove_node` / `src/zanzibar/graphindex/overlay.py::Overlay.kill`. Lean
  states the opposite explicitly — `ReconcileDiff.lean` and `Cascade.lean` both
  say *"node GC is a modeled-away optimization"*. `ZT-P0-1` was a bug **inside
  this unmodeled region**, and so was `BL-1` (the released-userset bridge leak,
  found by the hypothesis campaign 2026-08-20 and fixed 2026-08-21 — a call
  ORDER between two of the functions listed above, `_gc_subject_node` stripping
  bridges before `_demote_released_node` made the strip's guard satisfiable).
  **Two named bugs have now landed inside this one unmodeled region** (no claim
  is made about the repo-wide rate), and both turned on the same few lines:
  `ZT-P0-1` made `_gc_subject_node`'s guard stop protecting recorded nodes (an
  authorization escalation, found by review), `BL-1` made that function's bridge
  strip unsatisfiable by calling it too early (a state leak, found by fuzzing —
  `tests/test_hypothesis.py::test_add_then_remove_restores_row_multiset`, not by
  any unit pin). Note the second was caught by the differential net and the first
  was not; what neither had was a model.
  **2026-09-20 (TK80):** a third, `src/zanzibar/graphindex/wildcard.py::WildcardIndex.remove_node`,
  which now REFUSES (`AdmissionRejected`) a node that owns or is recorded by a residue
  — it runs no cascade, so deleting one committed a dead id into `neg`/`upos` (I6).
  The refusal is an admission check in the façade, before any write and before
  `_strip_bridges`; `src/zanzibar/graphindex/core.py::ReachabilityIndex.remove_node` is unchanged, so
  nothing modeled moved and this stays inside the unmodeled region.
  **2026-10-03b (TK113):** the same method now also REFUSES any node whose
  `(type, predicate)` is in `src/zanzibar/schema/rules.py::SchemaInfo.unremovable_node_shapes`
  (rewrite sources and targets, TTU tupleset and TTU-produced subjects, derived and leaf
  families; filled by `src/zanzibar/schema/compiler.py::_node_removal_fence` at the end of
  `::compile_ruleset`, whose taint loop the rows above cite and which is unchanged). It is
  placed after the TK80 guard and is still a façade admission check, so this too stays
  unmodeled. Pinned by `tests/test_tk113_remove_node_fence.py`.
* **The `Interner` / int32 id-recycling layer.** `src/zanzibar/setengine/engine.py::Interner`
  (`::Interner.acquire`, `::Interner.release`, `::Interner.get`, `::Interner.key`) with `::NodeSets`. Ids are
  recycled int32; the stable surrogate is the `(type, name, predicate)` key. The
  Lean set-engine model uses `Id := SubjectRef` — subjects **are** their own ids,
  so recycling cannot be expressed. Netted by a 4,000-op randomized
  incremental-vs-rebuild differential and by `::SetEngine.rebuild` parity.
* **The compiled `check_fn` / `stars_fn` closures — which ARE the boolean
  semantics reconcile executes.** `src/zanzibar/schema/boolean.py::_compile_check_fn`,
  `::_compile_stars_fn`, `::_build_plan_tree`, `::_plan_leaves`,
  `::_emit_leaf_expr`, `::_plan_deps_and_fanout`, `::_stratify`, producing
  `::Plan` / `::CompiledBooleans`. Lean's reconcile evaluates an `Expr` directly
  via `checkFnR`/`coveredFnR`; Python evaluates a **compiled closure tree over
  split leaf families**. The correspondence is "same boolean semantics", pinned
  by the differential matrix and the snapshot gate
  (`tests/snapshots/`, byte-identity for untainted compilation) — not by any
  theorem about the compiler.

  **★ 2026-09-23 (`P4`) — one clause of this entry is no longer theorem-free.** The
  `PClosureLeaf` arm is the one that differs most visibly: Python probes the INDEX at the
  minted leaf name (`_compile_check_fn` → `src/zanzibar/graphindex/processor.py::_EvalContext.leaf_check`
  → `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_internal`), while Lean's `evalE` `.direct`
  arm reads the STORE at the public relation (`Spec/Semantics.lean::directLeaf`). The two
  are now machine-checked to agree row for row at three allocations —
  `GraphIndex/Exec.lean::P4Bridge.bridge_holds_Sw` (storage leaf at index 0),
  `::P4Bridge.bridge_holds_SwU` (index **2**, the index Python really mints) and
  `::P4Bridge.bridge_holds_SwF` (two storage leaves, a fan-out) — each pinning the number
  of rows where BOTH sides answered `true`, with `::P4Bridge.bridge_needs_the_leaf_name_Sw`
  and `::P4Bridge.bridge_is_per_leaf_SwF` as the discriminating controls.
  **★ 2026-10-03 (`P4` closed) — the general statement LANDED.**
  `GraphIndex/LeafBridge.lean::leaf_probe_bridge` proves the agreement at every
  `ReachedBy` state under the two headline bundles (`GraphAdmission` + `W4Fragment`). It
  covers every `(i, rs)` in `GraphIndex/Exec.lean::storageLeaves` and every subject, for
  all `rec`/`q` and with no drain premise. It is phrased off the probe and `directLeaf`
  directly, never through `evalE`, which is what `ComputedRefsNotLeaf` would have blocked.
  The content step is `GraphIndex/LeafBridge.lean::mem_edges_storageLeaf_iff`: R3's edge
  count at a storage-leaf target is exactly the stored tuples the leaf's merged
  restrictions admit. The witness pins above stay as instances.
  `GraphIndex/LeafBridge.lean::LeafBridgeWitness.leafBridge_corpus` is the instance at the
  headline's own corpus store (`Sd`/`Td4`), decided off the primitives. At bob, who is
  granted on the arm and banned on the relation, the leaf probe says `true` and the public
  node says `false`. **Scope:** `.storage` leaves only. The `.userset` leaf kind (Python
  `LeafFamily.kind = 'userset-storage'`, the `PDerivedUserset` storage half) does not exist
  inside `W4Fragment`, by
  `GraphIndex/LeafBridge.lean::no_userset_leaf_in_fragment` (`directArmsBare` forbids the
  tainted userset restriction that would allocate one). So that kind stays netted only,
  with the other plan-leaf kinds below.
  The other plan-leaf kinds (`PDerivedComputed`, `PDerivedUserset`, `PDerivedTTU`) are
  untouched by this and remain netted only. (A fourth, `PDerivedTuplesetTTU`, existed until
  `TK107`. Since `TK106`, 2026-09-26,
  `PDerivedTuplesetTTU` is UNREACHABLE from any checked parse: a tupleset must be
  direct-only, so it is never tainted. `TK107`, 2026-10-05, deleted it, and the graph
  compiler now refuses a tainted tupleset even on an unchecked AST.)

* **★ The DERIVED TTU THROUGH-SHAPE — Python bridges it from the CASCADE, and no Lean
  fragment reaches it (added 2026-09-13, `P6` step 0).** A schema can declare a
  star-tupleset through-shape whose through-*relation* is derived — `folder#approver`
  a `but not`, with `doc#control := approver from parent` making `(folder, "approver")`
  a declared through-shape. Python handles it: the delta processor writes the derived
  public node through `src/zanzibar/graphindex/processor.py::DeltaProcessor._write_derived` →
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex.add_tuple` (since 2026-12-25 mostly
  `::WildcardIndex._write_people`), which calls
  `::WildcardIndex._ensure_bridges` on BOTH endpoints (a bare person has none), so the bridge is built from the
  cascade rather than from the raw write leg; retraction is
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._gc_public_node` →
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._maybe_remove_bridges`.

  **No Lean fragment reaches the shape, and the reason is the taint filter, not a
  restriction anyone wrote for this purpose.** `GraphIndex/RulesWrite.lean::schemaRewrites`
  drops derived defs — the faithful mirror of `src/zanzibar/schema/compiler.py::compile_ruleset`'s
  `if key not in tainted` loop — and a TTU arm whose target is derived normally taints its
  own owner key, because `Spec/Stratify.lean::exprRefs`'s `.ttu` case adds the target ref
  via the tupleset's parent types. So the arm is never in `schemaRewrites`, and every
  predicate quantified over it — `GraphIndex/RulesBareStar.lean::TtuStarFree`,
  `GraphIndex/RulesBareStar.lean::TtuStarFreeW`,
  `GraphIndex/ReconcileCorrect.lean::NoTtuTarget` — is **vacuous** there. Machine-checked
  at the shape the 2026-09-12 probe measured:
  `GraphIndex/TtuStarWide.lean::Zanzibar.RoutingArmWitness.no_rewrite_arms`,
  `::Zanzibar.RoutingArmWitness.narrow_admits`,
  `::Zanzibar.RoutingArmWitness.wide_admits_vacuously`, with
  `::Zanzibar.RoutingArmWitness.outside_fragment` giving the store-independent kill
  (`FullScope.lean::W4Fragment`'s `computedOrDirect` field refuses a derived `.ttu` def).

  ⚠ **Two things this entry does NOT say.** (1) It does not say `term` is redundant:
  `GraphIndex/TtuStarWide.lean::Zanzibar.TermNonvacuityWitness.term_not_vacuous` exhibits a
  schema where the arm survives the filter with a derived target (an **undeclared** tupleset
  relation, so `exprRefs` adds no target ref), and there `NoTtuTarget` is genuinely false.
  (2) It does not say the shape is unreachable in Python — it is reachable, and covered
  only by the differential matrix and the hypothesis campaign. For the standing goal that
  the graph index answer exactly what the set engine answers, that is where an edge case
  could still hide unproved; filed as task `P25`.

  Consumer-side tool, so a later widening does not have to rediscover this:
  `GraphIndex/TtuStarWide.lean::ttuStarFreeW_through_untainted` — under the `NoTtuTarget`
  half of `FullScope.lean::W4Fragment`'s `term` field, a TTU arm's through-shape is
  untainted at every object type, so `GraphIndex/UsStarWrite.lean::Schema.isSubjectWildcardUserset`
  is only ever asked about a public (never leaf-minted) relation name.

* **★ The PHANTOM USERSET SUBJECT on the derived read path — the Lean graph model reads
  EDGES, Python reads edges PLUS residue (added 2026-09-13b, `P6` step 2).** Measured, not
  inferred: with the in-bridge composed into every write leg, the `P6` step-1 probe's
  routing-independent grid went from 14 mismatches to **2**, and both survivors are one
  shape — a userset subject `folder:f9#viewer` whose object is named by no stored tuple, so
  no write leg ever creates its node, queried at a DERIVED relation. At that same subject
  the PLAIN relation answers correctly, which is the whole content of the asymmetry:

  > `GraphIndex/State.lean::GraphModel.check` resolves a derived key through materialised
  > edges, so it needs a node where `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_derived`
  > needs none — Python's userset arm answers from the residue's `stars`/`neg`/`upos`
  > symbolically, and its "a phantom subject has no node and thus cannot be in `neg`"
  > reading is what makes the star coverage answer alone.

  ⚠ **TK144 (2026-10-17), narrowed by `TK-356` (2026-12-27):** the residue userset arm
  described in this section is the `reflexive=False` reading (the cascade, the invariants, I9)
  and, again, the PUBLIC read of a concrete userset wherever the self-relation cannot move the
  key. Elsewhere the public read evaluates the plan
  (challenge C5, `src/zanzibar/graphindex/wildcard.py::WildcardIndex._derived_read_eval`),
  and the phantom case is pinned there by `tests/test_tk138_userset_self_relation.py`. At a key
  that cannot move, `tests/test_p6_phantom_subject.py` pins it on the residue arm again (S13
  red, S14 inert, re-run 2026-12-27; its docstring).
  **TK161 (2026-10-26):** the residue arm's phantom branch is pinned on its own through a
  seedless facade (`SchemaInfo.self_seeds` empty, so the public read takes the residue
  arm): `tests/test_tk161_seedless_phantom_arm.py`, where S1 transplanted is RED. Test-only:
  no modelled algorithm changed, the branch was kept rather than deleted.

  ⚠ **THE QUOTED MECHANISM IS REFUTED (2026-09-14g). The DIVERGENCE is real and the
  boundary stands; its stated CAUSE does not.** Kept above, struck here, because it was
  load-bearing for the `P6` part (iv) step-0 cost estimate and is quoted on the task row.
  `GraphIndex/State.lean::GraphModel.probeDerived`'s userset-subject arm
  (`s.predicate != BARE`) is **edge-free** — it contains no `σ.reach` at all and answers
  from `upos`/`stars`/`neg` symbolically, which is precisely what the quote attributes to
  Python alone. Its own docstring says *"A userset subject is edge-free"*. The Lean model
  is not missing a symbolic derived read; it has one.

  **Where the gap actually is — MEASURED, `formal/probes/p6_partiv_residue_locus_2026-09-14.lean`
  (rc=0, literal transcript in its header, instrument control `(I)` passed).** At the
  divergent state the residue at `(doc:d1, admin)` is `stars := []`, `neg := []`,
  `upos := [folder:f2#viewer, folder:f1#viewer]`. The phantom and the agreeing control
  share the shape `("folder","viewer")`, so `res.stars.contains s.shape` is `false` for
  BOTH and cannot be what separates them — `upos` is. The read path behaved correctly on
  the input it was given; **the CASCADE never folded the star shape into the derived
  residue's `stars`.** This is a write-side gap, and `access` agrees only because it is
  not derived (`(1)`) and so takes the edge probe the star bridge serves, rather than the
  residue path — the "plain agrees, derived diverges" asymmetry is two read paths, not one
  path failing at a missing node.

  ⚠ So *"closing it would mean giving the Lean model a symbolic derived read, which is a
  project, not a step"* (below) prices work that does not need doing.

  **★ THE ROOT CAUSE, MEASURED (2026-09-14g, same session).** `src/zanzibar/schema/` builds
  `SchemaInfo.subject_wildcard_shapes` in **two** passes — declared wildcard restrictions
  (`:993-995`), plus a star-tupleset through-shape pass (`:1001-1008`) that, for each TTU
  whose tupleset relation carries a bare wildcard restriction, adds `(r.type,
  ttu.target_rel)`. **`GraphIndex/ReconcileStars.lean::wildcardShapes` implements only the
  first**, while its docstring names that Python function as its correspondent. Measured:
  shipped returns `[('folder','...'), ('folder','viewer')]`, Lean returns `[("folder",
  BARE)]` (`formal/probes/p6_partiv_shapes_gap_2026-09-14.lean`,
  `formal/probes/p6_partiv_python_residue_2026-09-14.py`). The live fold
  `GraphIndex/CascadeStrata.lean::GraphState.reconcileResidueKeyR` is
  `stars := shapes.filter …`, and a filter cannot mint a shape its input never held — so the
  derived residue's `stars` stays empty and a phantom userset subject answers wrongly.

  **The fix closes it.** `formal/probes/p6_partiv_stage0_killcheck_2026-09-14.lean` simulates
  the fold over the corrected list in stratum order: both divergent queries reach
  `check = sem`, with the materialised control unregressed. The decision recorded on task
  `P6` is `D1-split` — correct the enumeration and re-point `FullScope.lean::W4Fragment`'s
  `wsBare` at a `declaredWildcardShapes`, because the corrected list otherwise falsifies the
  audited `FullScope.lean::sxThruDerived_wsBare_holds_but_usWild_fails`.

  ★ **LANDED 2026-09-14h (`P6` stage 1) — the enumeration gap above is CLOSED in the shipped
  model.** `GraphIndex/ReconcileStars.lean::wildcardShapes` is now
  `declaredWildcardShapes ++ throughShapes` and models both of `derive_schema_info`'s passes;
  `W4Fragment.wsBare` reads pass 1 so the fragment is unchanged in size. The paragraphs above
  are kept because they are the diagnosis, not the status — read them for the mechanism.

  **What the fix does NOT do, stated plainly: it is INERT on today's fragment, by
  construction.** `W4Fragment.ttuStarFree` excludes exactly the stores in which a
  star-tupleset through-shape could be `coveredFn`-true, and that is now a THEOREM rather
  than an observation — contrapose
  `GraphIndex/ReconcileStarsComplete.lean::coveredFn_declared`, whose conclusion tightened to
  `declaredWildcardShapes` in the same change, and a through-shape that is not separately
  declared is never covered here. So stage 1 buys FIDELITY (the model now says what the code
  does) and unblocks part (iv); it changes no answer at any schema/store pair inside the
  present fragment. The divergence store that produced this entry was always outside it.

  ⚠ Two representation divergences from Python remain, and as of **2026-09-14i they are
  MEASURED rather than asserted** (the line here previously said "unchecked"). Python's shape
  set is a `frozenset` rendered `sorted(...)` at
  `src/zanzibar/graphindex/processor.py::DeltaProcessor.__init__`, so (a) a shape produced twice appears
  twice in the Lean list and once in Python's, and (b) the two orders differ.

  * **Both are REACHABLE on a schema the compiler ADMITS**, which is what makes them
    divergences rather than a docstring. `GraphIndex/ReconcileStars.lean::ShapeRepresentationWitness.Sdup`
    — two relations restricted to the same type, one permission reached through two parents —
    has FIVE entries in the Lean enumeration where Python returns three, starting with a
    different one; pass 1 duplicates on its own, so `wildcardShapes`' cross-pass `filter`
    removes only cross-pass repeats. Pinned by `decide`
    (`::ShapeRepresentationWitness.wildcardShapes_diverges`), and the Python side of the same
    witness is `formal/probes/p6_shape_representation_2026-09-14.py` (rc=0). The CONTENT
    agrees at both witnesses — it is only the representation that differs.
  * **Both are INERT, and that is now a kernel result, not a census.** Two sabotage arms,
    each rebuilding the full 1089-module development: `wildcardShapes := (declared ++
    through).dedup` and `wildcardShapes := (…).reverse` both build **GREEN** once the three
    membership lemmas are re-proved. So no consumer anywhere in the development is sensitive
    to multiplicity or to order. (With the witness pins IN, each arm gives `decide`-level
    CLAIM reds — `GraphIndex/ReconcileStars.lean::ShapeRepresentationWitness.wildcardShapes_diverges`
    on both, plus its control
    `GraphIndex/ReconcileStars.lean::ShapeRepresentationWitness.wildcardShapes_agrees` on the
    reverse arm — so the pins catch the change that the rest
    of the tree cannot see.)
  * ⚠ **The old stated REASON was wrong in letter and is corrected on the definition**: "the
    list is read only through `∈` / `filter` / `any`" is false at
    `FullScope.lean::sxThruPlain_gains_same_through_shape`, which compares two `throughShapes`
    lists by structural `=`. That site is safe for a different reason — closed terms
    discharged by `decide`, so it fails loudly. The four conditions that actually carry the
    inertness are listed on `GraphIndex/ReconcileStars.lean::wildcardShapes`; a consumer breaking any of them must
    canonicalise at the source.

  ★ **The durable half of the fix is not the enumeration, which was one line, but that
  nothing in the tree could previously SEE it wrong.** Python's second loop had two
  independent Lean transcriptions — `GraphIndex/UsStarWrite.lean::Schema.isStarTuplesetThrough`
  (2026-08-14) and, absent, the list — in modules that cannot import each other.
  `GraphIndex/TtuStarWide.lean::mem_throughShapes_iff_isStarTuplesetThrough` now pins them
  equal, so breaking either one reddens the gate.

  **Not a Python bug, and that was checked first-hand rather than argued**: the same
  schema, store and seven queries run through `tests/parity.py::ParityEngine` (graph index
  + both `SetOps` + the independent oracle, unanimity asserted internally) came back
  UNANIMOUS on every one. That measurement is now a gated pin, not a probe —
  `tests/test_p6_phantom_subject.py`, with non-vacuity arms refusing the 3-way degrade and
  asserting the phantom is really absent from the index, and a recorded sabotage table
  whose `S1` (make Python's userset arm require a materialised node, i.e. adopt the Lean
  model's reading) reds it. Same CLASS as the entity-middle boundary above: increment B
  owes nothing here, and closing it would mean giving the Lean model a symbolic derived
  read, which is a project, not a step.

  **TK144 (2026-10-17), narrowed by `TK-356` (2026-12-27):** the PUBLIC read of a concrete
  userset subject at a derived relation reaches the residue wherever the self-relation cannot
  move the key, and evaluates the plan elsewhere (§7.5). `tests/test_p6_phantom_subject.py`'s
  S1, transplanted to the residue arm (S13), is RED again; the same edges-alone reading on the
  read-time branch (S14) is inert there (that module's docstring, re-run 2026-12-27).

* **★ The STRATUM-2 reader gap: `checkFn` under-reads a derived relation at a userset
  subject where `check` does not (added 2026-09-13b, `P6` step 2).** The step-1 probe's
  tier-2 guard was false in all eight arms of its 2026-09-12 predecessor, which made tier 2
  measure nothing; the diagnosis is that **8** failures at the plain leg halve to **4**
  under bridging, and those 4 are not a bridge question at all. All four are the
  stratum-2 relation only — never the stratum-1 one — at userset subjects, with
  `GraphIndex/ReconcileWrite.lean::GraphState.checkFn` reading `false` while
  `GraphIndex/State.lean::GraphModel.check` and `sem` both read `true`. So at the bridging
  CEILING the two Lean-side readers disagree with each other, and the proof-side one is the
  wrong one.

  Recorded here rather than fixed because it is a gap between two *model* readers, with no
  Python counterpart to be unfaithful to: Python has one read path
  (`src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_derived`; since TK144, 2026-10-17, with a
  read-time branch for a concrete userset subject, §7.5) and the parity suite pins it. It
  bounds what a `P6` step-3 restatement may claim —
  `GraphIndex/CascadeStrataSettle.lean::writeLeg_sem_stable2`'s tier is the one that
  consumes `checkFn` at exactly these keys, so a step-3 proof must not route a stratum-2
  userset-subject obligation through `checkFn` and call it settled.

* **★ THE LIVE WRITE LEG STILL DOES NOT BRIDGE — the bridged twins exist and nothing calls
  them (added 2026-09-13d, `P6` step 3a).** This is the largest standing model≠code gap on
  the write path, and it is stated here so that the existence of the twins cannot be
  mistaken for their being live. `src/zanzibar/graphindex/wildcard.py::WildcardIndex._add_tuple_trusted`
  resolves both endpoints, then runs `_ensure_bridges(subject)` and `_ensure_bridges(obj)`,
  and only then `add_edge_by_id`; on the retract side `src/zanzibar/graphindex/wildcard.py::WildcardIndex._remove_tuple_trusted` runs
  `remove_edge_by_id` then `_maybe_remove_bridges` on both endpoints. The Lean live legs —
  `GraphIndex/Cascade.lean::GraphState.writeLoggedOne` and `::GraphState.removeLoggedOne`,
  and the unlogged `GraphIndex/LeafRules.lean::GraphState.writeRulesRaw` — do **none** of
  that; they are bridge-free folds, which is exactly why `FullScope.lean::W4Fragment` still
  carries the un-widened `ttuStarFree` field.

  What step 3a added is the faithful twin of each, **additive and inert**:
  `GraphIndex/UsStarWrite.lean::GraphState.bridgePre` / `::GraphState.writeBridgedOne`
  (unlogged), `GraphIndex/Cascade.lean::GraphState.bridgePreLogged` /
  `::GraphState.releasePostLogged` (logged), plus the hinge
  `GraphIndex/Cascade.lean::bridgePreLogged_evalEq` that keeps the logged and unlogged legs
  `EvalEq` once both bridge. Their only evidence is `decide` pins
  (`GraphIndex/UsStarWrite.lean::BridgedWriteWitness.bridged_creates_the_bridge`,
  `GraphIndex/Cascade.lean::BridgedLegWitness.prologue_emits`) and a recorded 11-mutation sweep — **the
  ten-phase gate is blind to all of it** until `P6` step 3b re-points the live legs.

  One deliberate NARROWING inside the twin, recorded rather than left to be discovered:
  `writeBridgedOne` runs only `ensureInBridges` (the subject-wildcard IN-bridges), where
  Python's `_ensure_bridges` also does `_ensure_own_bridges`' out-bridge arm and
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_entity_middles`. On this fragment both are inert (no object wildcards, nothing
  crossable — see the entity-middle entry above), and keeping them out means a step-3b
  divergence is attributable to one mechanism.

### 7.4 Pre-existing entries (carried forward)

* **~~`affectedKeys` omits the LeafFamily own-key branch~~ — RESOLVED 2026-07-20c.**
  `affectedKeys` (`Cascade.lean`) carries BOTH branches **of the two channels it
  models** (wording corrected 2026-07-26, §7.1): the **LeafFamily own-key
  branch** (a `leaf=true` raw write/remove on a derived key dirties its OWN key)
  and the **DerivedFamily fan-out** (`_fan_out via='computed'` — a `leaf=false`
  reconcile emission fans out to computed-operand readers only, never
  re-dirtying its own key: the fence that lets the cascade quiesce). The
  discriminator is the `Delta.leaf` tag, because the collapsed model lands both a
  raw Direct-arm seed write and a reconcile emission at the same `objNode ⟨o⟩ R`.
  **★ House-rule-2 finding (2026-07-20c):** the earlier session's proposed naive
  branch (`isDerived ⇒ dirty own key`, keyed on ANY delta) was ATTACK-KILLED as
  unfaithful — it would re-dirty reconcile emissions' own keys (which Python's
  `_fan_out` never does), breaking quiescence (`runCascade_no_abort`/
  `cascade2_drains` empirically fail). The faithful fix is the provenance tag.
  The ComputedOnly scope is unaffected. This unblocked the Direct-arm widening
  (`reachedByW3d2C_settled_d`/`graph_correct_w3d2_d`).
* **Scoped removes (decision 6 — resolved/scoped 2026-07-19; scope statement
  corrected 2026-07-26).** The chain carries a `remove` constructor on
  `ReachedByW3d2`/`C`/`E` (2026-07-19f), gated by `GraphIndex/Exec.lean::removeGateB` on
  removing a validly-stored tuple (`t ∈ T`) **from a drained prior state
  (`cascadeKeys = []`)** with the pre-remove store's `StoreValidRules` /
  `BareStarStore` / `TtuStarFree` / `htermT` disciplines carried. T2a/T2b
  (`graph_reached_inv`/`graph_correct`) cover retraction at that scope, and the
  driver DRIVES removes end-to-end via `graphRunOps` / zcli `"ops"` (2026-07-19,
  `5a35ec3`); its honesty theorems make every printed verdict equal `sem` over
  the op stream, differential-gated at answer level by
  `test_conformance_remove_graph.py`.
  **Correction (2026-07-26, `ZT-P4-2c`):** this bullet used to claim the scope is
  *"exactly Python's behavior (`TupleSource.remove` rejects a not-present
  tuple)"*. That argument covers the `t ∈ T` conjunct **only**. The
  drained-prior-state conjunct is a genuinely stronger requirement that
  `TupleSource.remove` does not impose, and the **batched** apply schedule
  (`src/zanzibar/store/apply.py::advance_index` under `Store.catch_up` /
  `build_index`) routinely violates it. Presence ≠ drained-ness. See the §6 row
  note.
* **Fixed two rounds.** `runCascade2` always runs 2 rounds; Python runs
  `len(self.compiled.strata)`. Same drained fixpoint at ≤2 strata (T5, modulo the
  `_bumped` caveat in §7.1 **and, since 2026-09-17, the `TK73` caveat: the Python's
  round loop is followed by a settle-and-assert pass that `runCascade2` has no
  counterpart for — the budget is the same, the terminal check is not**); ≥3 strata
  are outside the fragment (`hLU2`
  attack-confirmed load-bearing). Note `ZT-P4-4`: **no corpus in this harness
  exceeds 2 strata**, so Python's ≥3-stratum path is exercised by nothing here.
* **Fragment surplus.** Python accepts more than `W4Fragment` (non-`ComputedOnly`
  derived leaves — `Direct`/TTU arms under a boolean, object-wildcard tuples,
  wildcard usersets over untainted relations, arbitrary strata). Union- and
  computed-ROOTED derived defs are NO LONGER surplus — they entered the fragment
  2026-07-17 (next bullet). The Phase 6 attack probe (2026-07-12k) found NO
  behavioral divergence on the object-wildcard corpus — that exclusion is
  proof-scope, not observed disagreement (`corpus.py` note). **Caveat kept
  visible (`ZT-P5`):** that same inference — "fragment exclusions are proof-scope,
  not behavioral" — was drawn from CHECK-level evidence in 2026-07-12k and then
  **failed at STATE level on 2026-07-17** (next bullet). The object-wildcard
  corpus has never been probed at state level.
* **Root-boolean fragment widening + the taint-filter faithfulness fix
  (2026-07-17).** `W4Fragment.rootB`/`RootBoolean` (which restricted derived defs
  to an `inter`/`excl` ROOT) was DELETED — the shape condition is `ComputedOnly`
  alone, so union- and computed-rooted derived defs (`approver := viewer or
  admin`, `approver := viewer`) are inside the proved scope. **No Python change.**
  Landed with a **model-faithfulness fix**: `schemaRewrites` was unfiltered, so at
  a union-rooted derived R-node the union arm materialized a transient fanout
  edge; with a USERSET-subject stored tuple matching that arm the stale fanout
  edge SURVIVED to the drained Lean state — a real Lean-model-vs-Python state
  divergence (found by probe). The taint filter (`S.defs.filter (!isDerived …)`,
  `GraphIndex/RulesWrite.lean::schemaRewrites`) is the faithful mirror of the tainted-key
  skip in `src/zanzibar/schema/compiler.py::compile_ruleset` (§4 row), and the
  `taint_union_userset_arm` state corpus pins the stale edge's absence.
* **~~No leaf-family split~~ — RESOLVED 2026-09-05** (leg 7 step 4c-ii + step 7, "the
  flip"). The model's rule-routed logged write now folds the LEAF-routed closure, so the
  `<rel>.<i>` rows the body below describes are MODELLED rather than projected away, and
  projection **P6** is retired — the P6 cite at the end of this entry is HISTORICAL. The
  live pin at that position is the state gate's own comparison of those rows. Original
  body, 2026-07-12, kept verbatim: The model reads raw boolean defs (`ComputedOnly`
  leaves); Python's compiler splits derived storage onto `<relation>.<index>`
  leaf families. **State-gate correction (2026-07-12):** an earlier note claimed
  "on ComputedOnly defs there are no storage leaves, so the shapes coincide" —
  that holds only for `storage=True` leaves. Even on ComputedOnly defs the
  compiler creates `storage=False` CLOSURE leaves and `RuleSet.apply` routes
  copies of the untainted operand writes onto them (an `editor` write also lands
  on `viewer.0`), so the SQL edge state carries `<rel>.<i>` rows the model never
  has. The read shapes still coincide, and the state gate projects the class out
  explicitly (`extractor.py` P6, keyed on the reserved `'.'`). Schemas needing
  genuine storage leaves (`Direct`/TTU arms under a boolean) remain outside
  `computedOnly`.
* **Out-of-fragment `upos`-lift and node-flag lifecycle (2026-07-17).** Two
  processor changes added paths the Lean reconcile model (`ReconcileStars.lean`,
  §5) does not describe, both **outside `W4Fragment`**.
  (a) The reconcile's list of subjects
  (`src/zanzibar/graphindex/processor.py::_SetContext`) lifts a
  referenced tainted relation's residue `upos` (edge-free userset-shaped
  memberships, P4/D2) for the `derived-computed` and `derived-userset` leaf kinds,
  extending the X4b TTU lift (2026-07-13). The lift only *widens* the candidate
  set (membership still decided by `plan.check_fn`) and reads strictly-lower-stratum
  residues — no new cascade rounds. In-fragment runs never produce the activating
  state.
  (b) The **node-flag lifecycle** gained a state-functional `implicit`-flag rule —
  promote-on-record (`src/zanzibar/graphindex/processor.py::DeltaProcessor._record_answers` step 2d,
  for whole-object and named passes) + a demote-on-release exception to core's "explicit is
  sticky" (`src/zanzibar/graphindex/processor.py::DeltaProcessor._demote_released_node` on the
  survive paths of `::DeltaProcessor._gc_subject_node` /
  `::DeltaProcessor._gc_public_node`). Node `implicit` flags are
  **projected out** of the state gate by the extractor (P5), so this convergence
  is invisible to the gate by construction — the differential matrix + hypothesis
  add/remove-restoration net it instead. The bulk build promotes likewise
  (`src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._build_boolean`). Details: `docs/spec-deviations.md` 2026-07-17.
  (Same-session reg13: `RuleSet.apply` now raises on a raw write matching no
  declared restriction instead of silently dropping it — this only *tightens*
  admission toward the `matchDecl` guarantee `GraphAdmission` already assumes; no
  §3 row change.)
* **Multi-instance scheduling is OUT-OF-MODEL (2026-07-23).** HA support added
  instance-local set engines synced by tailing the log — locks
  (`src/zanzibar/store/source.py::TupleSource._lock_source`), per-`Session` state, and
  catch-up cadence (`::TupleSource.catch_up_evaluator` /
  `src/zanzibar/setengine/engine.py::SetEngine.apply_logged`). Since TK-390 (re-read 2026-12-28)
  the catch-up first rebuilds when a row it tailed was rolled back; the replay is unchanged.
  **No Lean change needed**, for
  three reasons. (a) The set-engine Lean layer (§2) models the evaluator as a
  **pure function of a store**, and a lagging replica's state is the fold of an
  admission-validated log **PREFIX**; every such prefix is itself a valid store,
  so T1 applies pointwise per prefix — "correct as of log id W". (b)
  `apply_logged` replays the exact `::SetEngine._apply_add`/`::SetEngine._apply_remove` sequence
  `::rebuild()` performs, so **no modeled algorithm changed**. (c) The source-lock
  write discipline is precisely what **PRESERVES the formal layer's standing
  premise** that a store's log is a single serial admitted-op sequence.
  **Caveat kept visible (`ZT-P5`):** the 2026-07-23 fix closes an explicitly
  **PostgreSQL-only** hazard; CI runs SQLite, so every mechanism it relies on is
  reasoned about, not CI-tested, and Phase 7 (TLA+ for concurrency) is not
  started.
* **TK-361 (2026-12-26): the set engine's view by object is unmodelled, derived state.**
  `src/zanzibar/setengine/objectview.py::ObjectView` holds the stored tuples a second time,
  as rows of objects per subject, for lookups. `src/zanzibar/setengine/engine.py::SetEngine._apply_add` /
  `::SetEngine._apply_remove` change it in step with the rest once it is built
  (`::SetEngine._object_view`), so the statement above about `apply_logged` still holds.
  It holds no verdict and no modelled definition reads it. Pinned by
  `tests/test_tk361_object_view.py`: equal to the rows after every write, rollback,
  savepoint, rebuild and catch-up.
* **TK-358 (2026-12-26): `SetEngine.lookup` and `.lookup_bitmap` no longer walk and check.**
  `src/zanzibar/setengine/engine.py::SetEngine.lookup` asks
  `src/zanzibar/setengine/evaluator.py::Evaluator.lookup` over the view, the evaluator the
  bitmap engine's lookup already used. Neither is modelled, and no Lean definition described
  lookup's candidate generation before (the P1 and N17 entries below). The walk they replace,
  `src/zanzibar/setengine/engine.py::SetEngine._lookup`, stays as the tests' referee with
  `::SetEngine._lookup_check`; where those entries say "`lookup`", read `_lookup`. Pinned by `tests/test_tk361_object_view.py` (oracle, walk and `check`, both `SetOps`) and
  `tests/test_lookup_oracle.py`.

### 7.5 The implicit userset self-relation (TK144, added 2026-10-17)

The reflexive read is modelled (`GraphIndex/SelfRead.lean`) and proved equal to `semR` on
the fragment. Four places where the model is deliberately not the code, each harmless on
every state the theorems cover:

1. **The `w_any` seed-shape probe.** Python counts a seed SHAPE's `w_any` probe (a seed
   relation `r1` other than the subject's own) only when the subject's entity is witnessed
   (`src/zanzibar/graphindex/wildcard.py::WildcardIndex._entity_has_witness`, the graph twin
   of the oracle's `instances`), because the oracle reaches `T:o#r1` through a `[T:*#r1]`
   grant only by instance expansion. The model's seed part is the BASE read per seed
   subject, whose `w_any` probe is unconditional. They differ only on a userset-wildcard
   shape, which `W4Fragment.wsBare` / `bareStar` exclude; the Python half is pinned by the
   oracle-referenced suites, not by a theorem.
2. **Leaf seeds.** Python's seed table (`src/zanzibar/schema/compiler.py::_self_seed_table`)
   names compiled leaf predicates (`nb.0` is a seed of `viewer` when `nb: viewer but not
   banned`), because the derived read probes leaf families. The model reads the public
   operand instead, the abstraction `GraphState.checkFnR` already makes for the reconcile.
3. **Direct arms of a derived definition.** Python probes the arm's storage leaf; the model
   evaluates the arm over the EMPTY store. On the fragment the arm is bare
   (`W4Fragment.directArmsBare`), so for a userset subject both are false on every store
   (`GraphIndex/SelfRead.lean::directLeaf_bareArms_userset`).
4. **The residue stays non-reflexive.** The reconcile, the invariants, I9 and the bulk
   builder evaluate with `reflexive=False`, so the residue and the canonical state are the
   pre-TK144 ones, `test_conformance_state.py` and the Lean reconcile model are unchanged,
   and `sem` is the semantics the residue realises. Lookups, which list implicit usersets
   through the key channel (`LookupResult.implicit_keys`), have no Lean model, as before.
5. **A userset reads the residue where the self-relation cannot move the key (`TK-356`,
   2026-12-27). The model does not.** `GraphModel.checkRAux` evaluates a derived definition
   for every userset subject. `src/zanzibar/graphindex/wildcard.py::WildcardIndex._check_derived`
   evaluates it only on the subject's own object and on the keys
   `src/zanzibar/schema/selfmoves.py::UsersetMoves.moved` names; on every other key it reads the
   stored `(stars, neg, upos)`. The two agree if the self-relation cannot change the answer on an
   unnamed key. That claim is **NOT proved in Lean** and nothing in `formal/` checks it. It is
   argued from the oracle (docs/evidence/tk356-stored-group-answers-2026-12-27/check/README.md)
   and tested by `tests/test_tk356_group_reads.py` (an exhaustive two-type family, random schemas,
   the oracle with and without the rule). A wrong analysis serves a stored answer that lacks an
   exclusion or a grant. PROVISIONAL: log now, prove later.

### 7.6 The un-widened `W4Fragment.ttuStarFree` (part (iv)) — a standing model-scope limit (TK-306, added 2026-12-06)

This is the declaration that the rows above (the 7.3 part-(iv) bullet and the `TtuStarFreeW`
map row) point here. It is a **fragment boundary, not model drift**: the model is faithful on
what it covers and silent on the rest.

* **What the fragment leaves out** (first-hand READ 2026-12-06: `FullScope.lean::W4Fragment`,
  `GraphIndex/RulesBareStar.lean::TtuStarFreeW`, `GraphIndex/TtuStarWide.lean::ttuStarFreeWB_iff`).
  `FullScope.lean::W4Fragment`'s `ttuStarFree` field is still the NARROW predicate: it
  excludes every store holding a star-subject tuple that matches an untainted TTU rewrite arm
  (the narrow predicate ranges over `schemaRewrites S`, which drops tainted arms; under a
  tainted owner key it is vacuous and the store leaves `W4Fragment` at `computedOrDirect`
  instead), i.e. the **star-tupleset TTU shape** (`parent: [folder:*]` read through
  `x from parent`, whose through-shape `(folder, x)` Python bridges in). Every headline graph-index
  theorem carries the field, so none of them says
  anything about a store of that shape (the set-engine model is proved on that shape by
  `Zanzibar.setEngine_correct`, so only graph/set agreement there rests on tests). The widened predicate exists and is decidable
  (`GraphIndex/RulesBareStar.lean::TtuStarFreeW`, `GraphIndex/TtuStarWide.lean::ttuStarFreeWB_iff`)
  but is **NOT WIRED** into `W4Fragment`.
* **What the Python does there: it serves the shape, UNPROVEN** (first-hand READ 2026-12-06 of
  the symbols named). The shape is accepted by both parsers, and evaluated by both backends
  unless its TTU target is a derived relation, which the graph compiler refuses
  (`UnsupportedByGraphIndex`, the `REFUSED SHAPE` block on a star tupleset whose TTU target is
  derived, in `src/zanzibar/schema/compiler.py`). Where accepted,
  `src/zanzibar/schema/compiler.py::derive_schema_info` derives the through-shape in its
  second loop and
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_bridges` builds the in-bridge;
  agreement between the graph index and the set engine rests on differential tests and the
  oracle only. It is not silent to the user:
  `src/zanzibar/schema/compiler.py::unproven_extensions` lists it as `star tuplesets ...` and
  `src/zanzibar/schema/compiler.py::_warn_unproven_extensions` raises
  `src/zanzibar/schema/compiler.py::UnprovenExtensionWarning` on every construction path
  (`tests/test_unproven_extension_warning.py`; since `TK-313` it also warns for any schema
  outside `W4Fragment`, `tests/test_out_of_fragment_warning.py`). Kept by user decision 2026-09-26 (`ASK-2`:
  wildcard extensions beyond OpenFGA are kept, unproven).
* **Why it stays un-widened: PARKED, not refused** (first-hand READ 2026-12-06 of `TK-277`'s
  Log and `docs/p6-step4prime-scout-2026-09-15.md` § "Ordered sub-steps for 4′"). Widening is
  `TK-277`. Part (ii)'s bridge on the leaf-routed write path is landed (`P6` step 3b is
  complete, `TK-277` Log 2026-09-14e), so the precondition is met. What is left is part (iv)
  itself, the ten-step 4′ plan in that scout doc (stopped before its step 1), and the
  fragment-widening queue behind it (`P25`, `P15`, `P16`, `P4`, `P21`). The OWNER parked it
  (`NOW` to `LATER`, 2026-09-15d, owner decision) after being shown that cost. A later agent
  re-rank moved it to `SOMEDAY` (2026-11-20a, not an owner call). Widening would also make
  the fragment wider, against the goal "honest and legible, not wider". It is not a bug and
  not a divergence: where the two backends were to disagree on such a store the default stays
  that the Python is wrong (CLAUDE.md § Who decides), and the oracle is the referee, not the
  proof.
* **Consequence for a reader** (REASONED). "Proved" in this map never covers a star-tupleset
  TTU store; this entry is the standing declaration until `TK-277` is resumed.

### 7.7 A `.ttu` arm inside a derived def: the TTU-widened driver (`TK-149`, added 2026-12-11)

* **What was wrong** (first-hand READ 2026-12-10, spike `claude-code/claude-fable-5-2`). The proved
  chain's derived reconcile enumerates candidates only through `GraphIndex/ReconcileCorrect.lean::computedRefs`,
  which is `[]` on `.ttu`, and `GraphIndex/Cascade.lean::affectedKeys` schedules a key from a delta's own
  node only, never from a leaf in its reach cone. So a subject reaching a derived def only through a
  `from` arm was never a candidate, and a grant landing after its parent tuple never scheduled the key.
  Inside `W4Fragment` that is unobservable (`computedOrDirect` bans the shape); off it the driver
  under-reported (§0, the 2026-08-14 example). Fail-closed, but a model of something other than the
  shipped code.
* **What is modelled now.** `GraphIndex/TtuDriver.lean` is a parallel chain; no existing definition,
  statement or proof was edited (`Cascade.lean`, `CascadeStrataEnum.lean`, `Exec.lean` untouched).
  Candidate sources: `GraphIndex/TtuDriver.lean::ttuLeafConcretes` (pure TTU members: the nodes reaching
  the def's TTU-bearing closure leaf, twin of the `closure` leaves of
  `src/zanzibar/graphindex/processor.py::_SetContext`) and `GraphIndex/TtuDriver.lean::derivedTtuCands` (TTU target derived on the parent type:
  the nodes reaching the parent's target node, the parent's residue row and the from-chain subject, twins of
  the `derived-ttu` leaves of `src/zanzibar/graphindex/processor.py::_SetContext` and of `src/zanzibar/graphindex/processor.py::DeltaProcessor._from_chain_keys`). Scheduling:
  `GraphIndex/TtuDriver.lean::ttuKeysOf` (the leaf-cone own key, the tupleset feeder and the target feeder;
  twins of the `LeafFamily` arm of `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`, `tupleset_feeders` and
  `target_feeders` / `src/zanzibar/graphindex/processor.py::DeltaProcessor._fan_out`), appended by `GraphIndex/TtuDriver.lean::affectedKeysT`.
  Candidates and scheduling land together: with candidates alone a grant REMOVAL left a stale public edge
  (spike v1, fail-open). The pointer the `GraphIndex/Cascade.lean::affectedKeys` docstring lacks ("channels this model
  does NOT carry: ... `tupleset_feeders` / `target_feeders`") lives here, not there, because editing
  `Cascade.lean` rebuilds the whole cascade chain: `affectedKeysT` now carries those two.
* **What is proved.** Equality to the proved driver on every schema whose derived defs are
  `ComputedOrDirect` (`GraphIndex/TtuDriver.lean::graphRunAuxT_eq`, `GraphIndex/TtuDriver.lean::graphRunOpsAuxT_eq`,
  `GraphIndex/TtuDriver.lean::drainedBT_eq`; the premise is `W4Fragment.computedOrDirect`, no induction over states), hence the
  capstones `GraphIndex/TtuDriver.lean::graphRunT_check_eq_semR`, `GraphIndex/TtuDriver.lean::graphRunOpsT_check_eq_semR`, `GraphIndex/TtuDriver.lean::graphModeAnswersRT_eq_semR`
  under the TK144 premises, statement-pinned (`formal/conformance/statement_pin.py::HEADLINE`) but not in
  `verify.sh::HEADLINE_AUDITS` (PROVISIONAL, keeps `audited_closure.txt` unchanged). Off the fragment the
  T job is still VALID (`GraphIndex/TtuDriver.lean::w3cJobValid_enumJob2DT`, `GraphIndex/TtuDriver.lean::enumJob2DT_negCands_subset`, unconditional).
* **What is only tested.** Off the fragment the T-driver's state is compared with Python's on 33 shapes (2026-12-25):
  `formal/conformance/test_conformance_tk149_ttu_derived.py` (18 add-only fixtures, 10 op streams, four of them `TK-349`'s scope cases, a
  Python-side from-chain sabotage) and the five `TK132` fixtures
  (`formal/conformance/test_conformance_tk132_leaf_rows.py::test_public_rows_and_residues_equal`). Edge
  SETS and residues, not multiplicities (§7.2 item 6, inherited: one copy per re-evaluation of the subject). DW-1 (no rc for out of the
  fragment) stays open.
* **Not modelled** (recorded, not hidden): star tupleset parents (`GraphIndex/TtuDriver.lean::ttuParents`
  skips them; the `star_parent` fixture is positively pinned with one only-Lean bridge edge, a
  pre-existing difference outside `TtuStarFree`); more than two cascade rounds (`runCascade2T` is two
  rounds, like `runCascade2`); Python's subject-GC residue rescan in `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys`;
  object wildcards and wildcard usersets on a TTU target. Detail and probe record:
  `docs/tk149-lean-ttu-in-derived-2026-12-10.md`.

## 8. Keeping the model in sync when optimizing the Python (READ THIS before perf work)

The theorems are about the **Lean models**, which are *algorithm-twins* of the
Python (this whole table). A proof only means something if the Lean definition
still describes the algorithm the Python actually runs. So, when optimizing:

* A **behavior-preserving micro-optimization** (same algorithm, faster) needs no
  Lean change — the differential matrix / hypothesis / conformance gates are the
  net that it didn't change observable answers.
* An optimization that **changes the modeled algorithm** (a new candidate-pruning
  rule, a different cascade order, a restructured closure/residue update, a new
  fast path with its own logic) means the Lean definition it maps to (see the
  rows above) now describes *dead code*. **Update the corresponding Lean model to
  match, and re-run `formal/verify.sh`** (phased per
  [`docs/gate-runbook.md`](../docs/gate-runbook.md) §2; the one-shot blows the
  agent command cap) — otherwise the proof silently verifies an algorithm you no
  longer ship. If the new algorithm is hard to model, that is a signal to keep
  the old one behind the model, or to widen the model deliberately (a real formal
  task, not a silent drift). Either way: never let the code and the model diverge
  unrecorded — if you must ship ahead of the model, log it in §7.
* **A correctness fix can also move Python TOWARD the model.** When it does, say
  so and say why nothing became dead code (see the `ZT-P0-1` entry that opens
  §8.1) — that is the same bookkeeping obligation, discharged in the other
  direction.

### 8.1 Logged changes with no Lean impact (each with its reason)

* **The dependents of a changed block are read together (`TK-401`, 2026-12-28). No Lean change.**
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._scc_wake` reads ahead, a chunk of keys
  at a time, what `::DeltaProcessor._scc_dependents` then answers from; the keys that wait are
  the same. It is in the solve of a recursive component, which has no Lean model (7.3, `TK-312`).
  `src/zanzibar/graphindex/wildcard.py::WildcardIndex._write_people` checks the names of one of
  the stored subjects it writes, not of each: the model has no name charset. Net:
  `tests/test_tk401_batched_dependents.py`.
* **Stored rows are read as columns, not ORM objects (`TK-400`, 2026-12-28). No Lean change.**
  `src/zanzibar/setengine/engine.py::SetEngine.rebuild`, `src/zanzibar/store/source.py::log_rows`,
  `src/zanzibar/store/build.py::_materialise`, `src/zanzibar/graphindex/outbox.py::drain_deltas`,
  `src/zanzibar/graphindex/core.py::ReachabilityIndex._node_facts` and `::ReachabilityIndex._stored_node_ids`
  select the same rows in the same order; only the Python object that carries them differs.
* **★ `ZT-P0-1` — the N3 `_keys_referencing` elision WITHDRAWN as unsound
  (`src/zanzibar/graphindex/processor.py`, 2026-07-26). A correctness fix that REDUCES model
  divergence.** The processor used to short-circuit
  `::DeltaProcessor._keys_referencing` to `[]` on schemas whose every leaf kind
  sat in a `_RESIDUE_LOCAL_LEAF_KINDS = {'closure', 'derived-computed'}`
  whitelist (via a `_cross_object_recordings_possible` flag), so
  `::DeltaProcessor._residue_references` returned `False` unconditionally and
  `::DeltaProcessor._gc_subject_node`'s guard stopped protecting recorded nodes. That was an
  **authorization escalation** (a dangling residue `upos` id surviving rowid
  recycling ⇒ a false ALLOW). **Both the flag and the constant are gone;
  `_keys_referencing` became UNCONDITIONAL** — it answers on every schema, with no
  leaf-kind gate (it scanned every residue row to do so until the 2026-08-14 entry
  below replaced the scan with an index; the *unconditional* part is the load-bearing
  half and is unchanged) — and a "N3 WITHDRAWN — DO NOT
  RE-INTRODUCE" block at the top of `processor.py` records the precise property
  (P) a future whitelist would have to re-establish, and why the safe residual
  set is empty.
  **Formal disposition (verified, not assumed): nothing is owed to the Lean
  side.** Grepping `lean/ZanzibarProofs/` for `_keys_referencing` /
  `keysReferencing` / `residue_references` / node-GC surfaces returns **zero
  definitions** — `ReconcileDiff.lean` and `Cascade.lean` state outright that
  *"node GC is a modeled-away optimization"*. So **no Lean definition ever
  described the elided code**. The model has never had an elision; removing
  Python's moves the implementation **toward** the model, not away from it.
  Consequently: no Lean definition became dead code, no widening is owed, and no
  §7 divergence closes (the *unmodeled node-GC region* itself remains a
  divergence — now listed explicitly in §7.3, since the bug lived inside it).
  **Regression pin: `tests/test_reg14_residue_gc_elision.py`** (the reproduction
  plus the elision-disabled control, ported from the session scratchpad's
  `n3_FINAL.py`). Related: `ZT-P0-2` corrected the false "UNREACHABLE" comment on
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subjects`'s userset
  branch (since 2026-12-24 part of the one dead-node barrier there) and gave that branch an
  escalation to the full reconcile — see the cheap-path entry in §7.1, which is
  where that change is recorded as a model gap.
* **★ The residue reverse index — the residue-reference scan replaced by a maintained reverse
  index (`src/zanzibar/graphindex/`, 2026-08-14). A perf fix inside the same unmodeled region.**
  The entry above left `_keys_referencing` scanning every `Residue` row of the
  store; that scan was measured at ~15 µs/row and quadratic under churn
  (`docs/spec-deviations.md` 2026-07-29b), and became an indexed seek on a maintained
  reverse index, written by `src/zanzibar/graphindex/overlay.py::Overlay._send_records` from what
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._store_residue` leaves (plus the offline
  `bulk_build.py` path); since 2026-12-29 (`TK-372`) that index is the two sets of the `TK-382`
  entry above, not a row table. Re-measured then: the lookup is FLAT in the residue count where
  it was linear.
  **Formal disposition (verified, not assumed): nothing is owed to the Lean side**,
  for the same reason and by the same grep as the entry above — the node-GC region
  has no Lean counterpart at all (§7.3), so no definition described the scan and
  none became dead code. Two things were checked rather than assumed:
  (i) the §7.3 anchor list names `_any_residue_reference`, `_keys_referencing` and
  `_residue_references`, so all three names were **deliberately kept** — renaming
  one would fail `verify.sh` step 4d; (ii) the reverse index is not added to the state
  gate, because `formal/conformance/extractor.py` names its tables explicitly and
  its contents are a pure function of `Residue.neg`/`upos`, which the
  gate already compares. It is therefore **not** a new projection: there is no
  independent state being dropped. The function is pinned by a new I6 clause that
  decodes the JSON directly (deliberately not a mirror of the index).
  **Pins: `tests/test_residue_ref_index.py`** (12 tests, incl. the offline path and
  the delete-branch orphan case, with the sabotage evidence in its docstring).
* **★ Same-day guard hardening — admission/guard level, below the model's
  abstraction (2026-07-26).** Three fixes from the same review changed no modeled
  algorithm and need no Lean change:
  * **`ZT-P1-2`** — the load-bearing safety `assert`s in `src/zanzibar/graphindex/core.py` and
    `src/zanzibar/graphindex/processor.py` became explicit `raise InvariantViolation` (so they
    survive `python -O`); `core.py` now imports `InvariantViolation`. The
    conditions checked are unchanged; only their survival under `-O` changed.
    Modeled write admission (`GraphIndex/Write.lean::GraphState.admitEdge`) is a *decision
    procedure* — it says which writes are accepted, not by which Python
    statement form the rejection is raised.
  * **`ZT-P1-1`** — `src/zanzibar/schema/errors.py::is_valid_identifier` anchors with `\Z`
    + `fullmatch` instead of `$` (which matched before a trailing `\n`, admitting
    `'alice\n'` and a 257-char `'a'*256 + '\n'`). This **narrows** the admissible
    identifier set. `Core/Ident.lean` treats names as opaque strings and no
    theorem quantifies over the charset, so nothing is affected; the narrowing is
    in the same class as the §3 `GraphAccepts` scope rejections (admission-only).
  * **`ZT-P1-7`** — `ReachabilityIndex._lock_store` / `TupleSource._lock_source`
    memos are now keyed on `(get_transaction(), get_nested_transaction())` rather
    than the root transaction alone, so a caller `begin_nested()` can no longer
    silently disable both locks. Locking/concurrency is **explicitly unmodeled**
    (see the P12a entry below and the multi-instance bullet in §7.4): the chain
    models *what* is applied and *that* it is one transaction.
  * **`ZT-P5-NEW`** — `src/zanzibar/graphindex/wildcard.py::WildcardIndex._reject_star_self_edge`
    refuses a routed `w_any(T,p) → w_all(T,p)` edge when the shape lies in
    `bridged_in_shapes ∩ bridged_out_shapes`. That is a cycle **by construction**:
    bridges are schematic, not data-dependent, so every present *and future*
    concrete `T:x#p` closes `w_any → w_all → concrete → w_any`. This **narrows**
    graph WRITE admission into parity with the set engine's
    `src/zanzibar/setengine/engine.py::SetEngine._would_cycle` raw-level `u == v` rule — the
    same rule on the UNSPLIT node key. The divergence existed only because the
    graph's position-split wildcard encoding turns that self-loop into two
    distinct `node` rows, so the core cycle check never fired; one
    `folder:* parent folder:*` write was graph-accepted / set-rejected and then
    detonated (every later innocent concrete grant permanently graph-rejected,
    oracle disagreeing, I1–I13 green). Pin:
    `tests/test_zt_p5_readjudication.py`.
    **Deliberately NOT a §3 `GraphAccepts` scope rejection.** A compile-time
    criterion cannot express it: the dangerous schema IS reg11's schema, so
    rejecting it would delete the legal reg11 / `owc_star_ttu` class. `GraphState
    .admitEdge` is untouched and the §3 row's claim stands as written.
    **Inert on every modeled fragment**, so no Lean definition describes dead
    code: `GraphIndex/UsStarWrite.lean::writeUsStar` states in its own header that
    on its (object-wildcard-free) fragment the out-bridges are inert, so no shape
    there is in `bridged_out`; `GraphIndex/ObjStarWrite.lean::writeWild` has no
    in-bridge step at all, so no shape there is in `bridged_in`; and
    `GraphIndex/UsStarWrite.lean::Schema.isSubjectWildcardUserset` does not reach the
    star-tupleset TTU through-shape this bug rides. The guard's precondition
    `bridged_in ∩ bridged_out ≠ ∅` is therefore unsatisfiable in both fragments.
    **⚠ THE THIRD LEG'S REASON CHANGED 2026-08-14 — the conclusion did not.** That leg
    used to read *"`isSubjectWildcardUserset` explicitly **scopes out** the star-tupleset
    TTU through-shape"*, which was a property of the DEFINITION. Part (i) of the
    `ttuStarFree` lift folded the through-shape IN, so that sentence is now false as
    written. What carries the leg instead is a property of the FRAGMENT, and it is
    machine-checked rather than prose:
    `GraphIndex/UsStarClosure.lean::isStarTuplesetThrough_of_pureDirect` — `PureDirect S`
    makes every definition body an `Expr.direct`, so `exprTtus` finds no `.ttu` arm and the
    new disjunct cannot fire on W1c at all;
    `GraphIndex/UsStarClosure.lean::isSubjectWildcardUserset_of_pureDirect` then shows the
    test reduces to its pre-2026-08-14 body there. **This is exactly the rot class step 4d
    cannot catch** — every anchor in the old sentence still resolved; only the claim was
    false. ⚠ **It is asserted for W1c ONLY.** W4 admits TTUs, so the disjunct is live
    there by design, and this argument must be RE-DERIVED for W4 when part (ii) composes
    in-bridges into the rule-routed write path. Do not read the W1c result as covering it.
  * **`TK70`** (2026-09-17) — `src/zanzibar/graphindex/wildcard.py::WildcardIndex._reject_latent_star_cycle`
    extends the `ZT-P5-NEW` rule above from **length 1 to length n**: it refuses any
    routed edge that would complete a *path* `w_any(T,p) --> w_all(T,p)` on a crossable
    shape, not merely the single routed edge. The argument is unchanged and is the one
    already written above — bridges are schematic, so every present *and future* entity of
    type `T` closes `w_all → middle → w_any` — and nothing in it ever depended on the
    length. The hole was real and measured: three separately-innocuous edges assembled the
    same configuration, and the next ordinary grant naming any `folder` was then
    permanently refused (the detonation), wedging `Store.catch_up` forever.
    `src/zanzibar/setengine/engine.py::SetEngine._flow_reaches`'s I14 crossing hop became **schematic
    and ungated** to match — its entity-existence gate helper was added 2026-09-16 and
    deleted here with its last caller — so the two backends again state ONE rule in two
    representations. Measured map: `docs/tk70-detonation-2026-09-17.md`; instrument
    `formal/probes/tk70_latent_cycle_sweep_2026-09-17.py` (720 orderings: 80 divergent
    write decisions and 156 latent-cycle states → **0 and 0**, with the cycle-free
    over-reject control at 0 refusals before *and* after). Pin:
    `tests/test_reg_tk69_entity_crossing.py`.
    **Same disposition as `ZT-P5-NEW`, for the same reasons, and they still hold.** This
    is graph WRITE ADMISSION, which §7 lists as unmapped on the set-engine side and which
    `GraphState.admitEdge` does not model on the graph side; no Lean definition describes
    it, so none is made stale. It is again **deliberately not** a §3 `GraphAccepts` scope
    rejection — the dangerous schema IS reg11's, so a compile-time criterion would delete
    the legal `owc_star_ttu` class. And the three-leg inertness argument above transfers
    verbatim: the guard's precondition is still `bridged_in ∩ bridged_out ≠ ∅`, which both
    modeled fragments leave unsatisfiable, so widening *which paths* trip a guard that
    cannot fire changes nothing on either.
  * **`ZT-P4-7`** — `src/zanzibar/schema/errors.py::AdmissionRejected` (a `ValueError`
    subclass, re-exported from `src/zanzibar/graphindex/core.py` and the `zanzibar.graphindex` package)
    now types the ~20 genuine write-admission REFUSAL sites across
    `src/zanzibar/graphindex/core.py`, `src/zanzibar/graphindex/wildcard.py`, `src/zanzibar/schema/` and
    `src/zanzibar/setengine/engine.py`, so a refusal is distinguishable from an internal
    `ValueError`. Same disposition as `ZT-P1-2` and for the same stated reason:
    `GraphIndex/Write.lean::GraphState.admitEdge` is a **decision procedure** —
    it says which writes are accepted, not by which Python statement form a
    rejection is raised. **No admission decision changed**, proved rather than
    asserted: an 854-entry probe (5 schemas × 29 writes × 5 drivers plus the raw
    `ReachabilityIndex` path) recording per-write accept/reject and the EXACT
    message but deliberately NOT the exception class was re-run against a tree
    with the rename mechanically inverted — 0 differences over 608 rejections /
    246 accepts / 58 distinct messages. The gate value is downstream:
    `formal/conformance/backends.py::GraphDriver.apply` no longer allow-lists
    exception MESSAGE SUBSTRINGS (`_ADMISSION_REJECTION_MARKERS` deleted); an
    unclassified `ValueError` now propagates and fails the comparison instead of
    being absorbed as "rejected", which had let a spurious raise silently shrink
    BOTH the driven store and the oracle built from it.
  None of these touches a row above. They are logged here so the "every change
  gets a disposition" discipline is visibly unbroken.

#### 8.1 (continued) — logged behavior-preserving perf optimizations (no Lean change)

*(This is the original §8.1 list, unchanged in substance; the correctness/guard
entries above were prepended 2026-07-26 so the section covers every logged
no-Lean-impact change, not perf only.)*

* **P2 — batched closure-region access (`src/zanzibar/graphindex/core.py`, 2026-07-14).**
  `_add_direct_edge_unsafe`'s three expansion loops previously called
  `_add_db_edges_unsafe` once per closure pair, each a point `SELECT` + write
  (N+1). They now gather the whole `(from, to, indirect_delta)` region and apply
  it as one batch (since 2026-12-25 `src/zanzibar/graphindex/overlay.py::Overlay.change_block`): one chunked
  row-value `IN` `SELECT`, in-memory increments, one flush. **Below the model's
  abstraction level; no Lean change.** The T4 model (`GraphIndex/Closure.lean::pathCount_addEdge`
  / `::pathCount_removeEdge`, §3 `GraphState.reach`) states the closed-form
  *final* path counts per pair; the batched code applies the identical per-pair
  arithmetic (`phat a u · phat v b` products), so the final pair state is
  unchanged — `DirectGraph` is a pure `V → V → Nat`, with no notion of a DB
  round-trip to restructure. The outbox model (§4 `pushDelta` /
  `writeLoggedRules`) is likewise preserved: the loops enumerate **distinct**
  pairs, so each pair already flipped at most once, and the batch emits the same
  action per pair in the same loop order. Netted by the differential matrix, the
  outbox/processor tests, the remove-path and hypothesis add/remove-restoration
  gates, and `test_conformance_state.py`.
* **P1 — set-engine forward `lookup`: O(store) sweep → O(reachable) reverse walk
  (`src/zanzibar/setengine/engine.py`, 2026-07-14).** The forward `lookup` surface is **not
  modeled in Lean.** §2 models the set-engine *semantics*;
  `::SetEngine.lookup_reverse` is `expand` rendered and rides on the `expand`
  model — **both unchanged by P1.** (TK144, 2026-10-17: `expand` now ends with a top-level
  self-relation correction decided by `check`,
  `src/zanzibar/setengine/engine.py::SetEngine._self_relation_corrected`; the Lean `expandAux`
  stays non-reflexive.) `lookup` itself was a Python-only composition:
  `check` over every interned key. P1 replaced the candidate sweep with a reverse
  BFS (`::SetEngine._reverse_neighbors` / `::SetEngine._reverse_neighbors_key`), verifying
  every surfaced candidate with the unchanged `check`. **Hybrid:**
  object-wildcard schemas kept the exact O(store) sweep (`::SetEngine._lookup_sweep`) — a
  hypothesis-deep finding. Observable output identical (same `node_ids` +
  `markers`); no modeled definition describes `lookup`'s candidate generation.
  Pinned **exact two-sided** by `tests/test_lookup_oracle.py` (S4) against the
  independent brute-force oracle. **Superseded by N17:** the hybrid/fallback is
  removed; `lookup` now walks on every schema.
* **N17 — set-engine forward `lookup`: O(store) sweep fully removed
  (`src/zanzibar/setengine/engine.py`, 2026-07-15).** Same disposition as P1. N17 deletes P1's
  object-wildcard `_lookup_sweep` fallback so the O(reachable) reverse walk runs
  for **every** schema. Candidate generation is **widened**, the observable output
  unchanged: (a) inline *wildcard-bridge seeding* on dequeuing a star node of an
  object-wildcard type; (b) an H3 *star-bare fold* in `::SetEngine._reverse_neighbors` plus
  a subject-shape walk seed. `::SetEngine._lookup_sweep` is retained only as the
  **differential test reference**. Pinned exact two-sided by
  `tests/test_lookup_oracle.py` (S4, incl. the `owc_star_ttu` corpus + 8
  handwritten regressions) and a **walk == sweep** differential property test
  (`test_owc_bridge_walk_vs_sweep`, both `SetOps`).
  **Commit-1 completeness bug (no Lean impact):** the pre-existing candidate
  generation was *incomplete*, not the modeled semantics — the H3 TTU from-chain
  folded only the concrete bare parent, dropping the STAR bare parent; and the
  walk seed skipped uninterned userset subjects whose reachability is a
  from-chain star identity. Both are candidate-generation completeness fixes on
  an unmodeled surface.
* **TK-228 (2026-12-10) - set-engine forward `lookup` shares one memo across its checks
  (`src/zanzibar/setengine/engine.py::SetEngine.lookup`, `::SetEngine._lookup`,
  `::SetEngine._lookup_check`, `::SetEngine._check_eval`).** Same disposition as N17: forward
  `lookup` is unmodeled (no Lean definition describes its candidate generation), and the change is
  confined to it. Before, every confirming `check` of a lookup (the marker loop, the exclusion
  probe, the implicit-key checks, the walk's per-candidate check) built a fresh `memo` and
  `inst_memo`; now they share one `_LookupShared` per `lookup` call, so a sub-chain a candidate
  reaches is evaluated once. The answers `check` gives are unchanged, so no Lean definition moves:
  `SetEngineModel.check` is still answer-for-answer with `SetEngine.check`, whose evaluator closures
  moved from `SetEngine.check.*` to `SetEngine._check_eval.*` (the anchors above were renamed with
  them; the public `check` passes no shared object and keeps its fresh memo per call).
  **What keeps it sound** is the promotion rule, the part of this that is NOT a Lean fact: a frame
  is promoted to the shared memo only when nothing in its whole subtree was an in-stack hit or a
  hit in the call-local memo (a `taint` counter in `::SetEngine._check_eval`, fresh per check).
  The naive shared memo promotes every frame the lowlink guard memoizes, including the root of its
  own cycle, whose answer is relative to THAT root; the audit's counterexample (R6-1,
  `x: [user] but not y`, `y: [user] but not x`) then answers `check(u, y, d)` True where a fresh
  check says False. Both parsers refuse that shape (ASK-1) and recursion through `but not`
  (`src/zanzibar/schema/parser.py::_validate_stratified_negation`), so every ADMITTED cycle is
  positive; positive stored TTU parent cycles ARE admitted (boolean schemas) and DO fire the
  rule (`unpromoted > 0`, pinned by
  `tests/test_tk228_lookup_shared_memo.py::test_admitted_ttu_cycle_fires_the_rule`), but in a
  positive cycle the cycle-broken answer equals the fresh one, so the rule does not change an
  answer today: it is a fail-closed belt for a reachable negative cycle, pinned on a
  hand-poked cyclic AST by `::test_cyclic_ast_stays_call_local` and, for the call-local-hit
  half, by `::test_call_local_hit_blocks_promotion`, with
  `::test_shared_lookup_equals_fresh_sweep` showing walk == per-candidate sweep on the fixed
  (cycle-free) corpora. Plan, measurement
  and result: `docs/tk228-lookup-measurement-2026-12-09.md`.
* **P12a/P12b — composition write-path round-trip elision
  (`src/zanzibar/graphindex/core.py::ReachabilityIndex._lock_store`, `src/zanzibar/store/`,
  2026-07-14).** Both below the model's abstraction; no Lean def describes them.
  `ReachedByW3d2E` (§6) models the sync write path as *admitted write +
  same-transaction cascade* — WHAT is applied and THAT it is one transaction.
  P12a memoizes the store-lock re-take (an `UPDATE` of the store row) per transaction
  (locking/concurrency is unmodeled; the lock is still taken, once, before the
  cursor read — and see the `ZT-P1-7` entry above, which fixed that memo's key).
  P12b hands `src/zanzibar/store/apply.py::advance_index` the just-flushed
  `TupleLog` row instead of
  re-SELECTing it, guarded by `cursor.applied_log_id == rows_hint[0].id - 1` plus
  strict contiguity, with an exact `log_rows` fallback — the same rows in the
  same order reach the same apply loop. Netted by the full differential suite +
  `tests/test_connectedstore_*` + graph conformance (verdict + state).
* **P13, R4-BF, N18 — the bulk constructor of `build_index` is a second, unmodeled constructor of the
  same state. Rewritten 2026-12-25 (`TK-28`):** `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder` works the
  closure out, `src/zanzibar/graphindex/bulk_build.py::bulk_build` writes it. It replaced the in-memory builder
  of 2026-07-15 and its `bulk_backfill.py`. **No Lean definition describes it, before or
  after**, so no Lean change is owed; the modeled algorithms (`pathCount_addEdge`, the reconcile, the
  cascade) still run for every online write. How it relates to what is modeled:
  - *A second form of the pairs (2026-12-26, `TK-367`; the default since 2026-12-29, `TK-372` step
    S9).* A build into a store that is not marked for rows writes the
    builder's pairs as compressed sets (`src/zanzibar/graphindex/bulk_build.py::PairSetRows`), not as
    edge rows; `tests/test_tk367_pair_builder.py` pins them to the edge rows. Since `TK-369` checks
    and lookups read them (§7.3, "A second stored form of the closure").
  - *Path counts.* `P(a,b) = m(a,b) + Σ_v m(a,v)·P(v,b)`, T4's closed form, evaluated one object at a
    time over whole sets, the counts in binary (`src/zanzibar/graphindex/closure_stream.py::add_planes`,
    `::times`). READ against the formula, not proved.
  - *Booleans.* The compiled plan tree as union, intersection and difference
    (`src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._compile`), not the subject-by-subject reconcile; then the
    canonical split into edges, stars, `neg` and `upos` (`::ClosureBuilder._split`).
  - *Recursion.* Inputs first; a real data cycle as a least fixpoint
    (`src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._solve_cycle`), in the steps of
    `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_cycle` so that residue versions agree. Until this date
    `build_index` took the tuple-by-tuple load for a recursive schema.
  - *Order inside one object.* `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._boolean_relations`: each boolean
    relation after those it reads there. A stratum does not say it, because it holds a whole recursive component. Until this
    was added (the same day) the builder could lose a member, and so allow through a `but not`.
  - *Crossable middles (I14)*: `src/zanzibar/graphindex/closure_stream.py::ClosureBuilder._find_bridged_nodes`, the counterpart of
    `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_entity_middles`.
  **The nets.** `tests/test_tk28_streaming_build.py`: random worlds against the tuple-by-tuple load, all
  rows with path counts, versions and reference counts, over both kinds of set, and each rule above
  broken once. `tests/test_bulk_build.py`: the hand-written worlds, with the I1-I13 checker
  and an oracle grid. And the one Lean-anchored net,
  `formal/conformance/test_conformance_bulk_state.py::test_state_bulkbuild_vs_pythongraph` (since 2026-09-06, `P17`):
  the bulk-built DIRECT multigraph and residues over the `GRAPH_FRAGMENT` corpora
  against the write-by-write state and the zcli dump. Its projection never reads
  `indirect_edge_count`, so the path counts are pinned by the first two only.
* **One outbox row for a whole build (`src/zanzibar/graphindex/bulk_build.py`,
  `src/zanzibar/graphindex/outbox.py`, `src/zanzibar/store/build.py`, 2026-12-24).** `bulk_build` wrote
  one `ADDED` row per closure pair; it now writes one `SNAPSHOT` row. **No Lean change.** No Lean
  definition describes the bulk constructor or its outbox rows; the modeled outbox
  (`GraphIndex/Cascade.lean::GraphState.pushDelta` in the logged write legs, read by
  `::GraphState.frontierRows` above the watermark) belongs to one write and its cascade, and that code
  is unchanged. A cascade never reads a build's rows: `src/zanzibar/store/apply.py::advance_index`
  takes its watermark under the store lock, above them (until 2026-12-30: a cascade no longer reads
  rows at all, see the last entry). The new behaviour is a REFUSAL:
  `src/zanzibar/graphindex/outbox.py::outbox_rows` raises on a range that crosses a build, so a cascade from an older
  position fails instead of finding nothing to do. An empty modeled outbox and a real one that
  holds only a `SNAPSHOT` row are the same state for the cascade. Net: `tests/test_outbox_snapshot.py`.
* **The cascade hears from memory, not from the outbox (`src/zanzibar/graphindex/unheard.py`,
  `src/zanzibar/graphindex/overlay.py`, 2026-12-30, `TK-404`).** **No Lean change.** The model's
  cascade reads the outbox rows above a watermark; the code takes a transaction-scoped set of the
  same (subject, object) pairs. ARGUED, not proved: the set has every pair the rows of the
  transaction have (`src/zanzibar/graphindex/unheard.py::Unheard.add` gets each flip that becomes a
  row), and where it has more (a savepoint rolled back writes) `affectedKeys` over a superset gives a
  superset of keys, reconcile is a fixpoint on a key with nothing to change, and the model already
  removes duplicate keys. Order and multiplicity are not used:
  `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` never read the action.
  A cascade can no longer take in rows an EARLIER transaction committed without one; the model's
  `ReachedBy` has no such state (write and cascade are one transaction). Nets:
  `tests/test_tk404_cascade_memory.py` (the pairs heard are those of the transaction's rows;
  savepoints, failed runs, reused node ids), then the row and oracle nets as before.
* **The outbox is a setting, off by default (`src/zanzibar/store/build.py::set_change_log`,
  `src/zanzibar/graphindex/overlay.py::Overlay._send_flips`, 2026-12-30, `TK-404`).** **No Lean
  change.** The model's `pushDelta` always appends and `Drained` speaks of the model's rows; in the
  shipped default there are none, and nothing the library answers reads them. The model's rows are
  to be read as the set in memory of the entry above. The `conformance` drivers run with the log
  off; the tests under `tests/` run with it on, the matrix and the ParityEngine both ways.

---

## 9. The mechanical anchor check (LANDED 2026-07-27 — this section is now its spec)

**Status: IMPLEMENTED** as `formal/conformance/anchor_check.py`, wired into
`formal/verify.sh`'s `lean` phase as step 4c (~1 s, no Lean toolchain, no imports).
When measured on 2026-07-29 it parsed **397 anchors (272 Python + 125 Lean), 0
unresolved**, with floors `MIN_PY_ANCHORS = 250` / `MIN_LEAN_ANCHORS = 100` (the live
tally is printed by every gate run and echoed in `FINAL_REVIEW.md`'s generated counts
block). It found two live defects
when first run: `Schema.isSubjectWildcardUserset` was anchored to `Core/Schema.lean`
when it is declared in `GraphIndex/UsStarWrite.lean` (fixed), and the `_fan_out` /
`reconcileResidueKey` rows were verified to fail loudly under a simulated rename.
The subsections below are the spec it was built to; two deltas from the design as
written: (a) the bare <code>&#58;&#58;Symbol</code> continuation also inherits a **plain** backticked
file mention (`` `src/zanzibar/graphindex/processor.py` ``), which §8's prose bullets rely on, and
the inheritance scope resets at each list item, not only at blank lines; (b) Lean
names are matched on any dotted SUFFIX of the namespace-qualified declaration, since
`def GraphState.foo` inside `namespace Zanzibar` and `def foo` inside `namespace
Zanzibar.GraphState` are both legitimately anchored `GraphState.foo`.

**Original proposal text follows.** This section exists because §0's premise — "no manually-maintained line
number survives" — applies equally to manually-maintained *symbol* names. The
anchors above are correct on 2026-07-26 and will rot without a machine check.

**This design is not speculative.** A throwaway prototype of exactly the
algorithm below was run against this file during the rebuild; it found **~50
genuine anchor defects in the first draft** (bare anchors inheriting the wrong
file across a paragraph boundary, missing class qualifiers, Lean names missing
their `GraphState.`/`GraphModel.` namespace, `.lean` paths missing their
`GraphIndex/` directory), all of which are now fixed. Final state: **239 Python
anchors + 102 Lean anchors, 0 unresolved.** The prototype was deliberately not
checked in — this section is the spec, and whoever lands it should write it
properly with tests. The counts above are the honest starting floors.

### 9.1 What it checks

One script, `formal/conformance/anchor_check.py`, that:

1. **Parses anchors out of this file.** Two regexes over `CORRESPONDENCE.md`:
   * Python: `` `([A-Za-z0-9_./-]+\.py)::([A-Za-z_][A-Za-z0-9_.]*)` `` — plus the
     continuation form <code>&#58;&#58;Symbol</code> (bare, no file), which inherits the most
     recent file named in the **same table cell or prose paragraph**. (Rows above
     use the bare form heavily
     for readability; resolving them by row is what keeps the prose usable.)
   * Lean: `` `([A-Za-z0-9_/]+\.lean)::([A-Za-z_][A-Za-z0-9_.']*)` ``.
2. **Resolves each Python anchor by `ast` parse, never by import.** Walk the
   file's `ast`, building the set of `__qualname__`-style dotted names from
   `FunctionDef` / `AsyncFunctionDef` / `ClassDef` nesting (exactly the walker
   used to rebuild this file). **Also collect class-body `AnnAssign`/`Assign`
   targets** — several rows anchor on dataclass/SQLModel *fields*
   (`SchemaInfo.subject_wildcard_shapes`), which a
   def-only walker rejects. Restrict that collection to `ClassDef` bodies, or
   function locals leak into the symbol set and weaken the check (the prototype
   hit exactly this). No import means no side effects, no DB, no `sys.path`
   games, and it works on `tests/` and `formal/conformance/` files identically.
3. **Resolves each Lean anchor by declaration scan.** Regex for
   `^\s*(?:@\[[^\]]*\]\s*)?(?:private\s+|protected\s+|noncomputable\s+|partial\s+)*(?:def|theorem|lemma|abbrev|structure|inductive|instance|opaque)\s+([A-Za-z_][A-Za-z0-9_.']*)`
   per file, plus `namespace`/`end` tracking so `namespace GraphModel` + `def
   check` resolves the anchor `GraphModel.check`, **and structure-field capture**
   (an indented `field : Type` line under the last declaration) so `Delta.leaf`
   and the `Inv` clause names resolve. Note most graph-side definitions are
   written `def GraphState.foo` *inside* `namespace Zanzibar`, so both
   `GraphState.foo` and `Zanzibar.GraphState.foo` are valid — accept the
   shortest. Deliberately a scanner, not an elaborator: it must run in ~1 s
   without a Lean toolchain, so it can gate cheaply and can't itself become a
   build dependency.
4. **Asserts a non-vacuity floor.** `ZT-P2-1`/`ZT-P2-2` showed the failure mode
   where a gate's expected count is derived from the artifact it audits. So:
   hardcode `MIN_PY_ANCHORS` / `MIN_LEAN_ANCHORS` (start at **230 / 95**, just
   under the measured 239 / 102) and fail if fewer are *found*, independently of
   how many resolve. Deleting rows must break the gate; that is the whole point.
5. **Reports, per failure, the closest surviving symbol** (`difflib.get_close_matches`
   over the file's symbol set). A rename then produces
   `processor.py::DeltaProcessor.reconcile → did you mean
   DeltaProcessor._reconcile?`, which is the fix, not just the alarm.
6. **Fails on a file that does not exist** (a moved module is the loudest signal
   of all) and on an anchor whose file is outside the repo.

### 9.2 What it deliberately does NOT check

* **Semantic correctness of a row.** It cannot tell you `SetEngineModel.check` ↔
  `SetEngine.check` was a false twin claim (§2) — that took reading both. It
  keeps the map *navigable*, not *true*. Say so in its docstring, or the next
  reviewer will over-trust it exactly the way the previous revision of this file
  was over-trusted.
* **Lean docstring citations.** The stale `processor.py:989-1027` strings inside
  `Cascade.lean` etc. are a separate cleanup; a v2 could add "no `\.py:\d` in any
  `.lean` docstring" as a lint once those are purged.
* **Prose that names a symbol without anchoring it.** Plain backticked
  `WildcardIndex.check` (no `::`) is invisible to the check by design — the
  anchor form is opt-in. That is the escape hatch for illustrative text, and §0's
  convention examples deliberately use it. The cost is that an author can dodge
  the check by dropping the `::`; the mitigation is the count floor in step 4.

### 9.3 Where it hooks into the gate

Add it as a **pytest module**, `formal/conformance/test_anchor_check.py`, not as
a raw `verify.sh` step:

* It then rides the existing `MIN_CONF_*` floors and the zero-tolerance
  skip/xfail parsing that `verify.sh` already applies to the conformance
  directory — no new bespoke shell arithmetic, and no chance of the new check
  passing vacuously the way `ZT-P2-1` did.
* It lands in the **`conf-rest`** tile (it is milliseconds; `conf-heavy` is
  `test_conformance_remove.py`). With the 2026-07-26 `conf-tile:I/K` tiling it
  simply joins the collection.
* It needs no zcli binary and no Lean build, so it also runs under plain
  `pytest formal/conformance/ -k anchor` during a docs-only session — which is
  when this file is most likely to be edited.
* Suggested shape: one parametrized test per anchor (so the failure names the
  broken row), plus two floor tests. Roughly `2 + N` node ids; bump
  `MIN_CONF_ALL` accordingly when landing.

### 9.4 Migration note

Landing this will require normalizing a handful of anchors above that name a
*concept* rather than a symbol (e.g. rows that point at "the `if … not in
tainted` loop in `src/zanzibar/schema/compiler.py::compile_ruleset`"). Those already carry a
resolvable symbol
(`compile_ruleset`) — the prose is the extra. Keep that convention: **every
backticked `file::symbol` must resolve; free prose around it may describe the
step.**

### 9.5 What now checks more than resolution (`P13`, added 2026-09-27)

§9.2's first bullet still stands: nothing checks that a row is TRUE. What changed is
that two kinds of stale row are now LOUD instead of silent. `verify.sh` step 4d2 hashes
the body of every anchored symbol into `formal/correspondence_anchor_pin.txt`, so a
changed Lean definition, theorem statement, Python function body or class field turns
the gate red and names the lines of this file that cite the symbol. Re-read those rows,
fix them or log the drift in §7, and only then run
`python formal/conformance/claim_rot.py --generate`. Step 4d3 refuses a validation
ratio in this file (the `N/M` and `N of M` shapes) unless its own sentence either cites
the test that pins it, or FINAL_REVIEW.md's generated counts block, or says when it was
measured and that it was true then (a date and a pastness word). So when you write a
ratio here, cite its test in the same sentence. What each check still cannot see is in
that script's module docstring.
