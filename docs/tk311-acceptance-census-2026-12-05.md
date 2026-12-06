# TK-311 acceptance census: what each backend accepts, and the toy Confluence fixture

FROZEN 2026-12-06 (session 2026-12-05c): TK-311 closed; below, the plan as it stood

**ACTIVE-PLAN 2026-12-05** (row `TK-311`; scouting for `DEC-28`). Body is provenance; corrections
are appended dated at the top, FROZEN when `TK-311` closes (`docs/README.md` §3).

Provenance labels: **READ** (first-hand, this agent, 2026-12-05), **RAN** (a probe executed this
session, output quoted, scripts in `%TEMP%/tk311/`, not in the repo), **REASONED**, **UNVERIFIED**.
Line numbers are dated 2026-12-05 and rot. HEAD at read time: `203fdf0`; `tests/` clean.
No subagent was used.

## Verdict (short)

1. The graph index refuses a closed family of schemas that the **standalone `SetEngine` accepts**
   (it catches `UnsupportedByGraphIndex` / `CyclicDerivedDependency`, sets `_ruleset = None`, and
   runs oracle-only). `Store` refuses every one of them, because it compiles the graph side too.
   Deviations (one line each, details in §1):
   - D1 `and` / `but not` under `enable_boolean=False` (opt-in flag; not reachable from `SetEngine`/`Store`).
   - D2 **positive** recursion through a derived (boolean) relation: `CyclicDerivedDependency`. This is
     the one TK-312 lifts (`DEC-25`). Negative recursion is refused by BOTH, at parse (not a deviation).
   - D3 object-wildcard shape on a derived relation (`owc-on-derived`).
   - D4 object-wildcard shape that expands onto a compiled leaf predicate of a derived relation.
   - D5 object-wildcard shape on the TTU tupleset inside a derived relation.
   - D6 object-wildcard shape on the TTU target of a derived relation.
   - D7 star tupleset `[T:*]` whose TTU target is derived.
   - D8 wildcard userset `[T:*#p]` over a derived relation.
   - D9 (hand-built AST only, unreachable from a checked parse) tupleset with computed/boolean arms or a
     userset restriction; untainted TTU reaching a derived target. Both parsers already refuse the first two.
   - D10 data-dependent: a `group#member` data cycle is refused when the schema joins the graph, accepted
     by a standalone `SetEngine` whose schema the graph refused (`ruleset None` switches `_would_cycle` off).
   - Limits (graph-only by nature, separate list, §1.3): `PathCountExceeded`, `ClosureFanoutExceeded`,
     `IndexStalled`.
2. **Q2: no written rule says the backends must accept the same schemas.** The nearest text is the
   owner's own question in `DEC-28` itself, "I thought we said we were going for equivalence in what
   they accept for now?". What exists is an equivalence-of-ANSWERS goal plus a deliberate,
   recorded, family-by-family acceptance gap (decision 15). See §2.
3. **Q3: no, not as a single shape.** Every relation form in the toy `confluence.fga` is sampled by
   another fixture (mostly `gdrive.fga`). The only thing no other fixture has is a combination: a
   positive-only schema in which a TTU's target is itself a pure-TTU relation, across three object
   types (`page` -> `space` -> `organization`). The generators draw that TTU-to-pure-TTU form
   with booleans on almost always. See §3.

## 1. Q1: acceptance deviations

### 1.1 How acceptance works (READ)

- Parse-time refusals live in `src/zanzibar/schema/parser.py` (`_validate_*`, `REFUSED SHAPE` blocks) and
  have an independent twin in `tests/oracle.py`. Both backends call the same checked parser, so a
  parse refusal is **not** a backend deviation (RAN: cases C, K, L below, identical `SchemaError` from
  graph, set engine, Store).
- Compile-time (graph-only) refusals: `src/zanzibar/schema/compiler.py::compile_ruleset` and
  `src/zanzibar/schema/boolean.py::compile_boolean_schema` / `_stratify`.
- `src/zanzibar/setengine/engine.py::SetEngine.__init__` (about line 725-740, 2026-12-05): compiles a
  ruleset, and on `UnsupportedByGraphIndex` / `CyclicDerivedDependency` leaves `_ruleset = None` and
  carries on. The one family it re-raises is `DoublyBridgedShapeError` (a subclass of
  `UnsupportedByGraphIndex`).
- `src/zanzibar/store/schema_io.py::open_graph_index` calls `parse_openfga_schema` unguarded, so `Store`
  refuses every graph-refused schema (RAN: every "Store: REFUSE" below; `tests/test_tk116_oracle_only_setengine.py`
  module docstring says the same of `save_schema`).
- Census of raise sites: `tests/test_tk116_oracle_only_setengine.py::test_every_graph_refusal_site_has_a_witness`
  pins `len(WITNESSES) + len(UNREACHABLE)` against the raise sites in `src/zanzibar/schema/`, zero headroom.
  Seven witnesses, five unreachable-from-checked-parse (READ, `WITNESSES` / `UNREACHABLE`, 2026-12-05).
- The matrix tolerates exactly these on the graph side:
  `tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES` = `'star tupleset'`, `'wildcard userset
  restriction'`, `'object-wildcard shape'`, `'tupleset '`, `'cycle'` (READ, ~line 1798). It is checked by
  `_assert_recorded_scope_rejection`; an unrecognised refusal is a red, so the list is closed.
  `tests/genswarm.py::REJECTION_WITNESSES` is the sibling for the generator
  (`tests/test_generator_coverage.py::test_*` parametrised over it). `ParityEngine` (`tests/parity.py`)
  degrades to 3-way (oracle + two set engines) when the graph refuses.

### 1.2 Table (all RAN 2026-12-05 against `src/` at HEAD, script `%TEMP%/tk311/probe.py`)

Columns: G = `parse_openfga_schema` (graph compile), S = standalone `SetEngine(session, id, text,
object_wildcard_shapes=...)`, St = `Store(session, id, schema=...)`.

| id | shape (tiny schema probed) | G | S | St | refusal site (READ) | pin |
|---|---|---|---|---|---|---|
| D1 | `v: a but not b`, `enable_boolean=False` | REFUSE `UnsupportedByGraphIndex` "relation doc#v uses boolean operator 'but not', which enable_boolean=False refuses" | accept (`_ruleset` set) | accept (default flag) | `compiler.py::_emit_expr` (~251) | `tests/test_boolean_compile.py` (~384); census `UNREACHABLE` ("only under compile_ruleset(enable_boolean=False); SetEngine never passes it") |
| D2 | `group.member: [user, group#member] but not banned` (positive self-recursion via a userset); also `v: (a and b) or v from parent` | REFUSE `CyclicDerivedDependency` "derived relations form a dependency cycle: [('group', 'member')]" | accept, `_ruleset None` | REFUSE same | `boolean.py::_stratify` (~738) | `tests/test_tk116_oracle_only_setengine.py` witness `cyclic-derived-dependency`; `tests/test_hypothesis.py::test_cyclic_boolean_schema_refused`; `'cycle'` in `_SCOPE_REJECTION_FAMILIES`; TK-311 positive pin for the Confluence shape. **TK-312 (`DEC-25`) lifts this.** |
| D3 | `v: a but not b`, shapes `{(doc, v)}` | REFUSE "object-wildcard shape (doc, v) targets a derived (boolean-tainted) relation" | accept, `_ruleset None` | REFUSE | `compiler.py::_reject_object_wildcard_scope` (~716) | witness `owc-on-derived` |
| D4 | same schema, shapes `{(doc, a)}` (plain relation feeding a derived arm) | REFUSE "(doc, v) expands onto the compiled leaf predicate (doc, v.0) through the rewrite rules" | accept | REFUSE | same, (~737) | witness `owc-expands-onto-leaf` |
| D5 | `viewer: viewer from parent but not blocked`, shapes `{(doc, parent)}` | REFUSE "object-wildcard shape ('doc', 'parent') is the tupleset of TTU ... in derived relation" | accept | REFUSE | same (~752) | witness `owc-on-derived-ttu-tupleset` |
| D6 | same schema, shapes `{(folder, viewer)}` | REFUSE "(folder, viewer) is the TTU target of derived relation doc#viewer" | accept | REFUSE | same (~769) | witness `owc-upstream-of-derived-ttu-target` |
| D7 | `parent: [folder:*]`, `viewer: viewer from parent`, `folder.viewer: a but not b` | REFUSE "star tupleset [folder:*] on 'parent' derives the wildcard userset shape (folder, viewer) over the derived relation" | accept | REFUSE | same (~783) | witness `star-tupleset-over-derived-target`; `'star tupleset'` family |
| D8 | `doc.viewer: [group:*#member]` with `group.member: base but not banned` | REFUSE "wildcard userset restriction [group:*#member] over the derived relation group#member needs symbolic composition" | accept | REFUSE | `boolean.py` (~537) | witness `wildcard-userset-over-derived`; `'wildcard userset restriction'` family |
| D9a | tupleset with computed / userset arm | REFUSE `SchemaError` at PARSE (identical on G, S, St) | refuse | refuse | `parser.py::_validate_tuplesets_direct` (TK106/TK108); `compiler.py` (~348, ~370) is the hand-built-AST second line | `tests/test_tk116...::UNREACHABLE`; both parsers |
| D9b | untainted TTU reaching a derived target (`compiler.py::_validate_ttu_tuplesets`, ~325) | unreachable from a checked parse (taint propagates, TK126) | | | | `tests/test_tk126_ttu_target_name_collision.py` |

Controls from the same probe (accepted by all three, for contrast, RAN): `parent: [folder:*]` with a
**plain** TTU target (F2); OWC shape on a plain schema (J); `doc.viewer: [group#member]` over a derived
`group#member` (M); `viewer: [user:*] but not banned` (N). So star tuplesets, wildcard usersets and
object wildcards ARE served by the graph index; they are refused only where they meet a **derived**
relation (D3-D8).

Both-refuse, so NOT deviations (RAN):
- Negative recursion, `viewer: [user] but not viewer from parent` -> `SchemaError` "recursion through
  negation ..." on G, S and St alike. `parser.py::_validate_stratified_negation` (~826, `REFUSED SHAPE (TK114)`)
  pinned by `tests/test_tk114_stratified_negation.py` (production parser, oracle parser independently,
  `SetEngine`, JSON front end). The block states the semantics are **undefined, not iterated**: "no fixpoint on
  some data (`doc:a parent doc:a` makes `viewer = not viewer`) and several on other data".
  Before TK114 the set engine and the oracle both answered anyway by seeding in-progress recursion with False;
  their answers "were not models of the schema".
- Doubly-bridged shape (`[group:*#member]` plus shape `(group, member)`): `DoublyBridgedShapeError` on G, S, St
  (RAN). `compiler.py::_reject_doubly_bridged_shapes` (~676); set engine re-raises it deliberately.
- Shape naming an undeclared relation or a compiled leaf: `ShapeNoLongerAccepted`, both
  (`tests/test_tk147_owc_shape_refusal.py`).

Set-engine semantics where the graph refuses (RAN, `probe3.py`): the set engine evaluates D2 as a least
fixpoint with a provisional-False answer on a cycle (`engine.py::_drive` docstring, READ; `boolean.py`
comment above the `CyclicDerivedDependency` raise says the same). Data probe with `group.member: [user,
group#member] but not banned`: `inner` has `u` (banned on `inner`) and outer has `inner#member` and `v`:
`check(u, inner)=False`, `check(u, outer)=False`, `check(v, inner)=False`, `check(v, outer)=True`. So the ban
is applied at every nesting level (the semantics TK-312 must reproduce; the "INSTEAD" rewrite in the
`CyclicDerivedDependency` comment is explicitly NOT equivalent). Equivalence of this against the oracle on
random data is pinned only by the `cyclic-derived-dependency` witness walk in
`tests/test_tk116_oracle_only_setengine.py` (READ the docstring; not re-run here, UNVERIFIED by me).
D3-D8 are well-defined on the set engine and oracle (that module differential-tests them, with removes).

D10 (RAN, `probe4.py`): schema with `member: [user, group#member]`, write `g1 -> g2` then `g2 -> g1`.
Graph-served schema: second write `AdmissionRejected ... would create a cycle in the userset membership topology`.
Same data cycle on a schema that the graph refuses (OWC on derived `doc#v`): ACCEPTED, `_ruleset None`.
Pinned and called deliberate by `tests/test_tk116_oracle_only_setengine.py::test_admission_asymmetry_is_deliberate`
(rationale in the module docstring: cycle rejection is the graph's admission constraint, not a semantic rule).
Only a standalone `SetEngine` sees it; `Store` cannot hold such a schema.

### 1.3 Data / limit refusals (graph side only by nature; all READ)

All are `IndexResourceLimit` subclasses (`src/zanzibar/schema/errors.py`, ~103-160) or the stalled-read
refusal. None changes what a SCHEMA means; they refuse a WRITE or a READ on the index.
- `PathCountExceeded`: a write would push a closure row's path count past `2**31 - 1`
  (`graphindex/core.py::MAX_PATH_COUNT`). Refused on sync writes; on async the index stalls. Pin:
  `tests/test_tk111_path_count_bound.py`, `tests/test_tk111_stall_aware_freshness.py`.
- `ClosureFanoutExceeded`: a sync write adding more than `ZANZIBAR_MAX_CLOSURE_FANOUT` (default 100,000; 0
  disables) closure rows; atomic across log, set engine and index, so the two backends still agree. Pin:
  `tests/test_reg17_closure_fanout_cap.py`, `tests/test_tk112_cap_policy.py`.
- `IndexStalled` (`store/_store.py`, `LookupNotFresh` subclass): a stalled index refuses an untokened
  lookup; untokened `check` falls back to the set engine. Pin: `tests/test_tk121_stall_recovery.py`,
  `tests/test_tk165_idle_stall_clears.py`.
- Graph-only write refusals with a set-engine mirror (parity, not deviations):
  `graphindex/wildcard.py::_reject_star_self_edge`, `_reject_latent_star_cycle`
  (the former comments "parity mirror of `SetEngine._would_cycle`").

### 1.4 Not found (READ, grep of `src/zanzibar/setengine/*` raises)

No schema shape that the set engine refuses and the graph accepts (every `SetEngine` schema refusal is
either from the shared checked parse, `DoublyBridgedShapeError`, `ShapeNoLongerAccepted`,
`SchemaMismatch` / `PersistedSchemaRefused` (persistence), or `AdmissionRejected` write validation).
REASONED from the raise list, not exhaustively probed.

## 2. Q2: was "same acceptance" ever a rule?

**Answer: no.** Nothing in `CLAUDE.md`, `docs/decisions/`, `docs/architecture/decision-log.md`,
`docs/spec-deviations.md` or `tasks/` states that the two backends must accept the same SCHEMAS. READ
(grep for "accept", "same schemas", "refuse the same", "equivalence in what", "acceptance parity",
2026-12-05). What does exist:

1. **Equivalence of answers, not of acceptance.** `CLAUDE.md` § Who decides: "The primary consideration is
   EQUIVALENCE: the graph index must give the same answers as the set engine ... If the two backends
   disagree, the default assumption is that the Python is wrong". Goal line: "both backends answer
   identically on any schema an app needs (Jira/Confluence first)".
   `docs/decisions/DEC-22-charter-goals-anti-goals-mandates-and.md`: "there should be no way to get the
   different engines into a state where they disagree with each other or fall out of spec".
   `docs/decisions/DEC-24-atlassian-on-zanzibar-library-owns-arbitrary.md`: "ensuring support for it (or for
   any arbitrary schema really) and correctness should be here". `tasks/TK-311-...md`: "DEC-24 (owner): the
   app's real schemas must answer identically on both backends. Today the graph index refuses the recursive
   shape". `tasks/TK-312-...md` "Why": "The one shape where the backends disagree on the owner's schema".
2. **A deliberate, recorded acceptance gap.** `docs/specs/graph-boolean-ivm-spec.md` line ~77:
   "`UnsupportedByGraphIndex` survives only for decision-15 rejections". `docs/spec-deviations.md` 2026-07-07
   (P2) item 8: "Derived-dependency cycles raise `ValueError` ... Cyclic boolean schemas stay
   set-engine-only permanently." (since superseded in intent by TK-312 / `DEC-25`). The tk116 module
   docstring records that the set engine "still accepts it and runs WITHOUT a graph partner", and that
   `test_admission_asymmetry_is_deliberate` keeps the cycle-admission asymmetry on purpose.
   `tasks/TK-126-...md`: "By CLAUDE.md sec 'Who decides', variants B/C are a SCOPE gap, where the graph
   refuses what the set engine serves ... Default assumption: the Python is too coarse ... Narrowing the
   refusal is NOT the fix." That is the nearest thing to a rule, and it is a per-bug default.
3. **Write-admission parity (a different thing).** `docs/specs/set-engine-spec.md` §1 item 5: "Write-validity
   parity with the graph backend ... Reject them here too, with equivalent errors, so the 4-way matrix
   compares identical stores." And `tests/parity.py` module docstring: "identical accept/reject on every
   stateful backend". Both are about WRITES on a schema both serve, not about which schemas open.
4. **The owner's own words (the only place the phrase appears):** `DEC-28` (2026-12-05, owner): "Why does
   the graph engine refuse the shape and how does 312 plan to fix it? Are there any other deviations
   between graph and set? I thought we said we were going for equivalence in what they accept for now?"
   This is a question, not a decision; it is not recorded earlier. UNVERIFIED whether it was said in an
   unrecorded chat; I found no record.

`tests/test_p23_parser_refusal_parity.py` covers the two PARSERS (production `zanzibar.schema.parse_schema_ast`
vs the independent `tests/oracle.py::parse_schema_ast`): both accept or both refuse any schema text, and when
both accept they declare the same `(type, relation)` keys; plus a differential fuzz and the declared-name
contract. It says nothing about the graph index vs set engine. The backend side is covered by
`tests/test_tk116_oracle_only_setengine.py` (the census of graph-only refusals) and
`tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES`.

## 3. Q3: does the HEAD toy `tests/fga_schemas/confluence.fga` sample an unsampled shape?

READ `git show HEAD:tests/fga_schemas/confluence.fga` (types `user`, `organization`, `group`, `space`, `page`,
`project`, `ticket`; no boolean operators, no wildcards, 2026-12-05; last touched by commit `1552ab6`).
Method: RAN `%TEMP%/tk311/feat.py` over `tests/fga_schemas/*.fga` via `_parse_schema_ast_unchecked`
(feature detectors written for this census; REASONED that they match the intended shapes), and RAN
`feat2.py` / `feat3.py` over `tests/test_hypothesis.py::_sweep_schema_asts` (5 seeds x 200) and
`tests/genswarm.py::swarm_schema_asts` (150 `.example()` draws).

| shape in confluence.fga | sampled elsewhere? | other fixture(s) / generator |
|---|---|---|
| direct with userset restriction `member: [user, group#member]` (userset on another type) | yes | `gdrive.fga`, `github.fga`, `custom_roles.fga`, `master_store.fga`, `wildcards.fga`; generator `body_userset` (89/300 sweep draws, but on `doc` itself) |
| plain direct `[user]`, `[organization]` as tupleset | yes | everywhere |
| pure computed relation `can_create_page: member` | yes | `gdrive.fga`; generator (61/300) |
| computed ref to a relation that has a userset restriction | yes | `gdrive.fga`, `github.fga`, `custom_roles.fga` |
| pure TTU relation `can_view_pages: member from organization` | yes | `boolean_wildcards.fga`, `demorgans_law_2.fga`, `userset_over_derived.fga`, others; generator (120/300) |
| union of computed + TTU `owner or X from Y` | yes | `gdrive.fga`, `github.fga`, `custom_roles.fga` (generator rare: 3/300) |
| same tupleset name on two types (`organization` on `space` and `project`) | yes | `gdrive.fga`, `owc_star_ttu.fga`, `wildcards.fga`; NOT the generators (single object type `doc`; swarm `multi_type` adds `folder`) |
| same relation name on two types (`can_view` on `page`, `ticket`) | yes | `gdrive.fga`, `github.fga`, `custom_roles.fga` and others; swarm 96/150 |
| TTU target carries a userset restriction (`member from organization`) | yes | `gdrive.fga`, `github.fga`, `custom_roles.fga` |
| TTU hop across types, multi-hop TTU target (`TTU` whose target relation is TTU-bearing) | yes | `gdrive.fga`, `custom_roles.fga`, `master_store.fga`; generator 142/300 |
| **TTU whose target is itself a pure-TTU relation** (`can_view` -> `can_view_pages from space` -> `member from organization`), positive-only | **partly** | other fixture: `demorgans_reverse.fga` only (boolean). Generators: `_sweep_schema_asts` 33/1000, of which only 2 have no boolean operator; swarm 9/150, 3 non-boolean |
| no booleans, no wildcards anywhere (pure-union, 3-type chain) | yes in kind | `gdrive.fga`, `github.fga`, `custom_roles.fga` |

**Verdict: no single relation form is unique to the toy fixture.** The only residue is the combination in
the bold row: a positive-only chain `ticket/page -> project/space -> organization` where each hop's TTU
target is the previous hop's pure-TTU relation. It is sampled by `demorgans_reverse.fga` (with booleans) and
by the generators almost only alongside booleans. Under `DEC-28`'s rule ("keep it only if it samples an
otherwise-unsampled shape") that is a judgment call; REASONED, it is a marginal case for keeping, and any
replacement real-Confluence fixture that has `view from parent` chains will sample it anyway.

Caveat (REASONED): my detectors flag a `userset on a different type` and `multi-type` by AST key only, and
the generator sweep was a sample, not an exhaustive enumeration. The census does not show what happens if
the toy file is deleted and the tests that name it by file name (`grep confluence tests/`) are not touched;
that was not part of this task. UNVERIFIED.

## Next action (for the coordinator)

Decide `DEC-28` on §3 (no unique single shape; one marginal combination). Then, for the owner's "other
deviations" question, hand them §1.2 (D1-D10) and §2. TK-312 removes D2 only; D3-D8 stay by design (decision
15; `docs/spec-deviations.md`), and nothing here says whether the owner wants them lifted for "equivalence in
what they accept".
