# SEMANTICS.md — the specification to be formalized

**Phase 0 output.** This is the human-readable specification that the Lean 4
development (`formal/lean/`) will encode as the spec `sem` and the two backend
models. It is the **trust root**: if this document is wrong, every downstream
proof is proving the wrong thing. It must be reviewed by the user before any Lean
is written (plan §8.1 checkpoint 1).

**Revision note (2026-07-12, post-close):** §3, §5.1, §8, and §10 have been
revised to state exactly what was BUILT and PROVED; the Phase-0 proposals they
replaced are kept only as explicitly marked historical notes. `FINAL_REVIEW.md`
is the authoritative final-claim document; `CORRESPONDENCE.md` is the
Lean↔Python map.

Every non-trivial claim carries a `file:line` citation into the repo as it stood
at commit `beecd08` (master). Where a spec doc and the code disagree, **the code
wins** (CLAUDE.md), and the divergence is logged in §11.

**Citation-drift warning — measured, not hypothetical (2026-07-26).** The line numbers
in this document are pinned to `beecd08` and the code has moved since. The zero-trust
review measured the `tests/oracle.py` citations specifically: **all of them now point
5–7 lines low**, and the offset is not uniform, so they cannot be corrected by a blanket
shift. **Navigate by the SYMBOL NAME in each citation** (`direct_leaf`, `ttu_leaf`,
`sat`, `Oracle.check`, `universe`, …) and treat the line range as a hint only.
`CORRESPONDENCE.md` §7 records the same problem on a larger scale (drift rate ~3,000
lines per two weeks — no manually maintained line number survives that); the agreed fix
is to move to symbol anchors plus a grep-checkable assertion in `verify.sh`, not to
re-derive numbers that will rot again.

**What has NOT drifted, and it is the part that matters.** The 2026-07-26 review
re-verified the SEMANTIC content of this document against `tests/oracle.py` rule by rule
— all 12 key rules individually: the `direct_leaf` star and userset branches, the
stored-parent TTU rule, `memberOfGranted`'s strict ∀⇒∃, the fuel bound, the exclusion
and intersection rules, undefined-relation ⇒ False, and the grammar — and found
**SEMANTICS.md still matches the oracle exactly**. The trust root is sound; only the
citations moved.

Companion reading already digested into this doc: `docs/architecture/theory.md`
(the math), `docs/architecture/correctness.md` (the contract), the three
`docs/specs/*.md` normative specs, `tests/oracle.py` (the reference evaluator),
`src/zanzibar/setengine/memberset.py`, `src/zanzibar/graphindex/{core,wildcard,processor,invariants,models}.py`,
and the parser/stratifier in `src/zanzibar/schema/`.

---

## 1. The correctness contract — what "correct" means

Verbatim intent from `docs/architecture/correctness.md` §0:

> For every store: after any accepted op sequence, every backend answers every
> `check` query identically to the reference semantics; every backend accepts and
> rejects the same op sequences (validity parity); a rejected or failed op changes
> nothing observable (atomicity); and under the async schedule, a caught-up index
> is indistinguishable from a synchronously-maintained one.

The reference semantics in the repo is operational — it *is* `tests/oracle.py`
(`correctness.md` §0). **Our project replaces that role:** the Lean executable
spec `sem` (§5) becomes the reference, and the oracle is demoted to a cross-check
pinned by conformance testing (plan §2.3). `theory.md` §2.3 states the unifying
fact we will make precise and prove:

> Both engines compute the same function: **the perfect model of (schema, raw
> tuples), queried pointwise.** The graph index materializes the model at write
> time (O(1) reads); the set engine re-derives it at read time (O(1) writes).

So `sem S T q` is defined as: *is the query `q` true in the stratified perfect
model of the Datalog¬ program induced by schema `S` over stored tuples `T`?*
Both backends are proven to compute `sem` — the set engine at full scope, the
graph index at the documented `GraphAdmission + W4Fragment` scope (§8) —
and equivalence is the corollary at that same scope.

**Scope of the verified `check`.** `q = (subject, relation, object)` with a
*concrete, bare* subject is the primary obligation. Intensional `'*'`-subject
queries and userset-subject queries are also in scope (they are part of the
matrix grid and the pinned star×boolean table) — on the graph side, a
star-NAMED subject only with a bare predicate and a concrete query object
(§8 `hqs`/`hqo`). `expand`/`lookup`/`lookup_reverse` are **not yet modeled in
Lean** — a deferred, low-priority TODO for the eventual full spec
(`FINAL_REVIEW.md` §4, last item), NOT a permanent non-goal. Their Lean spec is
a comprehension over the already-proved `sem`; the completeness proof pulls in
the interner/candidate-universe layer, which is why it waits. Meanwhile both
backends' lookup surfaces are pinned empirically by the brute-force oracle gate
(`tests/test_lookup_oracle.py`) and, as of 2026-07-13, the hypothesis campaign
(`tests/test_hypothesis.py`).

---

## 2. Domain and identifiers

### 2.1 Identifiers (`src/zanzibar/schema/`)

- Charset: `IDENTIFIER_CHARSET = r'A-Za-z0-9_./@+=-'`, length 1–256
  (`src/zanzibar/schema/`).
- `is_valid_identifier` is **strict charset only**; the sentinels `'*'` and `'...'`
  are NOT valid identifiers — they are admitted *positionally*, never by the
  predicate (`src/zanzibar/schema/`).
- **Write validity** (`src/zanzibar/schema/errors.py::validate_write_identifiers`): on a stored tuple,
  `subject_type`, `relation`, `object_type` must be plain identifiers;
  `subject_name`, `object_name` may additionally be `'*'` (wildcard sentinel);
  `subject_predicate` may additionally be `'...'` / `Ellipsis` (bare sentinel).
- Reads are lenient: an out-of-charset name is not rejected on read, it simply
  never matches any validated stored tuple (`correctness.md`/CLAUDE.md).

**Spec treatment.** Model identifiers as opaque strings with two distinguished
sentinels `STAR = "*"` and `BARE = "..."`. The spec does **not** re-derive the
charset regex; it relies only on: (a) a declared *relation* name can never be
`'*'`, `'...'`, or contain `'.'` (§4.1); (b) a concrete entity name can never be
`'*'`. These two facts are what make the sentinels unambiguous.

**History (2026-09-06).** Until this date the spec also introduced a predicate
`ValidIdent : String → Prop` (= charset+length membership) as an `opaque`
axiom-level constant, and `Store` tuples were said to "carry the precondition"
that every field satisfies it (`AllValid T`, the `hValid` hypothesis of T1/T3).
No proof ever consumed it, and because it was opaque it could not be discharged
for any non-empty store — so T3 had no concrete instantiation while T2b had two.
Predicate, hypothesis and opaque were deleted together (`Core/Ident.lean` now
carries only the two sentinels and `star_ne_bare`); the one place a proof
actually needs a fragment of write-validity — a declared relation name is
non-empty — is `GraphAdmission.keysNonempty` (`FullScope.lean`), mirrored to
`validate_write_identifiers` in `CORRESPONDENCE.md` §6. The tree carries zero
`opaque` declarations and `formal/conformance/sorry_scan.py` now refuses a new
one at the declaration position, the same way it refuses `axiom`.

### 2.2 References

```
ObjectRef  := (type : String, name : String)         -- name may be STAR (object wildcard)
SubjectRef := (type : String, name : String,          -- name may be STAR (subject wildcard)
               predicate : String)                    -- BARE = "..." for a bare entity, else a relation
Tuple      := (subject : SubjectRef, relation : String, object : ObjectRef)
Store      := Finset Tuple                            -- (see §7 for the graph's MULTISET caveat)
Query      := (subject : SubjectRef, relation : String, object : ObjectRef)
```

The oracle's tuple is the ground truth for field layout (`tests/oracle.py::OracleTuple`):
`(subject_predicate, subject_type, subject_name, relation, object_type,
object_name)`, with `_norm_pred` mapping `Ellipsis`/`None → '...'` (`::_norm_pred`).

A **shape** is `(type, predicate)`: bare entity shapes `(T, "...")`, userset shapes
`(T, P)` where `P` is a relation (`memberset.py::Shape`, `wildcard-spec §1.1`).

---

## 3. The store as a Datalog¬ program (the semantic bridge)

`theory.md` §1.4 fixes the intended meaning: `and`/`but not` make the rule
system **nonmonotone**; the semantics is **stratified Datalog¬** with its unique
**perfect model**, computed stratum by stratum, each stratum a plain least
fixpoint over already-final lower strata.

For the Lean spec we do **not** need to build a general Datalog engine. The oracle
(`tests/oracle.py`) already *is* the perfect-model evaluator, realized as pointwise
recursion with a provisional-False recursion guard. We formalize **that**
evaluation directly. **As built** (`Spec/Semantics.lean`), `sem` is ONE
executable `Bool`-valued definition: the fuel-bounded evaluator `semAux` — one
application of the immediate-consequence step (`evalE`) per unit of fuel, fuel
exhaustion playing the oracle's provisional-False — run at `fuelBound S T`. Its
well-definedness theorem is **T0a = `sem_fuel_stable`** (`Spec/WellDef.lean`):
over a stratifiable schema and a store whose tuples are declared
(`StoreDeclared`, §8), any fuel at or above the bound gives the same answer.

*Historical (Phase-0 plan, superseded):* this section originally proposed
defining `sem` twice — a relational `Prop`-valued perfect model `Sem` plus the
executable evaluator — with T0a as their equivalence. **No relational `Sem` was
ever built**; the honest T0a is the fuel-stability statement above (§8).

The theorems carry stratifiability (`Stratifiable S`, i.e. `stratify S`
succeeds) as a hypothesis (§8). On non-stratifiable schemas the spec is
**partial / undefined** and out of the verified envelope (§4.4).

---

## 4. Schema AST and well-formedness

### 4.1 The AST

The oracle's independent AST is the cleanest reference (`tests/oracle.py::ODirect` … `::OExclusion`);
the production AST in `src/zanzibar/schema/` (`SchemaAST`) is
structurally identical (`Direct`/`Computed`/`TTU`/`Union`/`Intersection`/`Exclusion`).

```
Expr :=
  | Direct (restrictions : List (type:String, predicate:String, wildcard:Bool))
  | Computed (relation : String)
  | TTU (target_rel : String, tupleset_rel : String)      -- "target_rel from tupleset_rel"
  | Union (children : List Expr)                            -- len ≥ 2
  | Intersection (children : List Expr)                     -- len ≥ 2
  | Exclusion (base : Expr, subtract : Expr)
Schema := Map (type:String, relation:String) Expr
```

A `Direct` restriction `(t, p, w)` reads: bare `[t]` → `(t, "...", false)`; userset
`[t#p]` → `(t, p, false)`; subject-wildcard `[t:*]` → `(t, "...", true)`;
`[t:*#p]` → `(t, p, true)` (`tests/oracle.py::_parse_restrictions`).

**Grammar** (both parsers implement it identically — this identity is load-bearing
for T0/conformance): `expr := chain ('but not' chain)? ; chain := unit (OP unit)*
(OP homogeneous: all 'or' or all 'and') ; unit := '(' expr ')' | leaf ; leaf :=
[restrictions] | REL | REL 'from' REL`. Oracle parser: `tests/oracle.py::_Parser`;
`set-engine-spec.md` §2.2. Mixing `or`/`and` in one chain without parens is a
schema error (`tests/oracle.py::_Parser._chain`). At most one `but not`, loosest binding
(`::_Parser._expr`).

> **Correction 2026-10-14 (`TK137`).** The first rule is now `expr := unit 'but not' unit |
> chain`: both operands of `but not` are units, and `but not` beside `or` / `and` / a second
> `but not` at one level is a schema error in both parsers (`tests/oracle.py::_reject_unparenthesised_but_not`,
> product `src/zanzibar/schema/parser.py::_reject_unparenthesised_but_not`). "Loosest binding"
> is retired; the two parsers still implement one grammar. No Lean change: Lean receives
> ASTs from the conformance encoder, never DSL text.

### 4.2 Well-formedness `WF S` (with citations)

Enforced in `src/zanzibar/schema/` and mirrored by the oracle parser:

- **`.` reserved in declared relation names** — leaf predicates are `<relation>.<index>`
  and would collide (`parse_schema_ast:697-702`, `parse_openfga_schema:1802`,
  `boolean-ivm-spec §3.2`). The tuple-side entity *names* are unrestricted by this
  rule (charset only).
- **Referenced predicates may not be in the reserved leaf namespace** (contain `.`)
  (`_validate_ast_references:718-726`).
- **`Union`/`Intersection` arity ≥ 2** (parser builds them only from ≥2 chained
  units; the JSON front-end enforces it too — `set-engine-spec §2.2`,
  boolean audit). A 1-child intersection cannot arise, so `all([]) → True`
  fail-open is unreachable (confirmed by the schema-parser audit).
- **Referenced relations must be declared** on the referent type (the oracle
  returns False for an undefined `(o_type, rel)` — `tests/oracle.py::Oracle.check.sat` — so an
  undeclared reference is "constantly empty", not an error, in the spec; the
  production compiler is stricter and may reject at compile. Model the spec side as
  "undefined ⇒ empty" to match the oracle, and treat compile rejection as a
  `WF`-level precondition — see §11 ambiguity A3).
- **TTU tupleset restriction rule** (`_validate_ttu_tuplesets:898`): a TTU's
  tupleset must resolve to **stored** (Direct) tuples; the graph rejects TTU
  tuplesets with computed/rewritten arms (`correctness.md` §4). **Since 2026-09-26
  (`TK106`) this is a parse-time rule of the whole system**, tainted tuplesets
  included: `src/zanzibar/schema/parser.py::_validate_tuplesets_direct` and the oracle's
  independent twin refuse any tupleset that is not Directs or a union of Directs. This is the
  stored-parent rule (§5.5).

### 4.3 Taint / derived vs untainted (affects the GRAPH model only)

A relation is **derived (tainted)** iff its AST transitively reaches an
`Intersection`/`Exclusion` through `Computed`/`TTU`/userset-`Direct` references
(`compute_taint:1320-1333`, `_contains_boolean:1282-1287`,
`boolean-ivm-spec §3.1`, taint decision `theory.md:...`). **This does not change
`sem`'s meaning** — the spec is uniform over all relations. Taint matters only to
the *graph index model* (§7), which materializes untainted relations as ordinary
closure edges and derived relations via the residue/cascade machinery. The set
engine and the spec ignore taint entirely.

### 4.4 Non-stratifiable schemas — OUT of the verified envelope

`stratify S` (`_stratify:1630-1664`, Kahn topological layering over tainted
derived→derived dependency edges) raises `CyclicDerivedDependency` (a `ValueError`
subclass) when a derived-dependency cycle exists. The graph index
**rejects** such schemas at compile; the set engine and oracle evaluate them with a
provisional-False recursion guard (`tests/oracle.py::Oracle.check.sat`,
`set-engine-spec.md`/`theory.md` §2.2). Because such schemas have no classical
perfect model, **all theorems carry `stratify S = some strata` as a hypothesis**
and make no claim otherwise. (Audit recommendation: reject upstream.)

**2026-10-04 (`TK114`): the recommendation is taken for NEGATION.** Both checked parsers
(`src/zanzibar/schema/parser.py::_validate_stratified_negation`, independent twin
`tests/oracle.py::_validate_stratified_negation`) refuse a schema whose relation dependency
graph (computed refs, TTU tuplesets, TTU targets, `[T#p]` restrictions) has a cycle through
a step inside a `but not` subtrahend, at any depth. Those schemas had no fixpoint or several,
and the provisional-False guard above answered them anyway, identically in both evaluators.
POSITIVE derived recursion is still legal at parse: the graph refuses it here, and the set
engine and oracle evaluate it as a least fixpoint (provisional-False is the least-fixpoint
seed). It stays outside `Stratifiable S`, so no theorem covers it. Map:
`docs/tk114-stratified-negation-2026-10-04.md`.

---

## 5. The specification `sem` — pointwise stratified evaluation

This section is the normative definition, transcribed from the oracle
(`tests/oracle.py::Oracle`), which the plan promotes to ground truth. The Lean
`sem` mirrors it function-for-function.

> **2026-10-17 (TK144): the normative spec is now `semR`, `sem` plus one disjunct.** OpenFGA
> treats a concrete userset subject `T:o#r` as a member of its own DECLARED node
> `(T, o, r)`, outside the rewrite (measured against OpenFGA v1.22.0,
> `docs/tk138-userset-self-relation-2026-10-14.md`). `Spec/SelfRelation.lean::stepR` is
> `step` with `selfHit subject otype oname rel ||` in front of the `evalE` of a declared
> relation (an undeclared one stays `false`), where `selfHit` requires the subject to be a
> concrete userset (`predicate ≠ BARE`, `name ≠ STAR`; star subjects never take it, D1)
> equal to the node. `semAuxR` / `semR` are `semAux` / `sem` with `stepR`; T0a carries over
> unchanged (`semR_fuel_stable`, same `fuelBound`). The oracle's twin is the disjunct in
> `tests/oracle.py::Oracle.check.sat`. Everything below describes `sem`, which remains the
> NON-reflexive base: the semantics the derived residue realises (the reconcile evaluates
> without the self-relation) and the one the pre-TK144 theorems are about. The two agree on
> every bare or star subject (`semR_eq_sem_of_not_userset`).

### 5.1 Shape of the evaluation

`sem` fixes the query **subject** for the whole recursion and recurses over the
node `(o_type, o_name, relation)` (the module docstring's node model; `tests/oracle.py::Oracle._universe`). Memo keyed on
that triple; an in-progress revisit returns **False** (provisional), with a
Tarjan-lowlink guard deciding which frames may be memoized (`::Oracle.check.sat`). For a
**stratifiable** schema this provisional-False recursion computes exactly the
stratified perfect model (the recursion only ever descends into strictly-lower
strata for negated/intersected references, and same-stratum recursion is monotone
union where provisional-False = least-fixpoint seed). The Lean executable `sem`
(as built) is primitive-recursive on fuel: `semAux (fuel+1)` applies the
immediate-consequence step to `semAux fuel`, with fuel exhaustion = the oracle's
provisional-False, run at the multiplicative `fuelBound S T`; T0a
(`sem_fuel_stable`, §8) proves fuel above the bound never changes the answer
(and requires `StoreDeclared` — see §8). Agreement with the oracle is pinned
empirically by the conformance suite (§10), not by proof.

### 5.2 Universe (for star existential witnesses)

`_universe(T, query_names)` = concrete type-`T` names appearing in any tuple
position, **∪ query endpoints** of type `T` (`tests/oracle.py::Oracle._universe`).
`instances(T)` = the same **without** query endpoints (`::Oracle.check.universe`, blind-audit O3):
query endpoints must never *witness* existence (a ghost you asked about must not
"exist"), but they do count for shape/marker matching. Model both as functions of
`(Store, Query)`.

### 5.3 Boolean composition (`tests/oracle.py::Oracle.check.sat_expr`)

```
sem(Union cs)        = ∃ c ∈ cs, sem(c)
sem(Intersection cs) = ∀ c ∈ cs, sem(c)
sem(Exclusion b s)   = sem(b) ∧ ¬ sem(s)
sem(Computed r)      = sat(o_type, o_name, r)          -- recurse, same object, new relation
sem(Direct rs)       = direct_leaf(rs, o_type, o_name, relation)
sem(TTU tr ts)       = ttu_leaf(tr, ts, o_type, o_name)
```

(These are the clauses of the executable evaluator's step `evalE` —
`Spec/Semantics.lean` — not a separate relational definition.)

### 5.4 Direct leaf (`tests/oracle.py::Oracle.check.direct_leaf`) — the subtle core

`matching_objects(o_name)` = `{o_name}` if `o_name == '*'` else `{o_name, '*'}`
(`::Oracle.check._matching_objects`): a concrete object also absorbs `T:*` object-wildcard grants; a `'*'`
object query is intensional (only star-object tuples).

`grants` = stored tuples with `relation == rel`, `object_type == o_type`,
`object_name ∈ matching_objects`, whose subject matches one of the leaf
restrictions by `(type, predicate, is-name-'*') == (r_type, r_pred, r_wild)`
(`restriction_matches`, in `::Oracle.check.direct_leaf`). Then, by query-subject kind:

- **Star subject** (`s_name == '*'` arm of `::Oracle.check.direct_leaf`): true if a matching star tuple of
  the exact shape `(s_type, s_pred, '*')` is in `grants` (intensional, per-branch);
  **or** flow-through `_member_of_granted(grants)` (blind-audit D1: `'*'` resolves
  through granted usersets like any other subject — the graph closure cannot
  express per-branch-only for userset flow, so the oracle matches it).
- **Bare concrete** (`s_pred == '...'` arm of `::Oracle.check.direct_leaf`): a direct concrete grant
  `(s_type, s_name)` with bare predicate; **or** a bare-star grant `(s_type, '*',
  '...')` covering all of `s_type`; **or** `_member_of_granted(grants)`.
- **Userset subject** (`s_name != '*'`, `s_pred != '...'` arm of `::Oracle.check.direct_leaf`): the exact
  userset `(s_type, s_name, s_pred)` is granted; **or** a userset-star of the same
  shape `(s_type, '*', s_pred)`; **or** `_member_of_granted(grants)`.

`_member_of_granted(grants)` (`::Oracle.check._member_of_granted`): is the fixed subject a transitive member
of any granted *userset*? For each grant with non-bare predicate: concrete userset
→ `sat(g.subject_type, g.subject_name, g.subject_predicate)`; star userset `S:*#P`
→ `∃ inst ∈ instances(S), sat(S, inst, P)` (strict ∀⇒∃ over the *witness*
population, ghosts excluded).

### 5.5 TTU leaf — stored-parent semantics (`tests/oracle.py::Oracle.check.ttu_leaf`)

For each stored tuple `(_, p_type, p_name, tupleset_rel, o_type, o_name∈matching)`
(the **tupleset** parents — STORED tuples only, never computed membership):

- concrete parent `p`: true if the subject *is* the from-chain userset itself
  `(s_type, s_name, s_pred) == (p_type, p_name, target_rel)`, **or**
  `sat(p_type, p_name, target_rel)`.
- star parent `S:*`: true if the subject is a star/userset of shape `(S,
  target_rel)`, **or** `∃ inst ∈ instances(S), sat(S, inst, target_rel)`.

**Stored-parent rule (pin):** TTU parents come only from stored tupleset tuples, so
a TTU over a relation with no Direct restrictions is *constantly empty*
(`theory.md` §2.3, `correctness.md` §4, CLAUDE.md gotcha). This is why the graph
splits storage leaves from rule-routed leaves on DERIVED relations: a Direct arm's
stored tuples get their own storage leaf (`schema/boolean.py::PClosureLeaf` with
`storage=True`, `::LeafSpec.storage`) and are never mixed with computed state. TTU
parents are read straight off the (always untainted, direct-only) tupleset relation by
`processor.py::_EvalContext.ttu_check`, which calls `DeltaProcessor._stored_tupleset_subjects`
and `_expand_tupleset_parents` directly (inlined by perf R6-10 step A; `DeltaProcessor.tupleset_parents`
is the non-eval wrapper); the old
`_ts_leaf_predicates` filter over `spec.storage` was deleted with tainted tuplesets
(TK107, `docs/tk107-tainted-tupleset-removal-2026-10-05.md`).

### 5.6 Star × boolean (intensional `'*'` queries) — the pinned table

From `tests/oracle.py`'s module docstring and `theory.md` §2.1:

```
query subject   A and B (Intersection)      A but not B (Exclusion)
'*' (star)      star-covered in BOTH         star-covered in A and NOT in B
concrete u      u ∈ A and u ∈ B              u ∈ A and u ∉ B   (genuine pointwise)
ghost g         (same as concrete)           (same as concrete)
```

So a concrete-only exclusion (`A but not bob`) does **not** defeat a `'*'` query of
`A`. The set engine's `MemberSet` reproduces this by construction (§6); the graph's
residue fold lifts the same three star rules (§7).

---

## 6. Set engine model — the `MemberSet` algebra

Source: `src/zanzibar/setengine/memberset.py` (whole file, 132 lines) + `theory.md` §2.

### 6.1 Representation and invariant

```
MemberSet := (pos : Finset Id, stars : Finset Shape, neg : Finset Id)
```

Extensional meaning over a population `pop : Shape → Finset Id`
(`memberset.py::MemberSet`, `::_starpop`):

```
ext(M) = pos ∪ (starpop(stars) ∖ neg)      where starpop(S) = ⋃_{σ∈S} pop(σ)
                                            -- pos WINS over neg
```

**Normal-form invariant** (established by `_normalize`, `memberset.py::_normalize`):
`pos = E ∖ starpop`, `neg = starpop ∖ E`, hence `pos ∩ starpop = ∅` and
`neg ⊆ starpop`. `theory.md` §2.1 states the closure claim: every set built from
finite id-sets and `pop(σ)` under `∪∩∖` has this normal form.

### 6.2 Operations (`memberset.py::union` / `::intersect` / `::subtract`) — one recipe

Each op computes the target extension `E` and target star set `S`, then
`_normalize(E, S)`:

```
union(a,b):     E = ext(a) ∪ ext(b),  S = a.stars ∪ b.stars
intersect(a,b): E = ext(a) ∩ ext(b),  S = a.stars ∩ b.stars
subtract(a,b):  E = ext(a) ∖ ext(b),  S = a.stars ∖ b.stars
```

The star bookkeeping (`∪`, `∩`, `∖` on shape sets) is exactly the §5.6 table
(`memberset.py::union` / `::intersect` / `::subtract`). Membership: `contains_entity(u, T) = u ∈ pos ∨ ((T,"...") ∈
stars ∧ u ∉ neg)` (`::MemberSet.contains_entity`); `contains_star(shape) = shape ∈ stars` (`::MemberSet.contains_star`).

### 6.3 The set-engine `check`

The engine (`src/zanzibar/setengine/engine.py`, out of this doc's line budget but extracted in
the prior audit) evaluates the AST pointwise exactly like §5: `Union→any`,
`Intersection→all`, `Exclusion→base ∧ ¬sub`, `Direct` = tuple lookup with wildcard
match, `Computed` = recurse, `TTU` = stored-parent loop; recursion well-founded by
`(stratum, AST-size)`. **T1** proves `SetEngineModel.check S T q = sem S T q`. The
`MemberSet` algebra lemmas (each op's `ext` equals the set-theoretic op on `ext`s,
incl. ghost/star members via `contains_*`) are the workhorses; they are exactly
what `memberset.py`'s brute-force property suite checks (stated in its module docstring), so
Lean is proving what tests already sample. The interner/id-recycling layer
(`engine.py` `Interner`) is **out of scope** (plan §1) — the model works over
abstract `(type,name,predicate)` keys.

---

## 7. Graph index model — materialized closure + residues + cascade

Sources: `src/zanzibar/graphindex/{core,wildcard,processor,invariants,models}.py`;
`theory.md` §1; `wildcard-materialization-spec.md`; `graph-boolean-ivm-spec.md`.
This is the largest and hardest model (plan Phase 4, ~half the effort).

### 7.1 The object: path-counted DAG closure (`theory.md` §1.1–1.2)

A directed acyclic **multigraph** over typed nodes. The closure materializes, per
ordered pair with ≥1 path, two counters
(`src/zanzibar/graphindex/pairstore.py::StoredPair`, `src/zanzibar/graphindex/core.py`):

```
d(u,v) = direct_edge_count   = # parallel direct edges u→v (multigraph multiplicity)
p(u,v) = indirect_edge_count = # distinct directed paths u→v (incl. direct)
```

Reachability = `p(u,v) > 0`. Invariant: `p ≥ d`, `p > 0` on any live pair, zero pairs
removed (`core.py::ReachabilityIndex._remove_edge_locked` removes them; `theory.md` §1.1; I1). `check` is a point
read.

### 7.2 The counting theorem (`theory.md` §1.2) — basis of T4

In a DAG a path uses each edge at most once, so for a new direct edge `e=(u,v)`,
paths using `e` biject with pairs (path a→u, path v→b), empty paths included. With
`p̂(x,x)=1`:

```
insert e:  p'(a,b) = p(a,b) + p̂(a,u)·p̂(v,b)      ∀ a,b
delete e:  p'(a,b) = p(a,b) − p̂'(a,u)·p̂'(v,b)     (products over graph WITHOUT e)
```

Counts live in the group `(ℤ,+)`, so delete is the exact inverse of insert — no
re-derivation (`theory.md` §1.2). **Acyclicity is a hard precondition**: with a
cycle, counts diverge and the bijection fails (`theory.md` §1.2). This is
theorem **T4** and its precondition.

**The load-bearing op ordering** (`core.py::ReachabilityIndex._add_edge_locked` / `::ReachabilityIndex._remove_edge_locked`, extraction confirmed): on
**remove**, decrement the direct edge FIRST (in `::ReachabilityIndex._remove_edge_locked`) then snapshot neighbor
path-counts and expand; on **add**, snapshot+expand then increment the direct edge
LAST (in `::ReachabilityIndex._add_edge_locked`). This keeps the mutating edge out of the
`reachable_before_subject`/`reachable_after_object` snapshots (the `reachable_before_subject`/`reachable_after_object` snapshots), so the
products never count paths through `e` itself (`theory.md` §1.2). The three
expansion updates (the expansion updates) are exactly the cross/left/right terms of the
theorem.

### 7.3 Cycle rejection (`core.py::ReachabilityIndex._add_edge_locked`) — exact, fail-closed

`_add_edge_locked`: reject a self-loop (`ValueError` — deliberately a
`ValueError` not an `assert`, because under `-O` an assert would fall into the
node-deletion shortcut and corrupt the store, blind-audit C3); then a single
reverse-edge point lookup — if `p(object→subject) > 0`, reject as cycle-forming
(the closure probe). Because the closure is complete, `p(object→subject)>0` iff subject is
reachable from object, so the check is **exact — no false accept/reject** given the
closure invariant. The model's `addTuple` returns a `Rejection` here; T4's
acyclicity precondition is thereby *enforced*, not assumed.

### 7.4 Wildcards: split w-nodes and bridges (`theory.md` §1.3, `wildcard-spec §1`)

Each wildcard-capable shape `S` gets up to two nodes: `w_any(S)` (∃-node: concretes
bridge **in** `c→w_any`, wildcard-*subject* grants leave from it) and `w_all(S)`
(∀-node: wildcard-*object* grants arrive **in**, bridges **out** `w_all→c`). There
is deliberately **no `w_any→w_all` edge** — being an instance must not grant what is
distributed to instances, and its absence makes ∀⇒∃ *strict* (a path
`x→w_all→c→w_any→y` needs a real concrete `c`) (`theory.md` §1.3,
`wildcard-spec §1.2, §3.4`). Node identity is `(store, predicate, type, name,
wildcard∈{'','any','all'})` with `name=='*' ⟺ wildcard!=''`
(`src/zanzibar/graphindex/models.py::Node` and `::Node.__table_args__`; unique constraint verbatim there). This keying is why a
`user:*` bridge for relation R cannot alias another type/relation (§ invariant I3).

### 7.5 Read path — the ≤4 probes (`wildcard.py::WildcardIndex.check`, `wildcard-spec §3.1`)

Non-derived `check` is **one SQL statement**: up to 4 candidate keys —
`(s,o)`, `(w_any(shape s), o)`, `(s, w_all(o.type, R))`, `(w_any, w_all)` — gated by
declared shapes, combined into one `IN (...) LIMIT 1` with `p>0`
(`wildcard.py::WildcardIndex.check`). A literal `'*'` endpoint maps to its own variant node and
skips its own probe. A missing node drops its keys (ghost coverage). §3.2 of the
wildcard spec gives the completeness argument (every semantic path decomposes as
leading-hop · materialized-closure · trailing-hop; interior hops are bridges).
This is **T2b** for non-derived relations.

### 7.6 Derived relations: residues (`theory.md` §1.5, `boolean-ivm-spec §4-6`)

Persisted per `(object node, derived relation)` as `Residue`
(`src/zanzibar/graphindex/models.py::Residue`): `stars` (JSON list of covered shapes), `neg` (concrete subject
ids star-covered-but-excluded), `upos` (userset-shaped members recorded edge-free).
The canonical membership form (`theory.md` §1.5):

```
members = edges ∪ upos ∪ ( ⋃_{σ∈stars} population(σ) ∖ neg )
```

with the **canonical representation rule** making the state UNIQUE (buys
permutation-invariance and add/remove row restoration): a star-covered subject holds
NO edge (in `neg` iff expr-false); an uncovered bare-entity subject holds an edge
iff expr-true (never in `neg`); an uncovered *userset* subject is in `upos` iff
expr-true, never an edge (a derived edge from a userset node would leak through the
closure to every member and defeat pointwise exclusion — blind-audit P4).

**Derived read path** (`wildcard.py::WildcardIndex._check_derived`, extraction confirmed):
- object wildcard on derived → `False` (decision-15 rejected the shapes).
- `s_name=='*'` → `(s_type,s_pred) ∈ stars` (intensional, 1 read).
- userset subject (`s_pred!='...'`) → `subj.id ∈ upos` ? True ; else shape ∉ stars ?
  False ; else `subj.id ∉ neg` — edge-free.
- bare subject (`'...'`) → edge probe first (`check_reachable_by_id`); **an edge hit
  returns True WITHOUT consulting `neg`**; else `stars`∖`neg`.

**Why the edge hit may ignore `neg` (cross-module obligation, must be a proven
lemma):** the processor writes a derived edge for a subject *only when* that
subject's full boolean evaluation (incl. `but not`) is true, and `neg` only ever
subtracts from coarse star coverage — the two positive mechanisms (concrete edge vs
star-shape) are disjoint by construction. Invariant I6 enforces `neg ∩
edge-holders = ∅` (`invariants.py::check_invariants`). T2b must prove this disjointness from
the cascade's postcondition, not assume it.

### 7.7 The I-series invariants (state well-formedness) — `invariants.py::check_invariants` + `::_check_derived_invariants`

`Inv σ` for the graph model formalizes these (numbers per code; note the module
docstring says "I1–I12" but the code asserts **I13** and omits I8/I9 from this
file). Extraction-confirmed list:

- **node encoding**: `wildcard ∈ {'','any','all'}`; `name=='*' ⟺
  wildcard!=''`.
- **I1 count algebra**: per edge `p≥d`, `p>0`, `d≥0`, both endpoints exist.
- **I2 acyclicity**: direct-edge graph is a DAG.
- **direct-edge variant rules**: allowed `(subj.wildcard,obj.wildcard)`
  combos; into-`w_any` and out-of-`w_all` must be same-shape concrete bridges.
- **I3 bridge completeness/exclusivity**: every concrete of a bridged
  shape has its bridge; none for unbridged shapes.
- **I13 refcount = direct-degree** (blind-audit C5).
- **I4 namespace classification**: `.`-predicate families are declared
  leaves; no `w_all` on leaf/derived families.
- **I5 derived-flag exclusivity**: `edge.derived ⟺` direct edge into a
  derived-public family, nowhere else.
- **I6 residue hygiene**: residue on a derived family; `relation ==
  node.predicate`; non-empty; `stars ⊆ declared subject-wildcard shapes`; for each
  `neg` id: live, concrete, `(type,pred) ∈ stars` (**`neg ⊆ star-covered`**), and
  `neg ∩ derived-edge-holders = ∅`; for `upos`: `upos ∩ neg = ∅`, `upos ∩
  edge-holders = ∅`, each userset-shaped and not star-covered.
- **I7 residue-version monotonicity** — modulo the `version==1`
  lineage-restart escape hatch (SQLite rowid reuse).

I8 (stratification acyclic, compile-time) and **I9 (fixpoint audit)** live
elsewhere: I9 is `processor.audit_fixpoint` (`processor.py::DeltaProcessor._reconcile`) and is
**test-suite-only — NOT wired into per-commit paranoia** (`invariants.py::install_paranoia`
run only `check_invariants` + `check_changes_reported`). I11/I12 (read purity,
rejection cleanliness) are differential/harness-only. **This is the single most
important cross-cutting fact for the proof (§9, §11-A1).**
*(Corrected 2026-10-13, `TK3`: the whole-store `audit_fixpoint` is still test-only,
but I9 is no longer test-only as a whole. `TK82` added the opt-in `'fixpoint'` paranoia
tier, `src/zanzibar/graphindex/invariants.py::PARANOIA_FIXPOINT`: at that tier
`DeltaProcessor.run_cascade` ends with `DeltaProcessor._check_cascade_fixpoint`, which
re-reconciles every key the cascade SCHEDULED. It catches execution-side misses inside
a cascade that ran; a key never scheduled, and a cascade never called, are outside it.
The tier table is the module docstring of `invariants.py`.)*

### 7.8 IVM cascade — the perfect model, incrementally (`processor.py`)

- **Stratification** (`src/zanzibar/schema/boolean.py::_stratify`): Kahn topo-layering over tainted
  derived→derived dependency edges; `Plan.stratum` assigned per layer;
  `CyclicDerivedDependency` on any leftover. Polarity-blind: `Exclusion` base and
  subtract both contribute ordinary dependency edges.
- **`reconcile_subject`** (`processor.py::DeltaProcessor._reconcile_subject`): the canonical rule — `should =
  check_fn(s)`, `covered = shape(s) ∈ stars`; userset ⇒ maintain `upos =
  should∧¬covered`, `neg = covered∧¬should`, no edges; bare-entity ⇒ `want_edge =
  should∧¬covered` (write/remove derived edge), `neg = covered∧¬should`.
- **`reconcile`** (full-object, `processor.py::DeltaProcessor._reconcile`): recompute `stars` (pinned star fold),
  `neg`, `upos` wholesale from committed lower-stratum state and diff — invalidation,
  not state transfer (`theory.md` §1.4). Returns True iff changed = the I9 signal.
- **`run_cascade()`** (`processor.py::DeltaProcessor._run_cascade`): take the changes of the transaction
  not yet heard (`unheard.py::drain`, in memory); each round takes what is new; `rounds = len(strata)`; per round
  process keys `sorted by (stratum, key)` so lower strata settle first; cross-stratum
  residue bumps deferred to next round via `_bumped`; on non-quiescence after the
  rounds, **raise `InvariantViolation`** (abort) — never silently continue
  Termination in ≤#strata rounds = **T5** (each round settles ≥1
  further stratum; `theory.md` §1.4).
- **Cascade-in-same-transaction is an assumed precondition, not a checked
  invariant.** Nothing structural forces `run_cascade` to run on a write; the
  commit hooks don't call it (`invariants.py::install_paranoia`). Every production write path
  *does* call it (`src/zanzibar/store/apply.py::advance_index`; `GraphBackend.apply` in the test
  matrix), and `build_index` uses `backfill`. The graph model in Lean will bake the
  cascade into each write op (so the model is always consistent); the honesty note
  (§11-A1) records that the *Python* relies on convention here. *(Re-checked
  2026-10-13: still true. The composed `Store` path always cascades; the
  exposure is a caller of the exported `zanzibar.graphindex.WildcardIndex` on a boolean
  schema. The decision is in §11-A1.)*

### 7.9 Multigraph / dedup boundary (must model edges as counters, not sets)

`add_tuple` at the wildcard layer is **multigraph** — the same triple twice counts
to 2 and needs two removes (`wildcard.py::WildcardIndex._reject_star_self_edge`, extraction surprise #7). Zanzibar
set-idempotence lives one layer up in `store.TupleSource`
(`src/zanzibar/store/source.py::TupleSource.add` + the `RelationTuple` unique constraint). The graph model's edges are
**multisets (ℤ counters)**; `Store` at the spec level is a set, so the graph model's
op sequence must apply the store dedup or model raw multiplicity explicitly.
Resolve per §11-A4.

---

## 8. Theorem statements — what is actually proved, and at what scope

*Revised 2026-07-12 to state the PROVED shapes. The original Phase-0 table
proposed abstract graph-side statements over `hAcc : GraphAccepts` and an
abstract reached-state predicate; that shape was **deleted from the Lean tree
as false** (2026-07-10 — the abstract closure admitted junk states), and the
proved replacements live at the strictly narrower `GraphAdmission + W4Fragment`
scope in `FullScope.lean`. The historical shape is kept only as the marked note
at the end of this section.*

All theorems quantify over a schema `S`, a finite store `T`, and a query `q`.
Hypotheses, named as in the Lean tree (where a doc and the code disagree on a
name, the code wins):

- `hWF : WF S` (§4.2; `Core/Schema.lean`).
- `hStrat : Stratifiable S` — `stratify S` succeeds (§4.4 — no claim without
  it; `Spec/Stratify.lean`).
- ~~`hValid : AllValid T`~~ — **deleted 2026-09-06** (§2.1 history). It was
  T1's third underscored binder and T3/T6a's only non-T2b hypothesis; nothing
  ever used it, and being built on an `opaque` it could not be discharged at
  any concrete non-empty store. T1 is now stated unconditionally and T3 carries
  exactly T2b's hypotheses.
- `hDecl : StoreDeclared S T` — every stored tuple's `(object.type, relation)`
  is declared and its subject type is among the declared restriction types
  (`Spec/Confine.lean`). The semantic half of write-validity, implied by the
  admission gate (`engine.py:_validate` (2)). **Required by T0a** — without it
  the fuel-stability statement is FALSE (machine-checked:
  `Spec/Counterexample.lean`; an admission-invalid tupleset tuple closes a
  consultation cycle stratification never sees, and `semAux` oscillates).
- `hA : GraphAdmission S T` (`FullScope.lean`) — the model-level **admission
  bundle**: what the Python compiler + write admission guarantee for EVERY
  accepted schema/store (each field's docstring cites the enforcing Python
  mechanism): `wf`, `nodup`, `strat`, `ttuDirect` (TTU tuplesets
  direct-only; since `TK106`, 2026-09-26, refused at parse for tainted tuplesets too,
  `_validate_tuplesets_direct`), `matchDecl`, `ranked`, `objWild`
  (object-wildcard shapes never on derived relations), `storeValid`. Graph
  theorems only.
- `hF : W4Fragment S T` (`FullScope.lean`) — the **honest fragment carries**:
  scope restrictions the current proof needs that Python admission does NOT
  imply (each a documented gap — `history/ROADMAP.md` "W4 — honest gaps").
  `structure W4Fragment` has exactly **TEN** fields since E-chain leg 5 (2026-08-05)
  split the single `computedOnly` into five SHAPE conditions on a derived def:
  `computedOrDirect` (a boolean tree over `computed` refs AND `direct` grant arms —
  `.ttu` leaves still banned), `directArmsBare` (its `Direct` arms carry only BARE
  restrictions), `directArmsConcrete` (…and no wildcard-flagged ones),
  `computedOnlyOperands` (its DERIVED operands are themselves `ComputedOnly` — only the
  top def may carry a `Direct` arm), `noUnionDirects` (its `Direct` arms sit under
  `inter`/`excl` only, never union-reachable — the canonical `but not`). Then the five
  carried over verbatim:
  `twoStrata` (≤ 2 derived strata; attack-confirmed load-bearing), `wsBare`
  (every declared wildcard restriction is bare `[T:*]`), `bareStar` (stored
  star subjects bare, objects concrete), `ttuStarFree` (no stored star subject
  feeds a TTU tupleset), `term` (derived relations never TTU targets nor
  stored userset-subject predicates). Graph theorems only.
  **There is NO `rootB` field:** it (and `RootBoolean`) were DELETED 2026-07-17, so the
  derived-def ROOT operator is unrestricted and union-/computed-rooted derived defs are
  in scope. **There is NO `computedOnly` field either, since leg 5** — see the five
  clauses above. The ADD-ONLY store
  restriction is likewise not a field — it was a property of the chain, and since
  2026-07-19f the chain carries a scoped `remove` constructor (see `h : ReachedBy` below,
  which states both facts correctly; only this field list had gone stale).
  **Vacuity warning — RETIRED (T2b/T3/T6 2026-08-05, T2a 2026-09-23).** `computedOnly` (with the then-narrow
  `GraphAdmission.storeValid = StoreValidRules`) is what USED to make the final graph
  theorems VACUOUS on `Direct`-arm derived stores (`can_view: [user] but not blocked`).
  E-chain leg 5 widened both, so T2b/T3/T6 and the Exec finals now COVER that shape
  (`W4WitnessDirect.final_applies`). T2a `graph_reached_inv` followed on 2026-09-23
  (`P5`): until then it also took a third bundle `W4NarrowT2a` (schema-wide
  `ComputedOnly` + the narrow `StoreValidRules`); that bundle is deleted and T2a now takes
  these same two bundles (`W4WitnessDirect.reached_inv_applies`). See `FINAL_REVIEW.md` §3.0 and
  `docs/p5-negedgefree-under-leaf-routing-2026-09-23.md`.
- `h : ReachedBy σ S T` (`FullScope.lean`; `ReachedBy := ReachedByW3d2E`) —
  `σ` is reached from empty by the OPERATIONAL chain: admitted logged
  rule-routed writes interleaved with state-derived two-round cascade legs —
  the model of the synchronous v1 Python write path. As of 2026-07-19f the chain
  carries a `remove` constructor — gated on removing a validly-stored tuple
  (`t ∈ T`) from a drained prior state (`cascadeKeys = []`), with the pre-remove
  store's disciplines carried, faithful to `TupleSource.remove` — so T2a/T2b cover
  retraction at that scope. The Exec driver DRIVES removes end-to-end too
  (2026-07-19, `graphRunOps` / zcli `"ops"`; `test_conformance_remove_graph.py`),
  so remove-correctness is both proved over the chain AND driven end-to-end.
- `hq : Drained S σ` — no dirty derived key (`cascadeKeys S σ = []`); the
  Python invariant at every commit boundary (§7.8). Read correctness holds
  exactly here; mid-drain states are honestly stale.
- Query scope (graph side): `hqs` — a star-NAMED subject must be
  bare-predicate; `hqo` — the query object is concrete
  (`q.object.name ≠ STAR`).

`GraphAccepts S` (the decision-15 scope predicate, `GraphIndex/State.lean`)
survives as orientation, not as a theorem hypothesis: `w4_within_scope`
(`FullScope.lean`) proves `GraphAdmission ∧ W4Fragment → GraphAccepts` — the
proved fragment sits INSIDE the accepted class. **The converse is false:**
`GraphAccepts` admits schemas outside `W4Fragment` (union-rooted taint, > 2
strata, `PDerivedTTU`/`PDerivedUserset` leaves, … — the honest-gaps list); no
theorem covers that surplus.

| ID | Lean name (file) | Actual proved statement |
|----|------------------|-------------------------|
| **T0a** | `sem_fuel_stable` (`Spec/WellDef.lean`) | `hStrat → hDecl → ∀ f ≥ fuelBound S T, semAux S q.subject T q f … = sem S T q` — fuel-stability of the executable evaluator over declared stores. (There is NO relational `Sem`; the Phase-0 "relational ≡ executable" T0a was never built — §3.) |
| **T0b** | `stratify_none_iff_cycle` / `stratify_topological` (`Spec/WellDef.lean`) | `stratify` fails exactly on a derived-dependency cycle; on success, stratum assignment is topological (dependencies respect the layering). |
| **T1** | `setEngine_correct` (`SetEngine/Correct.lean`) | `SetEngineModel.check S T q = sem S T q` — **unconditional**, for every schema, store and query. Full scope. (Until 2026-09-06 the statement carried three underscored, unused binders `_hWF → _hStrat → _hValid →`; all three were deleted — the equality never depended on them.) |
| **T2a** | `graph_reached_inv` (`FullScope.lean`) | `hA → hF → h → Inv S σ` — the 8-clause invariant (I1–I3 structural + the four I6 residue-hygiene clauses) at EVERY operationally-reached state, dirty keys and mid-drain included. (The Phase-0 shape additionally claimed `materialized = materialize S (netTuples ops)`; **no such state-equality theorem exists** — state-level conformance is an open item, §10.) |
| **T2b** | `graph_correct` (`FullScope.lean`) | `hA → hF → h → hq → hqs → hqo → GraphModel.check σ q = sem S T q` — at every fully-drained reached state, derived AND untainted queries. |
| **T3** | `backend_equivalence` (`FullScope.lean`) | **exactly T2b's hypotheses** (`hA → hF → h → hq → hqs → hqo`; the extra `hValid` was deleted 2026-09-06) ⟹ `SetEngineModel.check S T q = GraphModel.checkPublic σ q` (T1 ∘ T2b, transitivity through `sem`; same scope as T2b, never wider — and, since 2026-09-06, **instantiated**: `W4WitnessDirect.equivalence_applies` and `Exec.lean::graphRunOps_directArm_backend_equivalence`, the latter a closed `∃ σ` at a concrete executed store where both backends answer `true`). **The graph side is the PUBLIC read since 2026-08-28c** — `graph_correct` (T2b) itself remains over the unfenced `GraphModel.check`. |
| **T4** | `pathCount_addEdge` / `pathCount_removeEdge` (`GraphIndex/Closure.lean`) | acyclicity ⟹ add/remove of a direct edge preserves `p = #paths` (the counting theorem; the DAG hypothesis is enforced by §7.3). |
| **T5** | `runCascade2_no_abort` / `cascade2_drains` (`GraphIndex/CascadeStrata.lean`) | the two-round cascade drains every dirty key, and the scheduler's abort branch is provably dead at ≤ 2 derived strata (`hLU2`; attack-confirmed LIVE at 3 strata — which is why `twoStrata` is an honest carry). |
| **T6a** | `exclusion_effective` (`FullScope.lean`) | T3's hypotheses + `hDeny : sem S T q = false` ⟹ BOTH backends deny — with real exclusion content at this scope: a subject removed by a `but not` operand is denied by both (`exclusion_effective_w3c` exhibits the under-a-star-grant case). |
| **T6b** | `no_ghost_grant` (`FullScope.lean`) | T2b's hypotheses + `sem S T' q = false` on the chain's own store `T'` ⟹ the graph denies at any fully-drained reached state — no stale edge or residue row survives the drain. (NOT the Phase-0 "removing the last supporting tuple" form; but as of 2026-07-19f the chain DOES carry a scoped `remove` constructor — retraction of a validly-stored tuple `t ∈ T` from a drained prior state — so post-remove drained states are reached states this theorem now covers at that scope. The Exec driver DRIVES removes end-to-end too as of 2026-07-19 (`graphRunOps` / `test_conformance_remove_graph.py`).) |
| **T6c** | `wildcard_scoping` (`Equiv.lean`) | `restrictionMatches rs tup = true → ∃ r ∈ rs, tup.subject.type = r.1` — a `T:*` grant can never leak to a subject of another type; both backends inherit it through T1/T2b + the shared leaf structure. |

T3/T6a/T6b are corollaries in `FullScope.lean` by rewriting with T1/T2b — at
the same `GraphAdmission + W4Fragment` scope as T2b. Non-vacuity: the
hypothesis bundles are machine-checked inhabited by a real compiled boolean
schema/store (`W4Witness`); the honesty caveat on the joint drained-state
witness is in `FINAL_REVIEW.md` §2.

*Historical note (superseded shape).* The table originally published here
stated T2a/T2b/T3/T6 over `hAcc : GraphAccepts S`, an abstract
`hReach : ReachedBy σ S T`, and an `Inv` hypothesis, and said "T3 and T6 are
corollaries proved in Lean" in that shape. The abstract-closure versions were
**deleted as false** (2026-07-10) and the obligations re-proved over the
operational chain with the provenance-split bundles above. The W1 pure-direct
versions survive under `*_direct` names in `Equiv.lean`.

---

## 9. What the proof buys over the existing tests (targeting)

`correctness.md` §2–3 already gives four independent evaluators + paranoia + a
hypothesis campaign. The formal effort is aimed where sampling is weakest:

1. **Unbounded generalization** — T1 quantifies over all `S,T,q` (T2 over all
   of them within the `GraphAdmission + W4Fragment` scope, §8); tests sample.
2. **The counting-IVM-under-acyclicity crux (T4)** — the group-inverse argument
   whose failure needs a rare diamond+remove+re-add; `theory.md` §1.2 states it,
   nothing proves it.
3. **Cascade settling order (T5)** and the **edge-hit-ignores-`neg` disjointness**
   (§7.6) — cross-module obligations that no single per-commit invariant checks
   (I9 is test-only).

---

## 10. Conformance (how Python is pinned to `sem`) — as built

*Revised 2026-07-12 (third pass — remove-path + generated-schema gates added;
second pass added the state + enumeration gates): this
section originally recapped the PLAN (C0–C4 — six-way answer conformance
including rejection outcomes, state-level structural comparison, exhaustive
small-scope enumeration). `FINAL_REVIEW.md` §1 is the authoritative
clause-by-clause check. What exists (`formal/verify.sh` step 5;
`formal/conformance/`; **0 skips, 0 xfails** enforced —
differential-conformance comparisons plus gate-tooling unit tests [the
sorry-scanner + the zcli-runner retry]. The totals and the per-file breakdown are
GENERATED into `FINAL_REVIEW.md`'s counts block, re-checked by `verify.sh` step 4e,
and govern; the gate also carries `-ge` floors (`MIN_CONF_ALL` = `MIN_CONF_HEAVY` +
`MIN_CONF_REST`), but a floor is not a measurement — read the generated block
rather than quoting):*

- **C0 — correspondence table**: `CORRESPONDENCE.md`, the auditable Lean-def ↔
  Python-`file:line` map, with the known intentional divergences listed.
- **Answer conformance — check-verdict level, five corners**:
  - `test_conformance_spec.py` — Lean `sem` (zcli) × independent oracle × real
    `SetEngine`, every spec-scope corpus (`SCHEMAS` plus the
    `TTU_USERSET_SCHEMAS`, `SELF_REFERENTIAL_SCHEMAS` and `MULTI_STRATUM_SCHEMAS`
    (`three_strata_chain`) corpora kept out of the graph-side gates; the four-dict
    total is in `FINAL_REVIEW.md`'s generated counts block);
  - `test_conformance_random.py` — the same comparison over seeded randomized
    substores per corpus;
  - `test_conformance_graph.py` — the Lean OPERATIONAL graph model (zcli mode
    `"graph"`, whose verdicts are covered by `graph_correct` via the driver
    honesty theorems `graphRun_reached`/`graphRun_check_eq_sem`) × the real
    Python `WildcardIndex`+`DeltaProcessor` × `sem`, over every in-fragment
    corpus (incl. two designed attack corpora). **Scope caveat:** one of them,
    `direct_arm_exclusion`, is listed in `GRAPH_FRAGMENT` but machine-checked to be
    OUTSIDE the final theorems' hypotheses (`FullScope.lean::fragment`), so its comparisons
    are a differential test between implementations, not coverage by `graph_correct` —
    and the CLI never gates on `GraphAdmission`/`W4Fragment`. See `FINAL_REVIEW.md` §3.0;
  - `test_conformance_direct_arm.py` — the same corpus at the C-chain
    `graph_correct_w3d2_d` scope;
  - `test_cli_mode.py` — zcli dispatch fail-closure: an unknown or
    non-string `"mode"` is rejected with its own exit code, and an `"ops"` stream
    supplied in spec mode is rejected with rc **5** rather than silently ignored (full
    rc enumeration: 0 answers-or-state / 1 usage-parse / 2 admission / 3 not-drained /
    4 unknown mode / 5 `"ops"` in spec mode), so spec answers can never masquerade as
    graph answers and an op stream can never be dropped.
- **The shared query grid** (`formal/conformance/grid.py` — the single source
  for all three answer suites): stored-tuple-derived targets PLUS every
  schema-DECLARED `(type, relation)` unioned type-aware, so derived/boolean
  roots are queried on every corpus (before this upgrade the grid derived its
  targets from stored tuples only, and corpora whose boolean root is
  derived-only were never queried on it — the boolean-root conformance
  evidence was vacuous exactly there); plus userset-shaped subjects
  `(relation, type, name)` over a bounded pool (first 2 concrete names + a
  ghost per type). Star subjects stay bare-predicate; the concrete-named
  userset queries sit inside the proved graph query scope (`hqs` constrains
  only star-NAMED subjects).
- **C4 — the gate** (`formal/verify.sh`, fail-closed): lake build; 0 `sorry`
  tokens AND 0 build-log sorry warnings; zcli builds and the binary's presence
  is preflighted (a missing binary would make every Lean comparison skip);
  axiom audit with report-count equality (exactly one observed report per
  `#print axioms` command in `Audit.lean` — **460** of them as measured 2026-07-29; only
  `propext`/`Classical.choice`/`Quot.sound`); the conformance step fails on
  ANY skipped test or zero passes. Interpreter overridable via `ZANZIBAR_PY`.
  **What the gate did NOT do** (zero-trust review 2026-07-26): the "expected" audit
  count was derived from `Audit.lean` itself and compared for equality with no floor, and
  the conformance step asserted only `skipped == 0 && passed > 0` — so deleting audited
  theorems or a whole conformance suite kept it green, and `xfailed` was not parsed at
  all. Closed by the 2026-07-26/27 hardening: hard floors (`EXPECTED_MIN_AUDITS` /
  `MIN_CONF_ALL` / `MIN_TESTS_ALL` — the values live in `verify.sh`, are echoed in
  `FINAL_REVIEW.md`'s generated counts block, and ratchet upward; one has been raised
  since), the audit IDENTITY pin, the headline
  STATEMENT and DEFINITION pins, the `CORRESPONDENCE.md` anchor pin, and zero-tolerance
  `skipped`/`xpassed`/`deselected` parsing. The counts in this document are still dated
  measurements, not the floors — re-measure.

- **C2 state-level conformance** (2026-07-12m): `test_conformance_state.py` —
  the Lean graph model's FINAL STATE (zcli mode `"graph-state"`: the same
  `graphRun` fold and rc 2/3 gates as graph mode, emitting the canonical
  direct-edge set + residue rows) diffed against the Python graph index's
  final SQL state (stored pairs and `Residue` rows decoded through `Node`), every
  in-fragment corpus, under the SIX documented projections of
  `formal/conformance/extractor.py` — P1–P5 and P7 since **P6 retired 2026-09-05**, the
  numbering deliberately left alone (P1 closure rows / P2 bridges — inert, RE-MEASURED
  on 2026-07-29 over the 23 corpora then in the fragment: 477 raw pair rows, 0
  dropped by P2 / P3 multiplicity,
  narrowed 2026-07-29 to the DERIVED arm only, the untainted arm now compared exactly /
  P4 empty residues / P5 node GC, under which no `Node` row is compared at all /
  ~~P6 leaf-family split~~ — RETIRED 2026-09-05, the model's logged write now folds the
  leaf-routed closure and those 76 rows are compared directly (`compared against Lean`
  189 → 265, measured 2026-09-05 over the 25 corpora then in the fragment) /
  P7 `Residue.version`, declared 2026-07-27 — a MODELLING gap, not
  a representation difference: Lean's `Residue` has no version field, so I7 is gated by
  nothing formal).
- **C3 exhaustive small-scope enumeration** (2026-07-12m):
  `test_conformance_enum.py` — ALL stores of ≤ K tuples from the declared
  tuple space over 2 names/type, **six** fragment shapes at a per-shape K of 3 or 4
  (163 + 163 + 299 + 57 + 176 + 163 = **1021 stores**, per-shape space size / K / store
  count all asserted), spec × oracle × set engine over the shared
  grid; plus `test_conformance_enum_state.py`, a state-level leg over a deterministic
  stride-4 sample of **257 of those 1021**.
- **Remove-path answer conformance** (2026-07-12):
  `test_conformance_remove.py` (80 tests at this 2026-07-12 revision; since extended —
  the live per-file count is in `FINAL_REVIEW.md`'s generated counts block) — the
  REAL `SetEngine` driven through seeded
  interleaved add/remove/re-add sequences (all spec-scope corpora ×
  5 seeds) == `sem` (zcli) × oracle on the FINAL store; plus Python-internal
  convergence pins: driven == fresh `rebuild()` over the grid AND at id-free
  state-fingerprint level (interner keys/refcounts, population masks,
  node_sets/member_of, flow edges), and an add-all/remove-all/re-add churn
  test asserting complete emptiness mid-cycle. **Extended 2026-07-13** to the
  real GRAPH index: the SAME sequences/seeds through `WildcardIndex`
  +`DeltaProcessor` (synchronous v1 write path, I5 leaf-routing symmetry) ==
  oracle on the accepted final store, driven graph SQL state (`snapshot_rows`
  + id-free symbolic residues) == a fresh add-only build's, and a full-churn
  test asserting the graph drains to a fresh-EMPTY state with I12 non-mutation
  on a rejected repeat remove. Both Python remove paths are now pinned; the
  Lean-side remove leg is now CLOSED too (2026-07-19f) at the validly-stored +
  drained-prior scope (the `remove` constructor on `ReachedByW3d2`/`C`/`E`;
  faithful to `TupleSource.remove`), and the Exec driver DRIVES it end-to-end
  (2026-07-19, `graphRunOps` / zcli `"ops"`; `test_conformance_remove_graph.py`
  differential-gates seeded add/remove/re-add streams == the real Python graph
  index == oracle on the erased store, at ANSWER level) — **over every in-fragment
  corpus EXCEPT `direct_arm_exclusion`**, which `test_conformance_remove_graph.py::_REMOVE_EXCLUDED`
  excludes via `_REMOVE_EXCLUDED` because the chain's remove guard is stated over plain
  `StoreValidRules`, under which a Direct-arm-under-exclusion tuple is inadmissible, so
  `removeGateB` fail-closes on essentially every seeded stream there. The guard's
  validly-stored scope decision was **APPROVED by Avery (2026-07-19)** — no open flag
  remains.
- **Generated-schema answer conformance** (2026-07-12):
  `test_conformance_generated.py` — 40 seeded generated schemas + stores
  (a deterministic re-implementation of the hypothesis `schema_asts`
  strategy, no hypothesis dependency), shapes OUTSIDE the curated corpora,
  spec == oracle == real `SetEngine` over the shared grid — closes the
  disjoint-pools gap at answer level, spec-side.

What the plan proposed and was **NOT built** (`FINAL_REVIEW.md` §1/§4):

- The plan's "rejection outcomes" corner of C1: there is no six-way
  rejection-outcome comparison; what is exercised is zcli's own refusal
  surface (admission rc 2, not-drained rc 3, unknown-mode rc 4, `"ops"`-in-spec rc 5)
  plus the repo-wide validity parity of the existing test matrix.
- **No Lean model of the bulk build constructor**
  (`src/zanzibar/graphindex/closure_stream.py` + `src/zanzibar/graphindex/bulk_build.py`), which is the DEFAULT
  `build_index` path (`bulk=True`) and an entirely separate constructor of index state
  from the incremental write path the `ReachedBy` chain models. Its only net is a
  Python-vs-Python differential identity gate (`tests/test_tk28_streaming_build.py`, `tests/test_bulk_build.py`).
  `FINAL_REVIEW.md` §3 item 6; `CORRESPONDENCE.md` §7/§8.1.
- **No model of the concurrency / multi-instance layer** — `_lock_store`,
  `TupleSource._lock_source`, the writer lock ordering, `catch_up_evaluator` /
  `SetEngine.apply_logged` replica tailing, per-`Session` state. `CORRESPONDENCE.md` §7
  gives the reasoned out-of-model argument (a replica's state is the fold of a log
  PREFIX, so T1 applies pointwise); it is reasoned, not machine-checked, and the
  optional TLA+ phase was never started. `FINAL_REVIEW.md` §3 item 5.

The Lean spec is **executable**, so the same artifact is proof subject and CLI
oracle.

---

## 11. Ambiguities & resolutions (for the checkpoint)

Each must be resolved or escalated before Phase 1 Lean. Proposed resolutions given;
**A1, A4 want explicit user sign-off.** *(2026-10-13: A1 is decided, see its entry.)*

- **A1 — Cascade-as-precondition vs invariant.** The Python relies on *convention*
  that every boolean write runs `run_cascade` in-txn; I9 (the only fixpoint check)
  is test-only (§7.8, §7.7). *Proposed:* the Lean graph model bakes the cascade into
  each write op (so `Inv` always holds and T2 is provable), and we record in
  `formal/README.md`'s honesty section that the Python's fixpoint correctness rests
  on that always-call convention, not a per-commit gate. This means T2 proves the
  *algorithm* correct; it does **not** prove the Python never forgets to call it.
  **Escalate: is that scope boundary acceptable, or do you want a Phase-7-style check
  that the write paths always cascade?**
  *Decided 2026-10-13 (`TK3`). The user delegated decisions of this kind to the model
  on 2026-09-12 (`CLAUDE.md` "Who decides"), so this is no longer waiting on sign-off.
  Both halves of the question get an answer.* (1) The proof scope boundary is
  accepted. Lean cannot speak to whether Python calls a function, so baking the
  cascade into each modelled write op is the only faithful model, and the README
  honesty section states the limit. (2) A check that a boolean write cascaded is
  wanted. A skipped cascade makes the graph index silently disagree with the set
  engine, and the exported `WildcardIndex` API lets a caller skip it, so a mechanical
  refusal beats a documented convention. The intended shape is an O(1) per-transaction
  check, outside the paranoia tiers. It is not a whole-store audit, and it is not a
  "no change after the last frontier" comparison: the cascade's own reconcile-time
  GC makes changes late (`tests/test_tk79_subject_gc_strip_arm.py`), so that comparison
  is REASONED to misfire. The check is not built yet; `TK3` carries it. The
  never-SCHEDULED half of I9 (a production entry point for `audit_fixpoint`) is `TK85`.
- **A2 — Provisional-False recursion vs stratum iteration.** The oracle uses
  Tarjan-lowlink provisional-False; the plan proposes per-stratum fixpoint iteration.
  *Proposed:* define the executable `sem` by stratum iteration (cleaner to prove
  T0a/terminating), and prove it agrees with the oracle by answer conformance
  (§10) rather than
  by matching the oracle's exact control flow. For stratifiable schemas the two
  coincide; that coincidence is asserted empirically, not proven. Acceptable because
  the oracle is being *demoted*, not verified. *(Outcome: the built `sem` went the
  OTHER way — oracle-style fuel-bounded recursion, not stratum iteration; the
  `Spec/Semantics.lean` docstring logs the refinement of this item. See §3.)*
- **A3 — Undefined reference = empty (spec) vs compile-reject (graph).** The oracle
  treats an undeclared `(o_type, rel)` as constantly False (`oracle.py::Oracle.check.sat`); the
  production compiler may reject. *Proposed:* `sem` follows the oracle (undefined ⇒
  empty); fold "compiler rejects" into `WF S` so graph theorems never see such a
  schema. Verify the compiler's actual behavior in Phase 0.5 and adjust `WF`.
- **A4 — Store as set vs graph multigraph.** The spec `Store` is a set; the graph
  layer counts multiplicity, with idempotence added by `zanzibar.store`
  (§7.9). *Proposed:* the graph model op sequence applies connectedstore-style dedup
  (add is a no-op if the tuple is present; remove deletes) so its edge multiplicities
  stay in `{0,1}` per tuple and match the set semantics. **Escalate: confirm we model
  at the store (deduped) boundary, not the raw multigraph `WildcardIndex`
  boundary** — this changes which Python `add_tuple` the correspondence table points
  at (source.py vs wildcard.py).
- **A5 — `-O` assert-stripping.** Several core invariants are `assert`s
  (`core.py` counting/refcount/dangling-edge; §7.2, extraction surprise #4). The Lean
  model treats them as *proven* postconditions; the honesty note records that the
  Python only *checks* them when assertions are enabled. No proof impact; documentation
  only.
- **A6 — Interner/id-recycling & SetOps out of scope.** Confirmed non-goal (plan §1);
  the set-engine model uses abstract keys. The prior security audit found the
  recycling sound; the repo's existing property tests cover it (the planned C2
  state-level conformance was not built — §10). No spec impact.
- **A7 — Object-wildcard shapes have no DSL syntax.** They enter via
  `object_wildcard_shapes` constructor args (CLAUDE.md gotcha). The spec must take
  the object-wildcard shape set as a *parameter* of `S`, not parse it from the DSL.

---

## 12. Glossary

- **`sem` / perfect model** — the stratified-Datalog¬ least-fixpoint denotation of
  `(S, T, q)`; THE definition of correct (§1, §5).
- **taint / derived** — a relation reaching a boolean operator; changes the graph
  *representation*, never `sem` (§4.3).
- **residue** `(stars, neg, upos)` — the canonical star-closed member set per
  (object, derived relation) (§7.6).
- **counting theorem** — `p' = p ± p̂·p̂`; basis of exact incremental closure (§7.2, T4).
- **strict ∀⇒∃** — "granted on all S" ⟹ "reaches some S" only if a concrete instance
  exists (§5.4, §7.4).
- **Adjudication event** — any disagreement between spec/oracle/backends: stop and
  ask the user (plan §8.2).
