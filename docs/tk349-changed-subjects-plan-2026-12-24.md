# Pass the changed people, not "everyone", across every boolean joint (TK-349 design, 2026-12-24)

> **ACTIVE-PLAN.** Row: `TK-349`. Related: `docs/graph-columnar-2026-12-24.md` (the counts to beat), `TK-26` (lead A10, same-object
> part only). Design only: no source changed. Labels: **RUN** (executed, literal output), **READ** (in the code, 2026-12-24),
> **REASONED** (argued, not executed). The prototype was private monkeypatching of the shipped processor on branch `wt/glue` at `6594593`,
> SQLite only; nothing here was run on PostgreSQL, and no time is quoted as evidence.

## 1. Problem and answer

When one person joins a team, `src/zanzibar/graphindex/processor.py::DeltaProcessor._map_deltas_to_keys` keeps the person's name only for
the derived rule that owns the changed leaf. Every further joint (`::DeltaProcessor._fan_out`, `tupleset_feeders`, `target_feeders`, and
the residue bumps in `::DeltaProcessor._run_cascade`) says "whole object", which re-evaluates every person who can see it (READ).

The unit of work becomes `(object relation, SCOPE)`, where a scope is a set of subject names or EVERYONE.

- **Step 1** computes the scope at each joint and calls today's `reconcile_subject` per name.
- **Step 2** answers a whole scope for one object with a few set-reads (leaf sets, then union / intersection / difference), and uses the same
  evaluator for EVERYONE.
- **Step 3** (was not in the brief; the counts demand it) writes the resulting edges of one object as one batch.
- **Step 4** (was not in the brief; Confluence demands it) solves a recursive component for the named people only.

RUN, world `open-200i` (1,000 people, 200 issues), cells are statements / reconcile calls. The final table and index rows were
identical (sha256 of all edge, residue and node rows, by name) in every cell of a row:

| write | shipped | step 1 | steps 1+2 | steps 1+2+3 |
|---|---|---|---|---|
| widest team add (`add_team_member` 2) | 616,081 / 185,117 | **6,004 / 302** | 8,827 / 0 | 8,827 / 0 |
| middling team add (1) | 239 / 23 | 239 / 23 | 474 / 0 | 474 / 0 |
| new issue 0 | 53,855 / 6,040 | 53,970 / 4,081 | 35,599 / 0 | **6,671 / 0** |
| new issue 1 | 85,014 / 6,358 | 90,009 / 5,367 | 64,941 / 0 | **8,965 / 0** |
| new issue 2 | 54,135 / 5,103 | 56,422 / 4,202 | 37,391 / 0 | **6,811 / 0** |
| change an issue's security level 0 | 24,098 / 2,286 | 25,506 / 2,644 | 14,608 / 0 | 10,440 / 0 |
| change an issue's security level 1 | 17,894 / 1,109 | 21,659 / 2,056 | 13,417 / 0 | 13,071 / 0 |

A 0 means the per-person path was not called: set evaluations took its place, so compare statements there. What follows, all RUN:

1. Step 1 alone meets the goal of the row: about 103 times fewer statements, 613 times fewer reconcile calls, on the widest team add.
2. Step 1 alone makes the "many people really change" writes 0.2% to 21% WORSE. It needs a size limit (section 6).
3. Step 2 alone saves only a quarter to a third of a new issue. The rest is about 14 statements per person inside
   `src/zanzibar/graphindex/core.py::ReachabilityIndex._add_direct_edge_unsafe_impl`; step 3 removes them. For one or two names the set
   evaluator costs MORE than today's per-subject path (474 against 239), so small scopes keep that path.
4. The other world, `scoped-200i`: team adds 0 and 2 take 1,460 and 1,558 statements at step 1 (RUN; the shipped figures, 117,636 and 104,586, are quoted
   from `docs/graph-columnar-2026-12-24.md` and were not re-run). New issues take 6,305 to 6,545 at steps 1+2+3 against 43,490 to 47,530 at step 1.
5. **A person who leaves everything** (all tuples of the widest joiner removed at once) still costs 609,365 / 198,667 at step 1 if a deleted person means
   EVERYONE, and 13,153 / 1,063 if the dead person is named; identical rows (RUN; shipped not run). Section 4 has the rule.

**With the limits of section 6** (steps 1+2+3, at most 3 names per subject, RUN): widest team add 6,004, middling 239, new issues 6,662 / 8,959 / 6,806. No
measured write is then worse than shipped by more than one statement.

## 2. Why it is sound: the lemma

Notation. `K = (type, relation, object)` is a derived key. `F(K, s)` is `plan.check_fn` for subject `s`. `rec(K, s)` is what the index
records (edge, `neg`, `upos`, stars). An **operand** of `K` is anything its plan reads: own closure leaves, other derived keys, TTU parents'
targets, userset grants. The **structure** of `K` is what fixes WHICH operands it reads: stored tupleset parents, stored userset grants, the
entities known to a star parent.

**Lemma 1 (pointwise).** If the structure of `K` and the stars of all its operands are the same before and after, then for every named `s`,
`F(K, s)` depends only on the operands' answers for the same `s`. So
`{s : F(K, s) changed} ⊆ ∪ over operands J of {s : answer(J, s) changed}`, and `stars(K)` did not change.
Proof: induction on the plan tree. Every leaf function takes `s` unchanged (READ: the plan nodes of `src/zanzibar/schema/boolean.py`,
`src/zanzibar/graphindex/processor.py::_EvalContext`); `or`, `and`, `but not` are pointwise. The one place where `s` is compared with structure instead of being passed on is the
self-identity of a from-chain userset (`parent#target`) and of a stored grant (`x#P`); both are structure.

**Lemma 2 (scoped pass).** Let `S` be a scope. If `rec(K, s) = F(K, s)` for every `s ∉ S` and `stars(K)` is current, then re-evaluating exactly `S` and
patching edges, `neg` and `upos` for `S` gives `rec(K, ·) = F(K, ·)`. Proof: each representation entry belongs to one subject.

**Invariant.** At every point of a cascade, for every derived `K` and `s`: `rec(K, s) = F(K, s)` on the current inputs, or `(K, s)` is in a
scope still to be processed, or some derived operand `J` of `K` has `s` in its own pending scope (it will name `s` for `K` if it changes).
At quiescence nothing is pending, so every answer is the oracle's. Enlarging a scope never breaks the invariant, so EVERYONE is always a
correct answer. That is the rule for every doubtful case below.

**What is given up.** A whole-object pass also repaired damage an EARLIER bug left on people the write does not touch. A scoped pass
does not. So the prior state must be right, and repair is `::DeltaProcessor.backfill`, on purpose. It also means a missing name is a permanent
stale answer, not one that heals at the next write: hence section 7.

## 3. Names, not node ids; two passes, not one

- A scope holds `(predicate, type, name)`. SQLite recycles node ids, and a node can die in the middle of a round (READ).
- `processed_objects` in `_map_deltas_to_keys` runs the fan-out ONCE per changed object, at its first row. With names that would drop every
  later person. So: pass 1 walks ALL rows and unions the names per `(type, name, predicate)` of the object; pass 2 fans each object
  out once with its union. RUN: keeping only the first row's name gives stale ALLOWs (section 8, `first row only`).
- Merging: `dirty(keys, K, scope)` is `EVERYONE` if either side is, else the union. An empty scope schedules nothing.
- One query per fan-out instead of one `session.get` per dependent object: join `Node` to `Edge` on `object_id`, filtered by type and predicate.

## 4. Each joint: when naming is complete, and when it is not

"Row" is a `DeltaOutbox` row. The closure writes one row per `(subject, object)` pair whose reachability flipped, so the rows on an object name
every named subject whose reach of it changed (READ: `core.py::ReachabilityIndex._emit`).

| Joint | Scope passed on | EVERYONE when |
|---|---|---|
| **Own closure leaf** of `K` | subjects of its rows | a star subject's row (`*`, on either bridge node); a dead USERSET subject |
| **Own userset-grant leaf** (`userset-storage`) | nothing nameable | a row whose subject is a userset: the grant itself came or went, which is structure. Bare subjects stay named |
| **Same object, computed** (`viewer` read by `editor`) | the changed scope of the operand | the operand's scope is EVERYONE, or its stars changed |
| **Through a `from`** (`ttu`) | the SAME names, to every object with a stored parent tuple from the changed entity | as above. A star parent over a derived target is refused at compile (RUN: `UnsupportedByGraphIndex`), so there is no unlisted dependent |
| **Through a userset grant** (`[x#P]`) | the changed members of `P(x)`, as they are | as above. **Never** replace the member by the recorded subject `x#P`, nor expand `x#P` into members: the grant is only the ADDRESS of the dependent, and the evaluator asks `P(x)` about the member |
| **Tupleset feeders** (a parent tuple changed) | none | ALWAYS. Changing the parent changes the answer for everyone the old or new parent admits |
| **Target feeders** (plain relation read through `from`) | subjects of the rows on the target | a star row; and dependents found through a STAR parent (`parent: [org:*]`), whose set of entities no row reports |
| **Residue bump** (`_store_residue`) | names of `(neg xor old neg) ∪ (upos xor old upos)` | the stars changed; or an id in the difference has no node left, so it has no name |

Details that decide correctness:

- **Residue bump.** Take the difference against the STORED row, inside `_store_residue`, before the write. The callers change the sets in
  place, so comparing the arguments sees nothing. Resolve ids to names at once: a later key may collect the node. Union the bumps of one key.
- **Stars.** A star is never a name. If `stars(J)` changed, every named or unknown person of that shape may change, including ones without a node.
  RUN: treating a star row as a person called `*` leaves 24 stale ALLOWs in one witness.
- **Wildcard entities and bridges.** `*` rows come from both bridge nodes (`w_any`, `w_all`); test the NAME, not the node kind. Object
  wildcards on a relation a boolean reads through `from` are refused at compile (READ: `src/zanzibar/schema/compiler.py::_reject_object_wildcard_scope`).
- **Userset subjects** (`team#member`) are ordinary names here. They live in `upos` / `neg`, not in edges, so their changes travel through
  the residue bump. A dead one goes to EVERYONE (today's rule in `::DeltaProcessor._reconcile_subject`).
- **Garbage-collected subjects.** Two different facts, today both "whole object":
  (a) residues that still record the dead id (`::DeltaProcessor._keys_referencing`) stay EVERYONE;
  (b) other dependents of the changed object may be given the dead BARE subject's name: evaluation is by name, and a person with no node has
  exactly the star's answer. RUN: 960 + 920 + 400 fuzz batches with (b) on, no difference; 46 times fewer statements when a person leaves everything. (b) needs the barrier of section 5.
- **Recursive components** (`can_view from parent` and `and` together, so every Confluence page tree). Steps 1 to 3 discard scopes inside one: any
  scheduled member makes `::DeltaProcessor._solve_scc` clear and re-derive the region for all people, as today. The rows and bumps this writes give the
  scopes for dependents outside: complete but large. Step 4 replaces it when every scheduled scope of the component is a set of LIVE BARE names (merged when
  parked, EVERYONE wins): the region is the same, but over-delete makes only the named people false at every region key (edge out, `upos` out,
  into `neg` if a star covers them), and the worklist re-evaluates only them. Sound because a positive component's least fixpoint is taken per person: with
  structure and outside stars fixed, no rule of one person reads another. The over-delete is as necessary as today, or a parent cycle keeps a person alive. After the solve,
  run `::DeltaProcessor._gc_public_node` on every region key: without it the prototype left rows the shipped processor removes (RUN, 3 of 15 schemas; fixed).
- **Several writes in one cascade** (async `Store.catch_up`, a batch). Every flip of every write is a row, also one undone later, so
  the union over the batch is a superset of the net change. Structure rows in the batch force EVERYONE for their keys. The evaluation reads the
  final state only. REASONED for `catch_up`; RUN for batches of 1 to 5 mixed adds and removes in one cascade (section 7).
- **The settle pass stays a judge, not a repairer.** The rounds are bounded by the strata; after them, what is still scheduled is reconciled
  WHOLE and any change raises (`InvariantViolation: ... the settle pass CHANGED derived state`). Do not add a round, do not run it scoped, do
  not turn the raise into a repair. It only sees keys that ARE scheduled; a key nobody scheduled is seen by `::DeltaProcessor.audit_fixpoint`.

### Confluence: a page that does not inherit its parent's permissions

Two ways to say it in the schema, and they take different paths:

1. **A restriction** (`tests/fga_schemas/confluence.fga`: the page loses its `view_open` star and names its viewers). The star row makes the page
   EVERYONE, and its `can_view` stars change, so child pages are EVERYONE too, down to the first page that does not read them.
2. **The parent tuple is removed** (the page stands alone). A tupleset change: EVERYONE for that page, always. Pages below it hear only of
   the people whose answer on it changed. A later change above the cut no longer finds it: dependents are looked up from the stored
   parent tuples of NOW, and the removal itself was handled whole in its own cascade.

What must never happen is naming the person on case 2: RUN, `tupleset named` leaves 2 stale ALLOWs. A person joining or leaving a
group is named through all levels in both cases. RUN on `tests/fga_schemas/confluence.fga`, five pages (a chain of four and a sibling), answers checked
against the oracle after each write with 12 people in the group, 0 differences in all runs. Statements with 36 people:

| write | shipped | steps 1+2+3 | + step 4 |
|---|---|---|---|
| restrict a page to a team | 4,045 | 2,994 | 2,994 |
| one person joins that team | 1,497 | 611 | 231 |
| one person leaves that team | 1,448 | 634 | 208 |
| lift the restriction | 5,403 | 993 | 993 |
| page stops inheriting (parent tuple out, space tuple in) | 2,838 | 1,217 | 1,217 |
| restrict the old parent again; the cut page and its child keep their readers | 1,591 | 1,156 | 1,156 |
| one person joins the site | 7,796 | 2,681 | 426 |
| one person leaves the site | 7,692 | 2,700 | 370 |

With 12 people the site join costs 3,404 / 1,479 / 431: only with step 4 does it stop growing with the number of people.

## 5. An existing defect this work must fix

RUN on shipped code, `6594593`. Schema: `aa: [user] but not b1`, `zz: [user, user:*] but not b2`. Stored: `x aa doc:e`, `* zz doc:d`, `x b2 doc:d`. One cascade over
`remove x aa doc:e` and `remove x b2 doc:d` raises

    InvariantViolation: cascade failed to quiesce after 1 strata rounds; the settle pass CHANGED derived state at [('doc', 'zz', 'd')]

Cause: `(aa, e)` is reconciled first and deletes the last edge of `x`, whose node is collected; `(zz, d)` then runs the per-subject path, finds no
node, skips the `neg` upkeep and leaves the dead id. With the two relation names swapped it passes, so it depends on sort order. It fails closed: a sync write is
refused, an async index stalls; no wrong answer. Scopes make the per-subject path far more common, so the build must add the
**dead-node barrier** first: in `_reconcile_subject`, a bare subject without a node, on a key whose residue holds an id without a node, goes to
`_reconcile` (EVERYONE). RUN: with the barrier the case passes; without it, it raises again. This deserves its own commit and test.

## 6. Step 2 and step 3, and the size limits

**Set evaluator.** `eval_set(K, U)` returns `{s in U : F(K, s)}` for a set `U` of live nodes:

| plan node | set |
|---|---|
| `or` / `and` / `but not` | union / intersection / difference of the children |
| closure leaf | `U ∩ incoming(leaf node, w_all node)` ∪ people of `U` whose shape the leaf's stars cover |
| derived operand | (`U ∩` its incoming edges, bare only) ∪ (`U ∩ upos`) ∪ (covered people of `U` minus `neg`) |
| userset grant | the derived row above for all stored `x` at once ∪ the grants `x#P` that are in `U` |
| `from` | the derived or the closure row for ALL parents in one read ∪ the self-identities `parent#target` in `U` |

`U` is the scope, or for EVERYONE exactly today's universe (leaf candidates, operands' `neg`, from-chain keys, current edge holders, `upos`). The result is
compared with the recorded edges, read in one statement, and only differences are written. For a stars value the plan's `stars_fn` stays. One
evaluator for both cases, so a scoped and a whole pass cannot disagree about a rule.

**Batched edge write.** For one object and `n` bare people: a bare person has no incoming edges, so the new closure rows are `people × ({object} ∪ its
descendants)`, with the descendants read once. It must keep, per batch, everything `_add_direct_edge_unsafe_impl` keeps per edge: the store lock, the cycle check, the
fan-out limit on the batch's total, `MAX_PATH_COUNT`, reference counts, `derived`, implicit-node promotion, bridges, one outbox row per flip, and the
`note_write` mark. Userset subjects never hold edges, so they never enter it. The prototype left the fan-out limit and the path limit out; the
build may not. Removal needs the same treatment (a security-level change is now mostly removals).

**What is left** of a new issue's 6,671 statements (RUN): 4,128 single-row edge inserts and 2,127 single node reads. Both are per person and both batch
(multi-row insert; one `IN` read), so a few hundred is within reach (REASONED).

**Limits.**

- Step 1 only: a scope over `CAP = 64` names becomes EVERYONE. RUN with 64: new issues 48,993 / 83,019 / 54,150 and level changes 24,100 / 17,860, back at the shipped cost; team adds unchanged.
- With step 2: no cap for correctness or cost; a set read either lists the ids (up to 500) or reads the object's incoming edges whole and intersects.
- With step 2: at most 3 names use the per-subject path. RUN: this restores 239 and 6,004 on the team adds.
- Fan-out width is untouched: the number of dependent objects is what it is.

## 7. What the prototype was tested with (RUN)

Per batch: every query of the generated grid against the oracle; `audit_fixpoint` with the SHIPPED whole-object reconcile; all edge, residue and
node rows equal, by name, to a twin store run by the shipped processor. Batches of 1 to 5 adds and removes in ONE cascade.

Schemas from the generators of `tests/test_hypothesis.py` (`gen`: general boolean; `rec`: recursive with cycles). **0 differences** in every run:

| prototype | gen batches | rec batches |
|---|---|---|
| step 1 | 330 + 1,210 | 600 |
| step 1, dead bare people named | 960 | |
| steps 1+2+3 | 330 + 1,600 | 600 |
| steps 1+2+3, `CAP` 1 / `CAP` 8 with small scopes per subject and dead people named | 780 / 830 | |
| steps 1+2+3, dead bare people named | 920 | 400 |
| step 1 + step 4 | | 2,050 |
| steps 1+2+3 + step 4 | 820 | 1,400 |

⚠ These worlds have two or three people and objects. Batched adds were at most a handful of edges here; the large ones are only covered by the row digests of section 1.

Also RUN, prototype at step 1 and at steps 1+2+3: `tests/test_matrix.py`, `tests/test_processor.py`, `tests/test_blind_audit_regressions.py`: 49 passed each.
Not run: PostgreSQL, `Store` sync/async, the hypothesis campaign, bulk build, the bigger scale worlds.

## 8. Tests and sabotages the build owes

**Tests.** (1) The 14 witnesses below, permanent, each asserting the oracle AND the scope the mapper returned (a test that only checks answers
stays green when everything silently goes EVERYONE). (2) A seeded twin fuzz as in section 7, shipped-style whole reconcile as the reference, kept behind a
private switch. (3) A count pin on a small world: one person joins, `n` objects, reconcile calls `≤ c·n` and independent of the number of people. (4) The section 5 case.
(5) `Store.catch_up` over several log rows, and the postgres leg. (6) In `fixpoint` paranoia the whole-object reconcile of every scheduled key must RAISE on a
change, so it judges the scopes. ⚠ A later whole-object round can hide a missed name; audit after every operation, not at the end.

**Sabotages**, each RUN on the prototype at step 1 (state built clean, only the last batch sabotaged; none red without a sabotage):

| sabotage | red | worst witness (literal) |
|---|---|---|
| drop one dependent | 11 of 14 | everyone withdrawn: `12 stale ALLOW` |
| drop the `from` dependents | 7 of 14 | everyone withdrawn: `12 stale ALLOW` |
| first row only (the `processed_objects` trap) | 4 of 14 | two people leave in one batch: `2 stale ALLOW` |
| drop one name of a residue difference | 2 of 14 | block two of everyone: `6 stale ALLOW` |
| treat a star row as a named subject | 3 of 14 | everyone withdrawn: `24 stale ALLOW` |
| treat a stars change as its `neg` / `upos` difference | 2 of 14 | everyone withdrawn: `18 stale ALLOW` |
| ignore residue bumps | 4 of 14 | everyone withdrawn: `18 stale ALLOW` |
| name the subject of a changed parent tuple | 1 of 14 | parent tuple removed: `2 stale ALLOW` |
| no dead-node barrier | 1 of 14 | node dies mid-round: raises, section 5 |
| step 4 without the over-delete | separate witness, two pages that are each other's parent | `d1: (True, False), d2: (True, False)` (index, oracle): stale ALLOW |

⚠ That last sabotage stayed GREEN through 2,000 random `rec` batches. The cycle needs its own permanent witness; the fuzz does not stand in for it.

Two instruments were vacuous at first and are worth repeating: the star sabotage was green because a star has no plain node and fell into the "dead subject" rule, and
the parent-tuple witness was green because the parent's node was collected and went EVERYONE by that rule. Keep a second tuple on the parent.

The witnesses: one / two people leave a folder; two leave an org read through `from`; a group member leaves; one / two people blocked under a star; the star withdrawn; the star
blocked; an org's star withdrawn; a parent tuple removed; a parent removed together with a person's change; a stored grant removed; a group's grant removed; a node that dies mid-round.
Sabotages still to add in the build: `scoped settle pass` and `extra round` (must be caught by (6)), `member replaced by x#P`, `diff against the argument`, and for step 3 `skip the cycle check`,
`skip the fan-out limit`, `one outbox row missing`.

## 9. The Lean change

Today the model only has whole-object jobs, and `formal/CORRESPONDENCE.md` §7.1 already lists as unmodelled: the per-subject path, the GC rescan, the residue bump, the tupleset and
target feeders, the userset arm, recursive components (READ). So the change can be proved for: own leaf, same-object computed, residue rows. The other joints stay §7.1 gaps, each named there.

**Redefined** (`formal/lean/ZanzibarProofs/GraphIndex/`):

1. `State.lean::Delta` gets `scope : Option (List SubjectRef)`. For a user write it is the edge's subject; for a job it is the job's scope. A job may
   announce its whole scope where Python announces the difference: larger, so sound, and the recorded state is the same. `none` is EVERYONE.
2. `affectedSubjects σ d`: the scope and everything that reaches it, the model's stand-in for one row per flipped pair; `none` if any is a star.
3. `scopeOf S σ n k : Option (List SubjectRef)`: the join over the frontier rows that affect `k`. **`affectedKeys` and `cascadeKeysAbove` keep their definitions**: the KEY set does not
   change, only the work per key. So the cover, scope, drain and no-abort theorems stand.
4. `W3cJob` gets `scope`. For `some S`, `reconcileResidueKeyR` becomes a patch: keep stars and the entries outside `S`, recompute inside; the edge fold runs over `S`. For `none`, both are what they are now.
5. `CascadeStrataEnum.lean::enumJob2D` filters its candidate lists by the scope and adds the scope's names.

**The new spine, pointwise.** Split settledness by subject: `StarsAt`, and `SettledAt S T σ dt on R s` (its edge, `neg`, `upos` entries say `sem`).

- `settledComplete_iff`: `SettledKey ∧ CompleteKey ↔ StarsAt ∧ ∀ s, SettledAt s`.
- `checkFnR_congr_at` (Lemma 1): operands `StarsAt` and `SettledAt s` give `checkFnR s = sem s`. The proof of `checkFnR_eq_sem_settled_d` with `s` fixed from the start.
- `writeLeg_checkFnR_stable_at`, and the remove twin: `s ∉ scopeOf` replaces `key ∉ cascadeKeys`. This is the only new mathematics: a pair `(s, leaf)` flips only if `s` reaches the written subject.
- `scopedJob_settles` (Lemma 2): outside `S` untouched, inside `S` as `settledComplete_jobsLR_targeted_d` does it now.
- the chain invariant `reachedByW3d2C_settled_d`, restated per `s`: in a pending scope, or a derived operand has `s` pending, or `SettledAt s`.

**What breaks** (READ, by counting statements that name the definition; proofs that only unfold it are extra):

| definition | statements | fate |
|---|---|---|
| `W3dJobCoverage` | 21 | restated relative to the scope; the `none` case is the old text |
| `applyDR` / `reconcileKeyDR` / `reconcileResidueKeyR` / `applyLoggedR` | 54 | the edge-fold ones hold for any candidate list and should stand; the residue and hygiene ones need a patch case, about 15 |
| `SettledKey` | 39 | stand as corollaries through `settledComplete_iff`; about 12 on the schedule-to-settled path are restated |
| `writeLeg_…_stable*`, `removeLeg_…_stable*` | 6 | gain a per-subject twin |

Estimate (REASONED): 7 definitions, **30 to 40 new lemmas, 35 to 45 restated**, in `CascadeStrata`, `CascadeStrataSettle`, `CascadeStrataResettle`, `CascadeStrataEnum`, `CascadeStrataAssemble` (12620 lines, 295 theorems today).
Estimates in this repo come in low; take the top. The headline statements (`graph_correct_w3d2E_d`, `backend_equivalence`) do not change.

Order: land `settledComplete_iff` and `checkFnR_congr_at` first; they are useful alone and show early whether the pointwise split holds. Step 2 needs no Lean change (same `F`, evaluated as sets);
step 3 is the fold of `writeDirect` over a list, which the model already is; step 4 has no model to change (recursive components are unmodelled). If the Python lands first, §7.1 gets one row: "the model reconciles whole objects; Python reconciles scopes; Lemmas 1 and 2 are argued and fuzzed, not proved".

**Rejected:** a theorem "scoped run = whole run" beside the present chain. It looks shorter, but the two runs write different outboxes and different edge multiplicities, so it needs a bisimulation over
every later round, and it would still need the per-subject invariant.

## 10. Build order

1. The dead-node barrier and its test (section 5). Alone, first.
2. Step 1: two-pass mapper, scopes at all joints, residue difference, `CAP`. Witnesses, sabotages, twin fuzz, count pin.
3. Step 2: the evaluator, for scopes and for EVERYONE. Same nets; drop `CAP`.
4. Step 4: the named recursive component, with the cycle witness. Independent of steps 2 and 3, so it may go before them.
5. Step 3: the batched add, then the batched remove, then multi-row inserts. It touches `core.py`, so it owes the closure nets and the postgres leg too.
6. Lean, in the order of section 9, or the §7.1 row the same day as step 2.

Stop rule: if step 2's build shows any answer that differs from the oracle and the cause is a joint missing from section 4, that joint goes EVERYONE at once, and only then is it studied.
