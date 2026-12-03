# Atlassian-on-zanzibar: the board plan (2026-12-03)

**Status: ACTIVE-PLAN** (docs/README.md §3). Written 2026-12-03 by the executive-decision
advisor (CLAUDE.md § Who decides; `claude-fable-5-1`, read-only, session 2026-12-03a). It
turns DEC-24 (owner, verbatim, 2026-12-03) and the audit
[`atlassian-integration-triage-2026-12-03.md`](atlassian-integration-triage-2026-12-03.md)
into rows, sizes, priorities and one design call. **Every recommendation here is a
PROVISIONAL agent call** until the owner reviews it; the coordinator files the rows through
engine ops and records this file on each row. Nothing other than this file was changed.

**Provenance labels.** READ = first-hand read of the named file/symbol on 2026-12-03.
BOARD = `context-engine task show/list` on 2026-12-03. REASONED = inference, not run.
UNVERIFIED = not checked here. The audit's RAN results are cited as **AUDIT-RAN** (a
subagent's evidence, not a finding; a verifier is re-running them in parallel). Line numbers
are dated 2026-12-03 and rot; `file::symbol` is the citation.

Corrections go at the top of this section, dated.

---

## 1. What the owner decided (DEC-24, READ)

> "our current perf/speed seems fine, this delta is largely batching features, and the rest is
> benchmarks and even more tests (some against a specific jira schema) which is pretty much
> correctness and scalability which i am interested in. jira migration is the other repos job
> yes, but ensuring support for it (or for any arbitrary schema really) and correctness should
> be here."

Read against the standing records (READ): DEC-8 / `decision-log.md` § "The project goal"
(2026-09-22c: honest and legible assurance, not wider; perf not a goal; stop widening the Lean
fragment), DEC-22 (G1 equivalence attempt, G2 correctness, G3 usable; perf a *bound*: "if the
index runs significantly slower than brute force then it's not a very good index"), DEC-17
(service wrapper retired, "no consumer"), `docs/charter.md` G-1..G-3, `docs/criteria.md`
AC-1..AC-6.

What DEC-24 changes (REASONED): (i) *correctness over arbitrary schemas* now has a concrete
yardstick, the Jira/Confluence shapes, so "a schema the graph refuses" is no longer a neutral
AC-3 outcome when the set engine and the oracle both serve it; (ii) *scalability* is named as an
interest, which re-admits benchmarks and large fixtures (not perf tuning); (iii) *batching* is
wanted but described as the bulk of the delta, not the interest, so it ranks below (i) and
(ii). What it does not change: the migration compiler, the Data Center differential and the
HTTP service stay in the app repo (DEC-17 stands); the Lean fragment is still not widened for
its own sake.

## 2. The technical finding this plan turns on

AUDIT-RAN (triage, "Probe" and "Correction" tables; UNVERIFIED here, verifier running):
Confluence page view is a per-ancestor intersection. Its faithful encoding is **positive
(monotone) recursion through `and`**:

```
type page
  relations
    define parent: [page]
    define root_space: [space]
    define open: [user:*]                 # stored on every unrestricted page
    define allowed: [user, group#member]  # the page's own restriction list
    define view: (view from parent or space_view from root_space) and (open or allowed)
```

The set engine and the oracle serve it (READ `src/zanzibar/schema/boolean.py::_stratify`
comment: "GRAPH-only: the set engine evaluates it as a least fixpoint"; READ
`tests/oracle.py::Oracle.check` lowlink memo guard, which makes provisional-False recursion
sound for positive programs). The graph index refuses it at compile
(`boolean.py::_stratify` -> `CyclicDerivedDependency`), and `Store` with it, because the
delta processor evaluates "no recursion anywhere -- ... derived leaves read persisted
edge+residue state of strictly earlier strata" (READ `src/zanzibar/graphindex/processor.py`
module docstring). Recursion through a `but not` subtrahend is a different thing: it is
refused at *parse* in both parsers since TK114 (READ `parser.py::_validate_stratified_negation`)
and stays refused; it has no single meaning, so there is nothing for the backends to agree
on. A `perm_parent` split (a second parent link that skips unrestricted pages) shortens
chains but still needs the same feature.

So today, for the one schema shape the owner's app most needs, the library's two backends are
**not** equivalent: one answers, one refuses. Under CLAUDE.md § Who decides ("if the two
backends disagree, the default assumption is that the Python is wrong and should be fixed"),
that is a library gap, not an app workaround. The every-level workarounds the audit tried
(explicit complement tuples, D) fail open on later space joins and cannot complement a
`group#member` list at all (AUDIT-RAN + REASONED, triage § Correction).

## 3. The ranked table

Sizes: S < half a session; M one session; L several; XL many, with a Lean leg. Priority
vocabulary and budgets: `docs/README.md` §4 (`NOW` exactly 1, `NEXT` at most 5). "id" is the
candidate letter from the brief; new rows get `TK-n` ids at filing.

| # | cand. | title (<= 90 chars) | size | pri | deps | why (one line) |
|---|---|---|---|---|---|---|
| 1 | B | Reference Jira + Confluence fixtures (every-level intersection, perm_parent) through matrix, lookup oracle, hypothesis | M | **NOW** | - | The test A must turn 4-way; lands first as the 3-way (set+oracle) truth plus a positive pin that the graph refuses today, so the gap is measured in a tracked test, not a triage doc |
| 2 | A | Graph index: positive recursion through derived relations (SCC fixpoint cascade; oracle-pinned) | L (XL if Lean modelled) | **NEXT** #1 | B | The one shape where the backends disagree on the owner's schema; equivalence is the primary consideration (§ Who decides) |
| 3 | C | Out-of-fragment schemas warn (`UnprovenExtensionWarning` from `w4_fragment_report`) + opt-in strict raise | S | **NEXT** #2 | - | Honesty: seven of ten fragment fields are SILENT; an app can only make a "conscious per-schema choice" if the library says so; narrows nothing |
| 4 | D | Scale fixture + benchmark: 1k users, nested groups, ~1M issues, ~300k restricted pages; check/lookup/write, cold rebuild, bulk build | L | **NEXT** #3 | B (schemas) | DEC-24 names scalability; this is the motivating measurement every perf row (TK-228/230/231/159) and TK-34 are fenced behind |
| 5 | - | TK-146 hypothesis replay can fake a sabotage catch | S | **NEXT** #4 (stays) | - | The sabotage instrument for everything above; B's and A's "seen red" claims are not trustworthy until it lands |
| 6 | - | TK-308 fuzz on push, babysat (DEC-22) | S | **NEXT** #5 (stays) | - | Owner-decided, cheap, CI-config commit of its own; keeping a decided S item unranked just makes it a nag |
| 7 | F | Batch check API: `check_many` / token semantics, parity-pinned against N single checks | S-M | LATER #1 | - | "batching features" (DEC-24); promote to NEXT as soon as a slot drains; no deps |
| 8 | E | Churn benchmark: subtree move, big-group membership change, restriction toggle near root (both Confluence encodings) | M | LATER | D, A | Measures what A's revoke strategy costs on the app's real churn; decides whether A needs counting/DRed refinement |
| 9 | J | Randomized multi-replica revoke -> tokened-read test (SQLite + PG leg) | M | LATER | - | Scalability/HA correctness with no randomized coverage today (triage item 20); the PG leg is easy to think you ran |
| 10 | G+H+I | `lookup_bitmap` over a CALLER-supplied stable id map (+ exclusions travel) + pg_roaringbitmap round-trip test | M | LATER | F | Batching the app asked for, without reversing the "key is the surrogate" position: the id space stays the app's, the library accepts it |
| 11 | - | TK-266 bulk-merge write path (SOMEDAY -> LATER) | L | LATER | D | Its own trigger ("a concrete large-batch ingest need") has arrived; the design sketch exists |
| 12 | - | TK-148, TK-309, TK-305 (NEXT -> LATER) | S/M/S | LATER | TK-146 | Demoted to make room; all three keep their rank order among themselves; B adds the tests TK-309's AC-1/AC-3 claims should tag |
| 13 | L | TK-288: correct stale text (zcli has five modes; `mode="fragment"` exists) | S | LATER (stays) | - | A `task comment` with the READ evidence, not a new row; the generic "decide any fragment Prop" ask still stands |
| 14 | K | Differential lookup/lookup_reverse on reference schemas + imported tuples | - | merged into B | - | B's acceptance already runs `tests/test_lookup_oracle.py` over the fixtures; a separate row would duplicate it |
| 15 | M | Token carrying store id | - | **drop** | - | TK-166 closed with foreign-token refusal (READ triage item 4); a signed/opaque wrapper is the app's; refile only on a measured need |
| 16 | N | Explain / derivation path | - | **drop** (note on TK-262) | - | A new read surface with no Lean model while the three existing ones are unmodelled (TK-262); the app can derive a path from `expand` + the schema; revisit on a concrete UI need |

Net board effect (BOARD, today: NOW TK-146; NEXT TK-148, TK-305, TK-308, TK-309): NOW = B;
NEXT = A, C, D, TK-146, TK-308 (five, at cap); TK-148, TK-309, TK-305 -> LATER; TK-266
SOMEDAY -> LATER; new LATER rows F, E, J, G. TK-146 leaves NOW on a note that its 2026-11-22a
promotion was itself "a placeholder pick, cheap to undo" (BOARD, its log).

### Order of work

1. **TK-146** (S) and **TK-308** (S) first, in parallel, by any session: they are the
   instrument and a decided config change.
2. **B**: file the fixtures, record `w4_fragment_report` for each (expect
   `in_fragment=False`, failures at least `twoStrata`, `computedOrDirect`,
   `computedOnlyOperands` for the recursive one; the flat Jira schema may be in-fragment).
   Land them 3-way through `ParityEngine` (`graph_drop_reason` set, READ
   `tests/parity.py` ~line 165-177) with a **positive pin** that the graph refuses with
   `CyclicDerivedDependency` (AC-3, honest about today), never an xfail.
3. **C** can go in parallel with B (disjoint files: `compiler.py::derive_schema_info`,
   `reports.py`, a new test).
4. **A**, which flips B's refusal pin into a 4-way matrix run. The pin's flip is the
   acceptance evidence.
5. **D**, then **E** (E needs A for the every-level encoding on the graph side; it can run
   the perm_parent encoding and the set-engine side earlier).
6. **F**, **G**, **J**, **TK-266** as slots drain.

## 4. The design call for A (positive recursion in the graph index)

Weighed against the equivalence goal: the cheapest design that is **correct by construction
for arbitrary data** wins over the fastest; E measures whether it needs refinement.

**Where it lives.**
- `src/zanzibar/schema/boolean.py::_stratify`: stop refusing an SCC whose internal edges are
  all positive. Replace Kahn-over-relations with Tarjan SCCs; a stratum becomes a list of SCCs
  (singletons are today's strata, so existing plans keep their `stratum`). The refusal stays
  for any SCC that carries a negative edge, which from a checked parse cannot happen
  (`parser.py::_validate_stratified_negation` already refuses it; keep `_stratify`'s refusal
  as the second line for hand-built ASTs, with the `REFUSED SHAPE` block reworded to say
  "recursion through `but not`" only). `CyclicDerivedDependency` survives as the class; its
  message changes.
- `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade`: within one SCC, iterate
  to a fixpoint instead of one pass. A derived leaf (`ttu_check` / `derived_check` on a
  relation in the same SCC) reads the *current* persisted state of its sibling; a reconcile
  that changes a key fans out to the keys that depend on it inside the SCC (for `view from
  parent` that is the children of the object, found through the stored `parent` tuples in
  reverse, cf. `_fan_out`). `rounds = len(strata)` becomes a per-SCC loop with a budget tied
  to the frontier shrinking, and the existing quiesce assertion keeps guarding it.
- `backfill` and `audit_fixpoint` walk SCCs the same way (least fixpoint from base facts,
  then the I9 check).

**Adds (monotone):** semi-naive propagation is sound as is: each reconcile recomputes from
committed base + sibling state; new memberships only grow; the frontier empties when nothing
changes. This is exactly the set engine's least fixpoint, computed incrementally.

**Revokes (the hard half).** Recomputing a key from persisted sibling state is unsound when
the data has a cycle (`page:a parent page:b`, `page:b parent page:a` is legal: recursion
through stored tuples stays legal, CLAUDE.md § Gotchas): a membership can keep itself alive
("a views because b views because a views"). Recommended v1: **over-delete then re-derive**
(DRed without counting). On any delta that can shrink a key in an SCC, collect the *downstream
region* (keys reachable from it through the SCC's recursion edges, i.e. the subtree below the
page), clear their derived state for that relation, then recompute the region as a least
fixpoint from base facts and from the region's *boundary* (keys outside the region are
unchanged and already correct). Correct for arbitrary data because the only support a region
key can have is a base fact, a boundary key, or another region key already re-derived in the
same fixpoint. Cost O(region), which for Confluence is "the subtree under the toggled page";
E measures it. Counting (one support count per derived edge) is the v2 refinement if E says
so; it is not needed for correctness and it is where the bugs live (CLAUDE.md § Gotchas on
the fanout cap: "a sound exemption needs a global sign analysis").

**Rejected alternatives.** (a) Lift the refusal only for tree-shaped data (refuse a `parent`
cycle at write time): changes admission semantics the oracle does not have, so it creates a
new divergence to close the old one. (b) Materialise the recursion as closure edges
(`view`-node to `view`-node) and let `ReachabilityIndex` carry it: `and` cannot be expressed
as a closure edge, so the derived predicate still has to be evaluated per object; it would
make the closure describe something other than membership. (c) App-side precomputation
(the audit's D): fails open on later space joins and cannot complement a group (triage §
Correction); it is also exactly the "tolerated workaround" that makes the backends' answers
differ by design.

**How equivalence is pinned.**
- B's fixtures in `tests/fga_schemas/` run 4-way in `tests/test_matrix.py` (handwritten
  expectations + oracle + set engine + graph, both `SetOps`, I9-audited per op).
- `tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES` lists `'cycle'` (`CyclicDerivedDependency`)
  as an ACCEPTED graph-drop reason (READ, ~line 1803 on 2026-12-03). After A, a checked parse
  can no longer produce it, so the entry comes OUT: a graph drop citing a cycle becomes a
  failure, not a tolerated scope rejection (the sabotage: re-add one `_stratify` refusal and
  watch `_assert_recorded_scope_rejection` go red). The generator must then produce
  positive-recursive schemas on purpose, and the stateful `ParityEngine` machine must include a
  `from parent` recursion with data cycles (the revoke case above). The cascade
  replay-from-zero property covers backfill.
- `tests/test_lookup_oracle.py` over the fixtures (K, merged).
- Sabotage before belief (`docs/sabotage-procedure.md`): break the over-delete (skip the
  region clear) and watch the data-cycle test go red; break the fixpoint loop (one pass) and
  watch a two-level restriction go red; record the literal output in the docstrings.
- The existing `paranoia` fixpoint tier (`_check_cascade_fixpoint`) and `audit_fixpoint`
  (I9) extend to SCCs with no new invariant number; the delta-scoped verifier stays.

**Lean stance.** Log it, do not model it now. `W4Fragment.twoStrata` already excludes any
derived relation that depends on a tainted one (READ `reports.py::w4_fragment_report`
`'twoStrata'`), so the recursive-boolean shape is *outside the proved fragment today and
stays outside after A*; nothing proved becomes false, the shipped algorithm for in-fragment
schemas does not change (single-SCC strata degenerate to the current one-pass cascade), and
the Lean cascade model keeps describing the in-fragment code. A entry goes in
`formal/CORRESPONDENCE.md` § 7.1 (cascade-model gaps) naming `_stratify`, `_run_cascade`
and the SCC fixpoint, and `formal/conformance/test_conformance_fragment.py` keeps the
differential pin that `w4_fragment_report` and the Lean `W4Fragment` decider agree the shape
is out. Modelling it (a fixpoint over an SCC in `Cascade.lean`, then re-proving the headline
over it) is the XL leg; DEC-22 says proofs resume "when the new fable and opus models are
out", and DEC-8's corollary "stop widening the Lean fragment" stands until then. Record that
as a SOMEDAY row at A's close (or a note on TK-258, whose `twoStrata` cap this is), not as
part of A.

**Open-cost line (REASONED):** A is L: `_stratify` (S), the SCC fixpoint and fan-out in
`_run_cascade`/`backfill`/`audit_fixpoint` (M), the over-delete region logic and its
data-cycle tests (M), the hypothesis generator change and sabotage record (S-M), the §7 entry
(S). It touches the modelled algorithm's *file* but not its in-fragment behaviour; the gate's
`lean` phase (anchors) must still pass, so keep the modelled symbol names.

## 5. The goal line in CLAUDE.md

READ: CLAUDE.md § Start here, "The current goal (user, 2026-09-22c): make the assurance
surface honest and legible, not wider; perf is deprioritized. Why: `docs/architecture/
decision-log.md` § "The project goal"." CLAUDE.md is 33,202 bytes against
`handoff_lint.py::MAX_BYTES['CLAUDE.md'] = 33500` (READ), so the edit has about 300 bytes of
headroom and should be near byte-neutral.

**Recommendation: amend, do not replace.** The 2026-09-22c goal is not reversed by DEC-24:
"honest and legible" still governs how assurance is added (fixtures and benchmarks that say
what they cover, positive pins, sabotage), and "not wider" was about the Lean fragment, which
DEC-22/24 do not reopen. What is stale is "perf is deprioritized" read as "no benchmarks" and
"not wider" read as "no new tests". Proposed wording (MEASURED 2026-12-03 with `wc -c`: the
current two-line bullet is 191 bytes, the proposal 409, so +218 inside the 298 bytes of
headroom; if anything else grows in the same commit, shorten the pointer first):

> - **The goal (user, 2026-09-22c; refined by DEC-22, DEC-24 2026-12-03): both backends
>   answer identically on any schema an app needs (Jira/Confluence first), with assurance
>   that is honest and legible: tests and benchmarks that say what they cover, before a
>   wider proof. Perf is a bound (not much slower than brute force), not a target.**
>   Why: `docs/architecture/decision-log.md` § "The project goal".

And one dated amendment under `## Amendments` of DEC-8 (an engine op, never a hand edit of
the stamped text) pointing to DEC-24: "2026-12-03: 'not wider' keeps meaning the Lean fragment;
tests, fixtures and benchmarks for arbitrary schemas are in scope (DEC-24)." The
`decision-log.md` § "The project goal" gets the same dated line appended.

## 6. Existing rows: reuse, promote, correct

| row | state (BOARD) | call | why |
|---|---|---|---|
| TK-266 bulk-merge | SOMEDAY | promote to LATER, deps D | its own trigger has arrived; design sketch `docs/architecture/bulk-merge-design.md` |
| TK-288 fourth zcli mode | LATER | comment: stale premise; keep the generic ask | READ `Cli.lean` lists five modes incl. `fragment`; the row's residual (decide any fragment Prop differentially) still stands |
| TK-261 TLA+ layer | SOMEDAY | leave; cross-link J | J is the test-side answer the owner asked for; the formal layer stays SOMEDAY |
| TK-133 widen `term` | SOMEDAY | leave | the app's shapes trip `computedOrDirect`/`twoStrata`, not `term` (AUDIT-RAN G3); not the Lean leg A needs |
| TK-258 remaining leaves / `twoStrata` cap | SOMEDAY | leave; A's close adds the "model the SCC fixpoint" note here | it is the `twoStrata` cap that A's shape sits outside of |
| TK-262 read surfaces in Lean | SOMEDAY | leave; N's "explain" note lands here | a fourth unmodelled read surface before the three are modelled is the wrong order |
| TK-228 / TK-230 / TK-231 lookup perf | LATER / SOMEDAY | leave; deps D (motivating measurement) | `docs/perf-next-round.md` reopening rule; D is the measurement they are fenced behind |
| TK-159 Core bulk insert | SOMEDAY | leave; deps D | same fence; the ~1M-row memory wall is D's territory |
| TK-34 brute-force canary | LATER | leave | DEC-8 says it is perf's first move when perf reopens; D's numbers feed it |
| TK-148, TK-309, TK-305 | NEXT | demote to LATER | room for A, C, D; none is blocked by the demotion; TK-148 waits on TK-146 anyway |
| TK-146 | NOW | NOW -> NEXT | a placeholder pick by its own log; B is the item an unassigned session should take |

## 7. What the coordinator verifies first-hand before filing (REASONED)

- The AUDIT-RAN refusal and the 3-way answers for the every-level encoding (one run of the
  schema in § 2 through `ParityEngine`; the verifier agent running in parallel may already
  have this).
- CLAUDE.md's byte count against `MAX_BYTES` after the goal-line edit (`handoff_lint.py`).

## Open calls

- **NEXT slot for F vs TK-308.** Both are S. I kept TK-308 (owner-decided, nag cost) and put F
  at LATER #1. Cost of the alternative: TK-308 sits unranked a while longer; benefit: the
  owner's "batching" word is visible on the board sooner.
- **A's size label.** L as the Python feature with a §7 entry; XL if the owner wants the Lean
  model in the same row. I recommend L with the Lean leg as a separate SOMEDAY note on TK-258;
  the cost is that the headline theorem does not cover the owner's main schema until proofs
  resume (which DEC-22 already accepts).
- **Whether `parse_openfga_schema` should accept the recursive shape before A lands** (so an
  app can at least construct a `SetEngine`-only deployment through the normal entry point).
  Today the refusal fires inside the parse call that also compiles. Cheap either way; I lean
  to leaving it until A, so there is never a shipped version where `Store` and
  `parse_openfga_schema` disagree about the same text.
- **Reopening the service wrapper (DEC-17).** DEC-17's premise was "no consumer"; there is one
  now. DEC-24 says the HTTP service is the app's, so I did not file it; the owner may still
  want a library-side readiness hook. Not decided here.
