# TK-311 survey: the OpenFGA sample stores against our schema shapes

FROZEN 2026-12-06 (session 2026-12-05c): TK-311 closed; below, the plan as it stood

**ACTIVE-PLAN 2026-12-05** (row `TK-311`; scouting for `DEC-28` / `DEC-29`). Body is provenance;
corrections are appended dated at the top, FROZEN when `TK-311` closes (`docs/README.md` §3).

Provenance labels: **READ** (first-hand, this agent, 2026-12-05), **RAN** (a probe executed this
session, output quoted; scripts in `%TEMP%/tk311s/`, not in the repo), **REASONED**, **UNVERIFIED**.
Repo HEAD at read time `145d90e` (tree has uncommitted engine/docs edits from other work; `src/` and
`tests/` untouched). Surveyed `https://github.com/openfga/sample-stores` at commit
**`6802b4d859d2773eea72c2315b3a9f027a2893a0`** (shallow clone to `%TEMP%/openfga-samples/repo`, contents
treated as data, read only; every Python run was `-I` with `PYTHONPATH=<repo>;<repo>/src`).
No subagent-written claim here: I did the reading and running myself (this is a subagent report to the
coordinator, to be verified first-hand before anything goes into a history file or a pin).

## Verdict (short)

1. **Acceptance.** 54 store yaml files; 4 of them are the one `modular/` store (schema 1.2, modules), so
   **50 single models**. **36 of 50 are accepted by all four paths** (product parser, oracle parser, graph
   compile, standalone `SetEngine`); **14 of 50 are refused by all four, every one for the same reason: an
   OpenFGA condition (`with <cond>`)**. Nothing else was refused. The four paths never disagreed on any model
   (RAN, `probe.py`); no accepted model made `SetEngine` fall back to oracle-only (`_ruleset is None` was False for all 36).
2. **Unsupported features.** Conditions: 14 models, 22 `condition` blocks, 27 `with` restrictions (§2).
   Modules / `schema 1.2` / `extend type`: the one `modular/` store (§2). Nothing else.
   No store uses an intersection/union/computed arm or a userset inside a tupleset, so neither TK106 nor TK108
   refusals are hit (READ from `shapes.json`: the cross-features `tupleset body not a bare Direct` and
   `tupleset has userset restriction` occur in 0 stores).
3. **New shapes.** Essentially none. After stripping conditions (REASONED, shapes only), the stores add **one
   relation-form signature that no fixture and no generator draws**: `[user] or <computed> or <ttu> from <t>`
   (direct + computed + TTU in one union, plain-type direct). It is a one-arm variant of `U(C,D{s,u},T)`, which
   `gdrive.fga` / `github.fga` already carry. Seven further signatures are in a fixture but are never drawn by
   the generators (§3.2). No new cross-relation shape. **The sample stores are NOT a source of new schema shapes;
   their value is the assertions** (next point).
4. **The yaml assertions work as an external expected-value oracle, and nothing disagrees.** On the 36 accepted
   models: **1417 `check` + 220 `list_objects` + 108 `list_users` assertions** (OpenFGA's own expected answers)
   run against the oracle, a standalone `SetEngine` and (check + list_objects only) the graph-served `Store`:
   **0 mismatches on check and list_objects on all three; 1 `list_users` mismatch on gdrive, a representation
   difference, not a semantics difference** (§4). The harness was seen to fail: with every expected `check`
   boolean flipped it reports 1418 mismatches (1417 + the same representation one). Write it up as a
   test-suite candidate (§5).

## 1. Method (RAN)

- `extract.py`: PyYAML (`yaml.safe_load`) over each `stores/*/*.yaml`; the model is the `model:` block or the
  `model_file:` file; tuples and tests are carried through. 54 yaml files -> 50 models + 4 modular.
- `probe.py`: each model through (a) `zanzibar.schema.parser.parse_schema_ast` (product parser), (b)
  `tests/oracle.py::parse_schema_ast` (oracle parser, independent), (c) `zanzibar.schema.parse_openfga_schema`
  (graph compile), (d) `SetEngine(session, id, text)` on in-memory SQLite. Literal first 300 characters of any
  exception kept. This extends `%TEMP%/tk311/probe.py` of the census (`docs/tk311-acceptance-census-2026-12-05.md` §1.2).
- `shapes.py`: relation-form **signatures** over `_parse_schema_ast_unchecked`: the expression tree with
  duplicates collapsed and children sorted, `Direct` reduced to the kinds of restriction it carries
  (`u` plain type, `u+` two or more plain types, `s` userset `T#p`, `w` `T:*`, `W` `T:*#p`); `C` computed,
  `T` TTU, `U(..)` / `I(..)` / `X(base;sub)`. Plus ~35 cross-relation features (TTU target body kind, tupleset
  shape, self-recursive userset, nesting depth, intersection arm kinds, ...). Corpus compared against: the
  15 `tests/fga_schemas/*.fga` fixtures (READ `glob`; the two `.json` files are not schemas), `tests/test_hypothesis.py::_sweep_schema_asts`
  (5 seeds x 200 = 1000 draws, and a deeper 20 seeds x 1000 = 20000 draws for the shapes in question), and
  `tests/genswarm.py::swarm_schema_asts` (150 `.example()` draws; 1500 for the shapes in question).
  REASONED: the signature taxonomy is mine, and is coarser than "a shape" in some places and finer in
  others; treat "new" as "no draw/fixture with this signature", not "no one ever thought of it".
- Not covered (UNVERIFIED): schemas written inline in other test files (`grep` of `tests/` for inline DSL was
  not done), and the JSON front-end fixtures (`tests/fga_schemas/*.json`).

## 2. Acceptance table and unsupported features

### 2.1 Table (RAN 2026-12-05, `probe.json`)

Columns: product = `parse_schema_ast`; oracle = `tests/oracle.py::parse_schema_ast`; graph =
`parse_openfga_schema` (parse + graph compile); SetEngine = standalone `SetEngine`. "cond." = the model uses
conditions (sets of rows with `yes` are exactly the 14 refused). Last column: yaml assertions executed, as
check / list_objects / list_users (§4).

| store (yaml) | cond. | product parse | oracle parse | graph compile | SetEngine | yaml asserts ran (check/LO/LU) |
|---|---|---|---|---|---|---|
| abac-with-rebac |  | accept | accept | accept | accept | 12/0/0 |
| accounting |  | accept | accept | accept | accept | 51/12/4 |
| ads |  | accept | accept | accept | accept | 84/10/6 |
| advanced-entitlements | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| applicant-tracking-system |  | accept | accept | accept | accept | 43/13/6 |
| banking | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| calendar |  | accept | accept | accept | accept | 71/9/4 |
| call-center |  | accept | accept | accept | accept | 46/6/2 |
| chat |  | accept | accept | accept | accept | 42/5/3 |
| condition-data-types | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| crm |  | accept | accept | accept | accept | 42/8/4 |
| custom-roles |  | accept | accept | accept | accept | 9/1/1 |
| developer-portal |  | accept | accept | accept | accept | 10/1/1 |
| ecommerce |  | accept | accept | accept | accept | 83/7/4 |
| entitlements |  | accept | accept | accept | accept | 9/1/1 |
| expenses |  | accept | accept | accept | accept | 3/1/1 |
| file-storage |  | accept | accept | accept | accept | 20/5/5 |
| gdrive |  | accept | accept | accept | accept | 3/1/5 |
| github |  | accept | accept | accept | accept | 6/1/3 |
| groups-resource-attributes | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| healthcare |  | accept | accept | accept | accept | 101/6/6 |
| hospitality |  | accept | accept | accept | accept | 109/5/3 |
| human-resources |  | accept | accept | accept | accept | 54/7/3 |
| iot |  | accept | accept | accept | accept | 4/1/1 |
| ip-based-access | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| issue-tracking |  | accept | accept | accept | accept | 34/9/3 |
| kms |  | accept | accept | accept | accept | 48/14/3 |
| knowledge-base |  | accept | accept | accept | accept | 33/12/4 |
| lms |  | accept | accept | accept | accept | 84/30/12 |
| manufacturing |  | accept | accept | accept | accept | 136/40/15 |
| mcp-gateway/mcp-gateway | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| mcp-gateway/multi-tenant-mcp-gateway-intent | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| mcp-gateway/multi-tenant-mcp-gateway | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| modeling-guide/step-1-basic |  | accept | accept | accept | accept | 4/0/0 |
| modeling-guide/step-10-fine-grained-api-access | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| modeling-guide/step-2-multi-tenancy |  | accept | accept | accept | accept | 8/0/0 |
| modeling-guide/step-3-groups |  | accept | accept | accept | accept | 12/0/0 |
| modeling-guide/step-4-public-access |  | accept | accept | accept | accept | 14/0/0 |
| modeling-guide/step-5-relation-based-abac |  | accept | accept | accept | accept | 18/0/0 |
| modeling-guide/step-6-super-admin |  | accept | accept | accept | accept | 18/0/0 |
| modeling-guide/step-7-conditional-relationships-abac | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| modeling-guide/step-8-custom-roles | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| modeling-guide/step-9-application-access | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| multitenant-rbac |  | accept | accept | accept | accept | 12/0/1 |
| payment |  | accept | accept | accept | accept | 68/7/3 |
| real-estate |  | accept | accept | accept | accept | 112/7/3 |
| role-assignments |  | accept | accept | accept | accept | 8/0/0 |
| slack |  | accept | accept | accept | accept | 6/1/1 |
| superadmin | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |
| temporal-access | yes | REFUSE | REFUSE | REFUSE | REFUSE | not run (model refused) |

`modular` (4 yaml files, `model_file: ./fga.mod`, `schema: '1.2'`, 4 module files): raw `core.fga` and `wiki.fga`
REFUSED on all three of product / oracle / graph (RAN `modular.py`):
`SchemaError: OpenFGA modular models ('module', schema 1.2) are not supported: 'module core'` (oracle:
`ValueError: OpenFGA modular models (schema 1.2) are not supported: 'module core'`). Not run through
SetEngine separately (it shares the checked parse; REASONED). A manual merge (drop `module` lines, fold the two
`extend type organization` blocks into `organization`, add `schema 1.1`; REASONED conversion, file
`%TEMP%/openfga-samples/modular_merged.fga`) is ACCEPTED by product, oracle and graph. Its shapes are all
plain (`admin`, `member from organization`), nothing new. The `.fga.yaml` tests of modular were not run.

### 2.2 Unsupported features, with counts (READ + RAN, `cnt.py`)

| feature | where | count | our refusal message (literal, RAN) | explains WHY / INSTEAD in the message? |
|---|---|---|---|---|
| conditions: `with <cond>` on a restriction | 14 of 50 models | **27 restrictions** (18 on a plain type, 8 on a userset `T#p`, 1 on a wildcard `user:* with ...`) | `SchemaError: relation 'transfer_limit_policy': conditional type restriction 'bank#customer with transfer_limit_policy': OpenFGA conditions ('with') are not supported` | No. It names the feature and the offending text. WHY and INSTEAD are in the `REFUSED SHAPE (TK137 S9)` comment above the raise, `src/zanzibar/schema/parser.py` (~line 212, 2026-12-05; READ): "neither backend evaluates a condition, and dropping one would make the restriction unconditional"; INSTEAD "none -- conditions are unsupported. Where the condition is a stored fact, model it as a relation". That is the repo convention (comment at the raise, enforced by `tests/test_refused_shape_comments.py`), not message text. |
| `condition` blocks | same 14 models | **22 blocks** (condition-data-types 9, advanced-entitlements 3, the rest 1 each) | none reached: the `with` refusal fires first for all 14. The head-word table `parser.py::_UNSUPPORTED_OPENFGA_HEADS` names `'condition'` -> "OpenFGA conditions ('condition' blocks)" (READ). | as above |
| modules: `module X` header | `modular/` (4 module files) | 4 | `OpenFGA modular models ('module', schema 1.2) are not supported: 'module core'` | names the feature; INSTEAD in the comment at `parser.py` ~280: merge into one `schema 1.1` model (READ comment head only; UNVERIFIED that the INSTEAD text says "merge") |
| `extend type` | `modular/` | 2 (`wiki.fga`, `issue-tracker/projects.fga`) | same message class via `_UNSUPPORTED_OPENFGA_HEADS['extend']` (READ; not separately RAN, the `module` line is hit first) | as above |
| `schema 1.2` / `fga.mod` | `modular/fga.mod` | 1 | `parser.py` H1 refuses any `schema` line other than 1.1 (READ comment ~234); `fga.mod` itself is YAML, not DSL: not parsed by us at all (no loader) | n/a |
| template placeholder `agent with $expression` | `mcp-gateway/multi-tenant-mcp-gateway*.fga.yaml` | 2 files | refused as a condition (`'agent with $expression'`) | not valid OpenFGA either (REASONED: a `$` placeholder for an intent engine) |
| typed wildcard `[user:*]` | 12 models | n/a | **supported** (not a gap) | |
| tupleset with computed / intersection / userset arm | 0 models | 0 | would be refused at parse (TK106 / TK108) | n/a |
| `list_users` / contextual tuples / `context` in tests | yaml test side | contextual tuples: see §4 | n/a (test runner features, not schema) | |

Also in the refused 14: **`condition-data-types`, `advanced-entitlements`, `banking`, `groups-resource-attributes`,
`ip-based-access`, `mcp-gateway` (3 yaml), `modeling-guide` steps 7-10 (4), `superadmin`, `temporal-access`.**
The condition semantics those models need are: a time window (`temporal-access`, `superadmin`, steps 7-10), an IP
range (`ip-based-access`), numeric/limit comparisons (`advanced-entitlements`, `banking`), typed parameters
(`condition-data-types`), and a group-membership attribute (`groups-resource-attributes`). They are
ABAC-on-the-request, i.e. a function of query-time context, which neither backend has an input for
(REASONED; `DEC-` for conditions is not recorded; none searched).

Shapes of those 14 are still measured, with conditions stripped (REASONED: `with <c>` and `condition` blocks
deleted by regex; this WIDENS access, so use for shape counting only, never for answers). All 14 parse after the
strip (RAN: no `PARSE-ERR` in `shapes.py`).

## 3. Relation-form shapes against what we already sample

### 3.1 Signature coverage (RAN `shapes.py` + `rep.py`)

Column `cov` = F fixture, W sweep (1000 draws), M swarm (150 draws); `-` means absent. `n` = number of
the 50 models with that signature. A fixture-only shape (`F--`) is drawn by neither generator.

| signature (what it is) | n | cov | example store/relation |
|---|---|---|---|
| `D{u}` `[user]` | 50 | FWM | everywhere |
| `U(C,T)` `a or b from p` | 33 | FWM | accounting, ads |
| `U(C)` `a or b` | 32 | -W- | accounting, ads (no fixture has a pure computed union) |
| `C` computed | 28 | FWM | |
| `T` pure TTU | 26 | FWM | |
| `U(C,D{u})` `[user] or a` | 22 | FWM | |
| `D{s,u}` `[user, group#member]` | 14 | F-M | custom-roles, github, iot |
| `U(D{u},T)` `[user] or x from p` | 11 | FWM | developer-portal, file-storage |
| `U(D{u,w},T)` direct with `user:*` plus TTU | 7 | -WM | modeling-guide steps |
| `U(T)` | 6 | -WM | |
| `U(C,I(C,T))` `a or (b and c from p)` | 6 | -W- | modeling-guide |
| `U(C,D{s,u})` | 5 | F-- | chat, file-storage, github |
| `D{s}` only usersets | 4 | FWM | banking, groups-resource-attributes (cond) |
| `U(C,D{s})` | 4 | FWM | custom-roles |
| **`U(C,D{u},T)`** `[user] or a or x from p` | 4 | **---** | ecommerce `store#manager`, issue-tracking `ticket#editor`, superadmin `project#editor`/`project#viewer`/`task#viewer`, modeling-guide `organization#admin` |
| `U(C,D{s,u},T)` | 4 | F-- | file-storage, github, issue-tracking, knowledge-base |
| `I(C,T)` `a and x from p` | 4 | -W- | ip-based-access (cond), mcp-gateway |
| `D{u+}` two plain subject types | 2 | FWM | file-storage, superadmin |
| `U(C,D{s,u,w},T)` | 2 | F-- | gdrive `folder#viewer`, knowledge-base |
| `D{w}` `[user:*]` only | 2 | FWM | |
| `I(T,U(C))` `x from p and (a or b)` | 1 | -W- | banking (cond) |
| `U(C,D{s},T)` | 1 | F-- | custom-roles |
| `U(D{s,u},T)` | 1 | F-- | github `repo#admin` |
| `I(D{u},T)` | 1 | -W- | developer-portal |
| `D{s,u,w}` | 1 | F-- | gdrive `doc#viewer` |
| `U(I(C,T),T)` | 1 | -WM | mcp-gateway |
| `I(C,U(C))` / `I(C)` / `D{u,w}` | 1 each | -W- / FWM / FWM | mcp-gateway |

Every store signature except `U(C,D{u},T)` is in a fixture, the sweep, or the swarm (RAN: `new_sigs` empty for
all stores but the 4 above).

### 3.2 NEW and under-sampled shapes

**Genuinely new (in no fixture, not in 20000 sweep draws, not in 1500 swarm draws; RAN `deep.py`, `deep2.py`):**
1. `U(C,D{u},T)`: `define editor: [user] or owner or editor from parent` (direct, computed and TTU arms in one
   union). Stores: ecommerce, issue-tracking, superadmin (cond), modeling-guide steps (cond), 6 relations.
   REASONED: a one-arm variant of `U(C,D{s,u},T)` (gdrive, github, file-storage, issue-tracking); the
   generators never draw ANY `Direct + Computed + TTU` union (see next), so what the stores really expose is that
   the **generators cannot draw a three-kind union at all**.

**In a fixture, never drawn by either generator (so a generator-only run, e.g. the fuzz sweep, has no
sample of them):** `U(C,D{s,u},T)`, `U(C,D{s,u,w},T)`, `U(C,D{s,u})`, `U(C,D{s},T)`, `U(D{s,u},T)`, `D{s,u,w}`,
plus `U(C,D{u},T)` above (RAN `deep.py`: 20000 sweep draws, `deep2.py`: 1500 swarm draws, all zero). Common
factor (REASONED): a union that mixes a **Direct arm** with a computed arm, or a userset-bearing Direct with a TTU
arm. Stores with them: file-storage, github, issue-tracking, knowledge-base, gdrive, custom-roles, chat, slack,
modeling-guide (all 3-or-more-arm unions of a `[user, group#member]` direct, the Drive/GitHub idiom).

**In a generator but not in any fixture (`-W-` / `-WM`):** `U(C)`, `I(C,T)`, `I(D{u},T)`, `U(C,I(C,T))`,
`I(T,U(C))`, `U(I(C,T),T)`: the boolean-and-union combinations of real stores (ip-based-access, mcp-gateway,
banking, developer-portal, modeling-guide). The generators draw them, a hand fixture does not.

**Cross-relation features (RAN, 35 features): none new.** Every store cross-feature is in a fixture or a
generator. The ones that are fixture-only (`F--`, not drawn): `object types>=4` (32 models; the generators draw
`doc` and at most one other type), `direct userset self-recursive (T#r in T.r)` (10 models; `group.member:
[user, group#member]`), `object types==3`. `tupleset cross-type only` is not drawn by the swarm (45 models).
Where the census (`docs/tk311-acceptance-census-2026-12-05.md` §3) said the toy `confluence.fga` samples no unique
shape, this survey says the same of the 50 stores, with the generator-reach gap above as the one residue.

**Shapes that real stores have and that stay unsampled for a structural reason (REASONED, not a gap):** deep
hierarchies and large type counts; none changes the relation form.

## 4. The yaml assertions as an external oracle (RAN)

Converter: `assertrun2.py`. `tuples:` (global) plus a test's own `tuples:` (2 tests in `abac-with-rebac`, whose
first run without per-test tuples gave 2 false mismatches, a conversion error of mine, not a backend one) become
`OracleTuple`s and `SetEngine.add_tuple` calls (fresh engine and oracle per test); `check` -> `Oracle.check` /
`SetEngine.check`; `list_objects` -> for every object of the asked type named in a tuple or the expected list,
`check` (a brute-force lookup, because the oracle has no lookup); `list_users` -> `check` for every concrete
subject of the filter type plus the `type:*` star check. `assertstore.py`: the same for `Store(session, id,
schema=...)` (graph-served, sync, `add_tuple('user:anne', 'viewer', 'doc:x')` string form), check +
list_objects only.

| leg | 36 accepted models | result |
|---|---|---|
| tuples written (global + per-test) | 5595 `Store` writes; 0 `write_refused` on the `SetEngine` leg | every OpenFGA sample tuple is admitted by our write validation |
| `check` assertions | 1417 (1005 expected true / 598 expected false over all 50 yaml incl. refused) | **0 mismatch** on oracle, SetEngine, Store |
| `list_objects` assertions | 220 | **0 mismatch** on oracle, SetEngine, Store |
| `list_users` assertions | 108 (oracle + SetEngine only) | **1 mismatch**, gdrive `doc:public-roadmap#viewer`, expected `[user:*]`; ours `[user:*, user:anne, user:beth, user:charles]` on BOTH oracle and SetEngine. Classification: **conversion / representation**: OpenFGA's list_users reports a wildcard grant as the wildcard and does not enumerate covered concretes; my converter enumerates every concrete subject it knows. Not a semantics divergence (`check` for each of anne, beth, charles is true, as `user:*` is a viewer). |
| oracle vs SetEngine disagreement | 0 | |
| sabotage control | with every expected `check` boolean inverted: **1418** mismatches (1417 + the 1 above) | the harness reds when it should (not "passes by passing") |

The 186 assertions of the 14 condition models (1603 check assertions in all 50 yaml minus 1417) and the `modular`
tests were not run. `list_users` filters with a relation (`type: group, relation: member`) were not seen
in any run model (UNVERIFIED: 2 lines near a `user_filter` mention `relation:`, which model they belong to was not checked; my runner would have used it as a userset subject). READ (grep of the clone): `contextual_tuples:` appears in no yaml; `context:` (request context for conditions) appears in exactly the 14 condition-model yaml files, so the unrun assertions are the ones that need conditions anyway.

Caveats (REASONED): (1) the samples are small models with 3-25 tuples, so they pin the semantics of each model's
idioms, not the scale; (2) the tuple sets are happy-path; (3) none uses `user:*` combined with `but not`
or a derived relation under a wildcard userset, the cases where the two backends diverged before (census D3-D8),
so a green here does not speak to those. `abac-with-rebac` is notable: it uses the "status as a self-referencing
relation tuple" idiom (`document:readme draft document:readme`), a **userset-free object-as-subject** tuple
that our fixtures may not sample (UNVERIFIED; not grepped).

## 5. Next actions (for the coordinator, none taken)

1. **Check in the assertions as a test** (not done; I wrote no file but this one). A test module reading a
   vendored copy of the yaml (license: UNVERIFIED, the sample-stores repo's LICENSE was not read) or a pinned
   subset (e.g. 10 models, ~600 assertions) and asserting `check` / `list_objects` against oracle, SetEngine
   and Store with a permanent sabotage case. This is the cheapest strong correctness source found: OpenFGA's
   own expected answers on 36 models, with no new generator code. Wire it behind the gate floor
   `MIN_TESTS_ALL` (adding tests is free).
2. Add a hand fixture for `U(C,D{u},T)` and make the generators draw a **three-kind union** (Direct +
   Computed + TTU), since 7 real signatures are unreachable from them (§3.2). This is a generator-coverage
   change (`tests/test_generator_coverage.py` is the pin), and under the `DEC-28`/`DEC-29` question the right
   test is "does a new draw find a divergence", not "is the shape new".
3. Conditions are the only OpenFGA feature that blocks a sample store (14 of 50, 28 percent). Whether to
   support a restricted form (a fixed set of condition kinds as relations, per the refusal's INSTEAD) is a
   goals call, not something this survey can settle; ABAC examples are exactly the stores most cited in
   OpenFGA's docs.
