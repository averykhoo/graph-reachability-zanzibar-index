# The sabotage procedure — how to earn the right to believe a check

**This is a standard procedure, not advice.** It applies to every assurance step added
to this repo: a test, a floor, an assertion, an invariant clause, a gate phase, a pin, a
lint, a coverage histogram, a conformance corpus — **and to every measurement instrument
whose number you intend to act on**: a benchmark, a profile, a probe, a differential
sweep. A number that decides whether to write code is a claim about the code exactly as
much as a green test is, and it fails the same way. See "A measurement is an assurance
step too" below.

> **When you add a check, break the thing it guards and watch it go red before you
> believe it.**

## Why this is a procedure and not a suggestion

**An assurance step that fails by PASSING is this project's house failure mode.** It has
recurred often enough, across enough independent subsystems, that it is treated as the
default hypothesis about any new check rather than as an unlucky accident. The catalogue
below is drawn entirely from checks that were *already in this repo, green, and trusted*:

| the check | what it looked like | what it actually did |
|---|---|---|
| `HYPOTHESIS_SEED` fuzz sweep | six seeds | ran the **same** seed six times |
| the axiom audit | "457/457 reports" | counted reports without checking **which** theorems |
| the validation matrix | "both `SetOps`" | **silently halved** when `pyroaring` was missing |
| a property test | twelve steps | could `continue` past **all twelve** |
| the whole `tests/` suite | "the gate" | was **outside** `verify.sh` entirely |
| isolation-level guard | `SERIALIZABLE` accepted | justified by a comment about a database **this project does not support** — and it was a live authorization fail-open |
| the headline STATEMENT pin | pins 26 theorem statements | **blind** to a definition change that silently converts a scope-carry into a false guarantee (2026-07-27) |
| a plan-leaf coverage floor | "the kind is compiled" | a corpus can compile a leaf and drive it **constantly empty** (2026-07-28) |
| a wildcard-coverage floor | "a wildcard exists" | bare `[user:*]` satisfies it while `[T:*#p]` stays at **zero** (2026-07-28) |
| `_REQUIRED_LEAF_KINDS` | a hand-maintained list | correct the day it was written; **green forever** once the compiler grows a branch |
| state-gate projection P3 | "state-level equality" | compares edges as a **set**, so edge **multiplicity** divergence is structurally invisible — and the multiplicity died *twice*, first inside the Lean binary (`Cli.lean::canonJsonArr`) and again in the extractor's `set`, so "make the Python side a multiset" would have compared all-ones and reported green (closed 2026-07-29, `CORRESPONDENCE.md` §7.2) |
| invariant **I9** (cascade audit) | re-runs `reconcile` and compares | reads the **same** compile-time `parent_types` its subject reads, so it **agrees with itself**; paranoia was ON through two live authorization fail-opens (2026-08-10) — see "the mirror instrument" below |
| `BoolStarBridgeParityMachine` | the "headline blind spot" closer, booleans × star-bridge, 4-way | ran the graph index on 13% of draws — and on **ZERO boolean draws, ever** (all 768 `and`/`but not` configs of 1536 were rejected for every OWC subset, so its 4-way draws were exactly the `or` ones): it fuzzed **3-way and reported green** for its whole life. **FIXED 2026-08-10** → 76–82% 4-way, 49–55% boolean-4-way, rate now floored with provenance (2026-08-10) |

Note the pattern: **none of these were wrong when written.** They decayed, or they were
subtly narrower than their name. That is why the procedure is mandatory rather than
reserved for checks you feel unsure about — the feeling of sureness is not correlated
with the outcome.

## The procedure

1. **Write the check.** Watch it go green.
2. **Name the property it guards**, in one sentence, out loud. If you cannot, the check
   has no content yet — stop here.
3. **Break exactly that property** in the code or data under test. Not a typo, not a
   syntax error: a *plausible* degradation — the one a future contributor would
   introduce by accident or by a well-meaning refactor.
4. **Observe the failure**, and read the message. Record the **literal output**.
5. **Restore**, confirm green again.
6. **Write down what you sabotaged and what you saw** — see "Evidence" below.

**When the check is a new corpus or fixture that exposes a divergence, land it RED first,
in its own commit.** The `rewriteClosure` dedup leg (2026-08-08) added `reconvergent_diamond`
and `reconvergent_derived` in a deliberately-red commit *before* the fix, so the divergence
was attributable to the corpus rather than arriving mixed into the change that hides it. A
corpus that arrives green in the same commit as its fix has never been observed to fail, and
you cannot afterwards tell whether it would have.

If step 3 does not produce red, you have not added a check. You have added a comment
that costs CI time.

### A hypothesis test under a mutant: use `HYPOTHESIS_PROFILE=sabotage` (2026-12-06, `TK-146`)

The example database under `.hypothesis/` stores failing examples, and the default `ci`
profile's `Phase.reuse` replays them first, so a property test run against a mutant can go
red on a stored example from an earlier run and fake a catch. When the sabotaged check is a
hypothesis test, run it as `HYPOTHESIS_PROFILE=sabotage pytest <file>`: that profile
(`tests/hypothesis_profiles.py::register_profiles`, loaded by `tests/test_hypothesis.py` and
`tests/test_lookup_hypothesis.py`) has `database=None` and no `Phase.reuse`, otherwise the
`ci` settings. `tests/test_tk146_sabotage_profile.py` pins both and demonstrates the replay.
`HYPOTHESIS_SEED` does nothing (`tests/conftest.py` refuses it); this profile is not a seed.

### Choosing the sabotage (the step people get wrong)

The sabotage must be the **narrowest plausible weakening**, not an obvious catastrophe.
Deleting the whole feature almost always goes red and proves nothing. The 2026-07-28
pair is the model:

* ✅ `[group:*#member]` → bare `[user:*]` — still "a wildcard", still compiles, still
  exercises wildcard code. A naive floor stays **green**; the real floor fires.
* ✅ make the derived tupleset storage-leaf-free — the leaf is **still compiled**, so a
  histogram floor stays **green**; the non-vacuity pin fires.
* ❌ delete the corpus — everything goes red, tells you nothing about *which* property
  is guarded.

Ask: **"what is the most innocent-looking edit that would make this feature stop being
tested?"** Sabotage *that*.

### Probe BOTH signs — a one-directional probe mis-classifies severity

From the RC1/RC2 arc (2026-08-10/11), the single most transferable output of it.

The same defect can be a false negative or a false positive depending on the *polarity of
the consumer*. A dropped TTU parent is a false **NEGATIVE** under a positive TTU
(`define access: viewer from parent`) and a false **POSITIVE** — a live authorization
**fail-open** — under a negated one (`define access: [user] but not viewer from parent`).

**Probing only the positive direction mis-classifies severity by one sign**, which is
exactly what the original divergence filing did: it reported an under-grant, and the real
bug was an over-grant. A reader who acted on that filing would have rewritten correct
leaf-routing code.

**The rule: any new TTU corpus, probe or sabotage must carry both directions.** More
generally, before you believe a severity, ask which consumer polarities exist for the
defect and make sure your probe drives the one that inverts it. The permanent compile-time
pin is `test_compile_refuses_parent_types_narrower_than_admission`; its error text names
the sign (`docs/spec-deviations.md`, 2026-08-11).

### The INERT change — when the sabotage reddens nothing, and that is the finding

Added 2026-08-14, from `ttuStarFree` part (i).

Sometimes you land a correct change that **nothing consumes yet**. Part (i) widened
`Schema.isSubjectWildcardUserset` to cover star-tupleset through-shapes — genuinely
closing a modelling hole — but the only function that reads it, `ensureInBridges`, is
not called by any live chain (`writeRules`/`writeLoggedRules` are bridge-free folds).
So the sabotage produced this:

> **Short-circuit `isStarTuplesetThrough` to `false` — the entire tree still builds.**

That result is easy to misread two ways, and both are wrong:

* ❌ *"the sabotage didn't fire, so my change must be inert/pointless"* — no, the change
  is correct and necessary; it is a **prerequisite** whose consumer lands later.
* ❌ *"nothing went red, so the tree already covered this"* — no, the tree covered
  **nothing** here. A green build under the sabotage is the *proof* that no existing
  check guards the new behaviour.

**The rule: when a change is inert, the sabotage's job flips.** It is no longer asking
*"does the existing gate catch this?"* — you already know it doesn't. It is telling you
**exactly how much new pinning you owe**, which is *all of it*. Part (i) therefore ships
with six `decide` witnesses that exist for no other reason, and the commit says so.

Two corollaries worth carrying:

1. **Make the red attributable.** Under the sabotage, exactly two of the six pins went
   red and the other four — the literal-disjunct attribution, the one-character control,
   the BARE-guard, and the control node — stayed **green**. A sabotage that reddens
   *everything* cannot distinguish "the new property is load-bearing" from "the file is
   broken". Build the controls so the red points at one thing.
2. **Say it in the commit and the docstring, not just in your head.** The dangerous
   future reader is the one who sees a definition with a disjunct nothing calls and
   "simplifies" it away. The pins are the only thing standing between them and silently
   reopening the hole — so the docstring must state that the pins are the *sole*
   evidence, and why.
3. **Use the sabotage to reject a NARROWER pin you were about to write.** In leg 7 4c-pre
   the `".0"`-stripper run left the index-0 pin **green** — which proved that an
   index-0-only pin would have been vacuous, and that the pin had to name the whole
   fan-out. A green pin under a sabotage that should break it is not reassurance about the
   code; it is a verdict on the pin.

### A guard can be REAL and its stated reason FALSE — sabotage the sentence, not just the code (2026-08-29d)

From `handoff_lint.py::check_ledger_row_ids`'s new non-vacuity floor on the task-tree id
harvest. The floor is a copy of a shape this repo trusts (`MIN_DOC_LINKS`, `< 5` board
ids, `min_tasks_parsed`), and it shipped carrying that shape's standard justification:
*"the harvester is broken, so this check would pass by comparing against nothing."*

Deleting the floor and probing **three** corpora rather than one showed the sentence was
false in the state the repo is actually in:

| corpus | floor deleted → |
|---|---|
| board with rows + blinded harvester | **loud** — the parity comparison reports all 8 board rows as having no task file |
| stub board, 0 tree ids, a ledger citation | **loud** |
| stub board, 2 tree ids that happen to satisfy the citation | **SILENT, 0 failures** |

So while both trees exist the floor buys a *precise diagnosis* and an early return, not
detection — something else was already going to fire. The failure it is named for is real
only in the third row, the post-cutover state the work is trying to reach. The floor
stayed (that state is coming, and a guard installed then is a guard nobody installs), but
the comment and the failure message were rewritten to say which half is which.

Two transferable rules:

* **A justification is an assurance claim and gets sabotaged like one.** "This check
  catches X" is testable: delete the check and see whether X actually escapes. Copying a
  known-good guard's *shape* does not copy its *argument* — the argument depended on that
  guard being the only thing looking.
* **Probe more than one corpus, chosen to differ in what ELSE is watching.** A single
  corpus conflates "my guard fired" with "something fired". The three above differ only in
  whether the neighbouring comparison had anything to compare, which is exactly the
  variable the claim turned on.

Related: *"Sabotage your instrument too"* below is about the check being blind; this is
about the check being sighted while its **stated reason for existing** is wrong — which
is worse, because the sentence is what the next person edits against.

### A TEARDOWN test is not a DELETE test — when the natural ordering hides the branch

A close cousin of the inert change: the sabotage fires on nothing because **no test ever
reaches the branch you broke**, and the reason is an ordering nobody chose deliberately.

**Worked example — the `ResidueRef` reverse index (2026-08-14).** The fix replaced a full
`Residue` scan with an indexed seek, maintained beside the residue row. Skipping index
maintenance on the residue-**DELETE** branch alone left the whole new test file **green**
(`11 passed`); only the paranoia-driven matrix caught it. The reason is structural: an orphan
is observable only when the indexed row goes from ref-bearing straight to deleted in ONE
step, and **every natural teardown ordering empties `neg`/`upos` while `stars` is still
present** — so the index is cleared through the *update* branch and there is nothing left to
orphan.

**The rule:** if a row can be updated or deleted, a test that tears the state down
gradually exercises only the update path. Write the one-step case explicitly. Generalises to
any index maintained beside a deletable row; the permanent pin is
`tests/test_residue_ref_index.py::test_residue_emptied_in_one_step_takes_its_index_rows_with_it`.

### A REBASE needs a different control than a CLONE — and a GENERATED golden regenerates

From E-chain leg 5 (2026-08-05). Legs 3/4 *packaged* existing content (a clone): the
plausible sabotage is "drop a field", and it reddens `FullScope`. Leg 5 **rebased** a proof
bundle — `GraphAdmission.storeValid` → `StoreValidRulesD`, `W4Fragment`'s single
`computedOnly` field → five derived-def clauses — and the plausible failure there is not a
dropped field, it is the **half-done leg**: widen `W4Fragment`, leave `GraphAdmission`
narrow, and bridge them with a conversion lemma
(`storeValidRulesD_of_storeValidRules_directArmsBare`) — **which typechecks**.

Measured: with the four witness declarations present, ONE error in the whole tree; delete
them and it is **"Build completed successfully (1084 jobs)"**.

Two things this teaches:

1. **Match the sabotage to the CHANGE SHAPE, not to the file.** For a rebase the narrowest
   plausible weakening is a *type-correct half-migration*, not a deletion. Ask: "what is the
   half of this leg someone could stop after, that still compiles?"
2. **A GENERATED golden cannot witness a change to the tree that generates it.** Every
   gate signal reads as success under the half-done leg: statements stay byte-identical, the
   definition pin MOVES so the gate even reports "meaning changed", audits are clean — and
   because both goldens are generated FROM the tree, the leg regenerates them into a
   self-consistent pair and passes the entire gate. That is the mirror instrument (below) in
   golden form. The only control that reaches it is a **witness theorem** that instantiates
   the widened bundle at a concrete store (`W4WitnessDirect.final_applies`), because a
   witness fails to elaborate when the bundle is not really wider. Legs 3/4's sabotages at
   least reddened `FullScope`; this one **reddens nothing**.

### A pin you REGENERATE to accept a change cannot be the alarm for that change (2026-08-31b)

The section above says a generated golden cannot witness a change to the tree that generates
it. `P20` is the sharper form of that, and the difference matters because the first sounds
like an accident and this one is a *workflow*:

`formal/headline_definitions.txt` pins `W4Fragment`'s field list explicitly — the row reads
`fields=(computedOrDirect … term)`. Adding a field really does turn it red. It is a real pin
that really fires. **And it is still not an alarm**, because the documented way to accept the
change is `statement_pin.py --generate`, so the red appears and is cleared *inside the same
act as the change*. The signal and its dismissal are the same keystroke. Meanwhile
`headline_statements.txt` records the hypothesis BY NAME (`(hF : W4Fragment S T)`, deliberate)
and stays byte-identical, so the theorem `Zanzibar.graph_correct` gets **strictly weaker**
with no durable trace anywhere.

**The test for this shape:** *is the check's red cleared by re-running a generator, or by a
human writing something down?* If a generator clears it, it measures **drift** — valuable,
but blind to any change made on purpose. That is precisely the class "we are narrowing the
theorem" belongs to.

**The remedy is not a bigger generated pin.** It is a small HAND-MAINTAINED companion that
nothing regenerates, positioned so the only way past it is to state what was given up.
`formal/conformance/test_w4fragment_scope_pin.py` parses `W4Fragment`'s live field names out
of the Lean source and matches them against a hand-written table carrying, per field, what it
demands and whether Python enforces it. Adding a field cannot be absorbed by a regeneration;
it forces a new row and a new classification.

⚠ **And the companion immediately earned its place by refuting the argument it was built to
support.** The narrowing was accepted on the ground "Python already refuses what this
excludes". Filling the table out measured the ten EXISTING fields at **LOUD 0 · MIXED 3 ·
SILENT 7** — the justification holds for *none* of them. A generated pin would never have
asked the question, because a generated pin records what the tree says, and this is a question
about what the tree does **not** say. Full record: `formal/history/PROOF_STATUS.md`
`## Session 2026-08-31b` §2–§3.

⚠ **The same shape bit again, in the same session, in a different file — so treat it as the
general rule and not a `statement_pin` quirk.** `verify.sh` step 4e checks
`formal/FINAL_REVIEW.md`'s generated counts block by running
`doc_counts.py --check`, which **regenerates the block and compares by string equality**.
That catches drift perfectly and is blind to a wrong *classification*: the same session filed
two new conformance modules without adding them to `doc_counts.py::TOOLING_FILES`, so both
were counted as Lean-vs-Python differentials when neither is one, and the repo's only measure
of differential coverage was overstated by 20 — **self-consistently**, because the check
compares the number against a re-derivation using the same wrong input. It was found by a
read-only audit, not by the gate.

**The generalisation:** a check of the form *"recompute X and compare to the recorded X"*
tests transcription, never classification. Whenever such a check has a hand-maintained input
(a tooling-file set, an exclusion list, a category map), **that input is unguarded by
construction** — the check will happily agree with itself about a mis-filed entry. Guard the
input separately: assert a property of the classification that a mis-filing would violate
(e.g. "every file in `TOOLING_FILES` exists", "no module whose docstring says
*re-implementation* is counted as a differential"), or make it derivable instead of declared.

### Sabotage your instrument too, not just your subject

A measuring instrument can be as broken as the thing it measures — and it fails
silently in the same way. During the 2026-07-28 E-chain attack sweep, the first
coverage instrument reported **73 failures out of 132** because it omitted a star
exemption; the probe would have "found" a catastrophic bug that did not exist. It was
caught only because the run included a **control** — a deliberately-degraded input that
*must* be detected, plus a known-good input that *must not* be.

So for any probe, sweep, or differential:
* **Positive control** — feed it a defect it must catch. Confirm it does.
* **Negative control / non-vacuity** — confirm the comparison actually ran on something
  (count the comparisons; assert the count is nonzero). **A sweep that compared nothing
  reports success.**
* **Assert the SCOPE it claims, not just that it ran.** A differential that quietly drops a
  backend keeps comparing — just not at the arity in its name.
  `BoolStarBridgeParityMachine` — the machine whose own header calls it *"the audit's headline
  blind spot"* closer for **booleans × star-bridge** — ran the graph index on 13% of its draws
  (the rest raise `UnsupportedByGraphIndex`, `ParityEngine` sets `graph=None`, it fuzzes
  3-way) and reported green for its entire life. ★ **The sharp version, found by exhaustively
  enumerating its config space (1536 configs): all 768 `and`/`but not` configs were rejected,
  for every OWC subset including the empty one, so the 13% that DID run 4-way were exactly the
  `or` draws. It had tested booleans against the graph index ZERO times, ever** — the one
  cross it was built for was the one cross it never ran. Its sibling
  `StarBridgeParityMachine` asserts `graph is not None` and never had the problem.
  **FIXED 2026-08-10** (the boolean arm's placement is now drawn: `downstream` is in-fragment
  for every op, `target` only in an explicit scope-boundary stratum where the rejection is the
  asserted contract) — 13% → 76–82% 4-way, 0% → 49–55% boolean-and-4-way, with an exhaustive
  in-fragment completeness test and a floored rate test carrying provenance.
  This is **silent scope degradation** — distinct from the mirror below: sabotage *can* find
  it, but only if the scope is asserted rather than assumed. Note what made it invisible:
  every individual draw behaved correctly and the suite was green; only the *rate* was wrong,
  and nothing measured the rate.

### A LEFT-ARMED instrument does not merely hide the detector — it edits the subject (2026-09-19)

`TK82`'s tier re-runs the very operation its fault injection suppresses. The first probe
armed the suppression for the whole cascade, so the **tier's own** re-reconcile of the
skipped key was suppressed too, and **all four detection arms reported `NO RAISE`** — a
working detector, reported as a dead one, with no error and nothing to notice. The rule that
falls out is narrow and worth carrying: **when the check under test performs the same call
the injection intercepts, the injection must be DISARMED at the check's entry point.** The
shipped harness does exactly that, and says so in a comment, because the failure is silent.

The second half is worse and is specific to a *repairing* detector. In the whole-suite sweep
one test kept its suppression armed and therefore appears in **no** raise line — while the
tier's re-reconciles of the OTHER keys silently REPAIRED downstream state and moved that
test's measured divergence count. So a left-armed instrument at a repairing tier does not
just fail to observe: **it changes the thing being measured, and the number you write down
is of a state your code created.** Before trusting any arm of a probe that wraps a repairing
mutator, ask which calls the wrapper is still intercepting *after* the subject has finished.

Third form, cheap to miss: the injection wrapped `reconcile` but not `reconcile_subject`,
which **silently halves** it — the cascade dispatches through whichever of the two the round
scheduled. **Wrap every entry point the subject can take, and assert the injection fired the
number of times you expect** (`assert state['skipped'] == 1`), never merely that it fired.

### Sweep the TEST MODULE with mutations — one sabotage certifies one test (2026-09-08)

A sabotage certifies the *case you sabotaged*. When you then write a suite of tests around
the new check, each of those tests is an unverified claim about what it guards, and the
suite's green tells you nothing about which of them is load-bearing.

The cheap fix is a **mutation sweep**: apply one plausible weakening at a time to the
check, run the whole test module against each, and require that a *named* test reddens for
every one. `check_restated_counts` (`TK58`) was swept over ten weakenings. Nine were caught
by exactly the test that claimed to guard them; the tenth — widening one of its three
patterns to allow an intervening word, the single most likely "improvement" anyone would
make — **broke the check while the whole module still passed**, because the test that owned
that property asserted on one pattern and there were three. The hole was in the
*instrument*, and no amount of re-reading the check would have shown it.

Three rules fall out, and they are cheap enough that there is no excuse:
* **A test module that guards N cases must assert on all N.** One representative is how a
  suite silently becomes decoration.
* **Pick the mutations a future editor would actually make** — relaxing a regex, deleting
  a floor, widening a scope — not deletions of whole functions.
* **Restore from memory in a `finally`, and diff afterwards.** The sweep rewrites a tracked
  file in place; on this repo that also means writing bytes back with the original line
  endings (`newline=''`), or the "restore" lands as a whole-file CRLF diff.

The sweep script itself is throwaway and gitignored — but its *table* is evidence, so it
goes in the test module's docstring, where the next reader is already looking. See
`tests/test_handoff_lint_count_guard.py`.

**★ A sweep needs an `M0` — a control mutation whose expected red is NAMED IN ADVANCE
(added 2026-09-13, `P6` step 0).** The sweep's output has two failure modes and they look
identical: "no test reddened, because the pin is inert" and "no test reddened, because the
attribution is broken". On 2026-09-13 a sweep over new Lean `decide` pins reported
`RED: <unattributed>` for all six mutations — the error-location regex expected
`…lean:N:C: error` while lake prints `error: …lean:N:C:` — so the "candidate inert pins"
list came back as *the entire module*. A broken harness had produced the most alarming
possible finding, and nothing in the output said so.

The fix is one extra mutation, run first: **break a pin's own claim and require the sweep to
attribute the red to that pin by name.** If M0 does not name its own pin, every other row in
the table is uninterpretable and the run is void. It costs one build and it converts the
sweep from a thing you read hopefully into a thing that can fail loudly. This is
§"Sabotage your instrument too" specialised to sweeps, and it is cheap enough to be
mandatory.

**Sweeping a `decide` pin is not the same as sweeping a test.** A `decide` pin cannot fail by
passing — it either proves the proposition or reds. Its failure mode is **asserting something
true regardless of the witness**: an inert pin that reads like evidence. So mutate the
*witness*, not the pin, and require a named red per pin. Two results from that run worth
transferring:
* a pin that only reddens under a **two-part** mutation has a conjunction for its content,
  and should say so (there, "the widening admits *and* it is not engaged");
* a mutation that reddens nothing can still be **honest** — two pins there assert a vacuity
  that holds for any store, so the store's shape genuinely cannot matter. Record it as INERT
  with the reason, because the alternative is a reader inferring that the unused part of the
  witness is load-bearing.

**★ A MUTATION NEEDS ITS OWN NON-VACUITY ARGUMENT, exactly as an ARM does (2026-09-13c).**
An `INERT` row means one of two very different things — *the pin does not depend on this*,
or *the edit did not change what the pin is about* — and the row looks identical either
way. `P6` step 2's sweep produced one of each, and only found out by re-reading the
mutation: `M12` retargeted a control node from `doc#parent` to `doc#viewer` to make it
"bridged", but neither shape is bridged-in at that store (its star restriction is on a third
type), so the mutation moved nothing and reported a clean pin. Re-aimed at a shape that
genuinely is bridged, it reddened immediately. **Before recording an `INERT`, state what
property the edit was supposed to move and check that it moved it** — the same discipline
§"A MEASUREMENT is an assurance step too" asks of a number. The same run produced two more
instrument failures for contrast, both louder: the `M0` control worked (so the previous
sweep's attribution bug had not returned), and ten of fourteen anchors matched zero times
because the sources were CRLF and the anchor strings LF. A loud instrument failure costs a
re-run; the quiet one costs a wrong conclusion.

**★ A RED ON A HELPER LEMMA DOES NOT PROPAGATE — Lean error-recovers a failed declaration
(2026-09-13e, `TK68`).** This is the quietest instrument failure found so far, because
nothing about the run looks wrong: the build fails, one name is attributed, the table reads
like a clean single-cause result.

`TK68` added an admission field and a helper (`GraphAdmission.noBridgedDerived`) turning it
into the form consumers want. The two mutations that mattered — **the tautology attack**,
re-ranging the field's quantifier over an always-empty list, i.e. exactly the "new field
claims nothing" failure the evidence block existed to refuse — reddened the helper and
**nothing else**. Run 2 added four pins that state the fidelity claim directly (*the bundle
REFUSES the schemas Python refuses*), re-ran, and got **the same one-name table**: when a
declaration's proof fails, Lean still admits it at its stated type, so every downstream use
elaborates cleanly and the pins never observe the mutation.

Two things follow, and the second is the general one:
* **Do not route an evidence pin through a helper.** Prove it off the primitive the
  mutation would touch. Rerouting the two refusals off the field directly is what finally
  made them red. A pin routed through a helper is unable, *by construction*, to observe
  anything upstream of that helper.
* **A sweep's attribution list means "at least these", never "only these"** — and this is
  the second independent reason, joining the cross-module one (a mutation upstream stops
  the build, so downstream pins are never evaluated; `P6` step 3a). That one is at least
  visible in the log. This one is not: the build proceeds, the pins compile, and the
  understatement is invisible.

The generalisation worth carrying past Lean: **whenever the sweep attributes a red to a
helper rather than to a claim, treat the run as incomplete and ask what the helper was
shielding.** Under the repo's durability ranking that is also the fix — the two refusal
pins are now permanent tests, not a docstring note about a limitation.

**Four more, promoted from the `HANDOFF.md` banner on 2026-10-07d (`TK130`), where they had
no other home:**
* **A green needs a CEILING control** (`P6` step 1, 2026-09-13b): an arm that does strictly
  more than the mechanism under test can. With it, a nonzero residual reads as "these nodes
  were never reached"; without it, it reads as "the mechanism is incomplete", and step 1's
  residual nearly re-planned step 3 for nothing. Worked example:
  `docs/tk77-crossable-census-2026-09-19.md` (`_ensure_own_bridges`).
* **A red on a PROOF is not a pin; ask which CLAIM went red** (`P6` step 3a, 2026-09-13d).
  Two mutations reddened only the proof of `structInv_writeBridgedOne`, so rewriting that
  proof would have retired the only evidence for two of the definition's three assertions.
  Behavioural witnesses were added first.
* **An arm instantiated at a CONCRETE witness is defeq-blind** to a mutation that preserves
  the witness's value (`TK68`, 2026-09-13e), so its silence under such a mutation is not
  evidence.
* **When two candidate fixes both turn the witness green, the witness cannot choose between
  them** (`TK73`, 2026-09-17): sabotage the thing the fix is supposed to DETECT and watch
  each candidate. The cheap one (one more cascade round) silently repaired genuine staleness
  and reported success. Record: `docs/tk73-cascade-quiesce-gc-2026-09-17.md`.

### A check that PARSES before it compares has two halves, and the easy sabotage tests one (2026-08-24c)

Most checks in this repo are *extract, then compare*. A sabotage input chosen in a shape
the extractor already handles exercises **only the comparison**, and passes while the
extractor is blind. It looks like a real red, which is why it survives review.

`scripts/handoff_lint.py::check_ledger_row_ids` shipped 2026-08-16 with this certifying
sabotage, and it is a genuine failure of the comparison:

    FAIL: docs/history/session-log.md:2 cites board id 'P99', which is on neither the
          board nor its retired-ids line.

`P99` is a shape `_ROW_ID` parses correctly, so the red proves the comparison works and
says nothing about the read. Meanwhile the extractor matched `R6` inside `R6-99` and
stopped at the word boundary — and `R6` **is** a real id, so an invented sub-item citation
resolved to its real parent and reported clean for eight days across every `R6-N` id
(nineteen of them, roughly a fifth of the live id space). Board row `TK46`.

Two rules, both cheap:

* **Choose the sabotage input in the shape that is actually blind.** If you cannot say
  which shapes the extractor handles, that is the thing to probe first. "The check went
  red" is not evidence about an input class it never received.
* **Assert on the INTERMEDIATE, not only the verdict.** A verdict cannot distinguish *the
  extractor read the id and judged it fine* from *the extractor never saw it*. The
  replacement pins compare token lists over one identical sabotaged corpus:

      inherited -> 0 violation(s); tokens ['R6', 'R6', 'P3', 'P6']
      ported    -> 1 violation(s); tokens ['R6-99', 'R6', 'P3', 'P6']

  The silence on the first line was not a judgement, and only the token list shows it.

⚠ **Widening an extractor to close a hole is itself a change that needs a control.** The
port above, applied alone, false-redded a *real* id (`R6-10`) that the board names in
prose and deliberately never gives a table row. A fix paid for in false reds is how a
believable check gets switched off. Pin the accept side (`tests/test_handoff_lint_row_ids.py`
`::test_a_real_sub_item_named_only_in_prose_is_accepted`) in the same commit as the
reject side — and keep any non-vacuity floor on the **narrow** harvest, or a broken parser
coasts on the widened one.

### A MEASUREMENT is an assurance step too — ask what the number would look like on nothing

Added 2026-08-17, from the `R6` measurement pass and `GS-2`. The section above says
sabotage your instrument; this one says the rule binds even when the instrument produces a
*number* rather than a verdict, and even when nothing is being "checked" at all. A profile
that decides an item is NOT MOTIVATED retires that item from the round — it is a gate on
implementation effort, and it goes green by default.

> **The five-second test, before you believe any measured number:**
> **what would this number look like if the probe ran on nothing?**
> If the answer is "the same as it looks now", the number is not evidence yet.

A share is the shape that fails hardest here, because **0/0 renders as a clean small
percentage** and a small percentage reads as "not a bottleneck". So: **print the
denominator next to every share** — the call count, the rows returned, the number of
comparisons — and read it before you read the share. That is the whole mechanism that
caught the first two of the four below.

**Four instrument corrections in one session (2026-08-17), each of which changed a
verdict, none of which was caught by any test:**

| the instrument | what it reported | what it was doing |
|---|---|---|
| `R6-2` expand probe | `R6-2 NOT MOTIVATED, 18.8%` | ran on a star-CLOSED schema, so `.pos` was empty by construction and the per-element fold it measures **never ran** — `members returned: 0`, 240 unions for 120 expands |
| the cascade probe | `R6-11`/`R6-12` **INCONCLUSIVE** | profiled `build_graph`, which bootstraps via `DeltaProcessor.backfill()` — the OFFLINE path. `reconcile_subject`: **0 calls** |
| the `R6-12` counter | `15.00x re-reconcile` | summed calls across all 30 write cycles; the claim is about intra-cascade duplication. Per-cascade: **1.00x** |
| the `GS-2` scope harness | 2 probes **FAILED** | read/wrote its subject files in **text mode**, so on Windows an LF file came back CRLF: the harness moved the very tree id it was measuring |

Three things generalise out of them:

1. **Wrong-workload is the dominant failure mode, not wrong-arithmetic.** Three of the
   four ran correct code over an input that does not reach the thing under study — the
   bootstrap path instead of the incremental one, a star-closed schema instead of a
   `pos`-bearing one. Before reading a profile, name the function the finding is about and
   confirm the run **called it a nonzero number of times**. `benchmarks/profile_r6.py`'s
   design is the durable form of this: counters keyed to each candidate's own claim,
   printed beside the timings, so a zero is impossible to miss.
2. **Right answer by luck is still a failed instrument.** `R6-2`'s first and second runs
   reached the *same* verdict, NOT MOTIVATED. That is why the correction is written down
   rather than quietly fixed: only the second run reached it for a reason it had measured.
   A verdict you would have published either way carries no information.
3. **An instrument can mutate its own subject.** The `GS-2` harness is the pure case — its
   I/O layer changed the bytes whose digest it was reading. Anything that writes to the
   tree it measures (a probe that edits and restores, a bench that leaves a database
   behind, a sweep that touches mtimes) owes a **baseline re-read after restore**: confirm
   you are back where you started before trusting anything the run said.
4. **Run the check against a CLEAN tree before you sabotage it — a check nobody can get
   green is as dead as one that never fires.** The whole protocol is about silence, so it
   is easy to forget that the opposite failure also kills a check: it gets commented out,
   or its floor gets loosened until it is slack. Two of this repo's checks were shaped by
   it. `HEADLINE_MAX` was scoped to the root ledger only after a wider version fired 60
   times on an **append-only** file whose entries may never be retro-edited — a check
   demanding a fix its own convention forbids. And `check_doc_links`' first version
   (2026-08-20) resolved the code-span *label* of `` [`../HANDOFF.md`](../HANDOFF.md) ``
   against the repo root and reported **32 violations on a clean tree**, every one of them
   a link that resolves fine when clicked. Both looked right when written. The baseline run
   is also what makes the later red *attributable*: if a marker is already present before
   the sabotage, that case proves nothing unless the new failure line names the sabotaged
   subject specifically.

The remedy ranking from "Prefer a mechanical refusal to a doc warning" applies unchanged.
For a measurement, rank 1 is the non-vacuity counter printed in the instrument's own
output; rank 2 is deriving the workload from the code path under study rather than reaching
for a convenient existing bench schema.

### The mirror instrument — a check that reads its subject's source

Every sabotage above works by breaking something **downstream** of the check. One class is
structurally out of their reach: a check whose expectation is derived from the **same
source** as its subject. Break the subject and it reddens on cue; it is blind only to that
source being wrong, because a defect there moves check and subject together.

**The five-second test, before you sabotage anything:**

> **If the SOURCE this check reads were itself wrong, would this check still pass?**
> If yes, it is a *mirror* — whatever else it certifies, it cannot certify that source.

**Worked example — invariant I9, which cost two live authorization fail-opens (2026-08-10).**
I9 audits the delta cascade by re-running `reconcile` and comparing. But `reconcile` reads
the same compile-time `parent_types` metadata that was wrong, so it **agrees with itself**
and reports green; paranoia mode was ON throughout both bugs and never fired. Note what this
does to the procedure: **I9 passes every sabotage in this document.** Break the cascade and
it goes red exactly as step 3 asks. The defect was upstream of both the instrument and its
subject, and no downstream sabotage can reach it.

**Remedy: derive the instrument from a *different* source than the subject.** The prototyped
fix for those bugs is a compile-time invariant that checks `parent_types` against the emitted
`RewriteFilter`s — what admission actually *accepts* onto the tupleset's storage leaves —
rather than against `_member_types`, the thing that was wrong. Different derivation, so a
`_member_types` defect moves one side and not the other; validated RED-before / GREEN-after.

### The mirror instrument's twin — a transcription fed the WRONG REPRESENTATION

A mirror instrument reads its subject's *source*. There is a second, sneakier member of the
family, and it looks like the textbook remedy: you **transcribe** the rule into the other
language and diff the two implementations. Different derivation, independent code — it looks
like exactly what the section above asks for. It is not, if you feed the transcription a
different *representation* of the input than the model actually receives.

**Worked example — leg 7's leaf allocation (2026-08-16).** `GraphIndex/Leaf.lean`'s
`persistedLeaves` models Python's `_build_plan_tree`. To check it, it was transcribed into
Python and diffed against the compiled `LeafFamily` table over every corpus and fixture:
**"82/82 derived keys agree, 0 disagreements."** Green, independent, non-vacuous-looking.

It was blind. The transcription consumed Python's **n-ary** `Union` AST. Lean never sees that
tree — `formal/conformance/encode.py::_fold_binary` **left-folds** n-ary unions, so the model
receives `((m₁ ∪ m₂) ∪ …) ∪ mₖ`, whose left spine contains sub-unions that are pure *by
accident of the folding*. Re-run over the binarized AST, the same instrument found a
disagreement immediately — on `nary_union_derived4`, which is **in `GRAPH_FRAGMENT`**:
Python allocates three leaves, the model merged them into one.

**The extra question this adds to the five-second test:**

> **Is my instrument consuming the same REPRESENTATION the subject consumes?**
> A transcription of the right rule over the wrong input shape is not an independent check —
> it is the mirror instrument with extra steps.

**Why the representations diverged is itself the lesson: the normalization was justified by
the wrong invariant.** `Core/Schema.lean` justifies left-folding n-ary unions by
associativity + commutativity — true of `sem`, and **false of the leaf ALLOCATION** read off
the same tree. Measured: `a or b or safe` → 2 leaves, `(a or b) or safe` → **1**, and the
encoder maps both to the same `Expr`. When a pre-processing step is defended by "property P
is invariant under it", check that every property your model *derives from that tree* is P.
The refusal is mechanical, not a doc warning:
`formal/conformance/test_conformance_state.py::test_no_corpus_nests_a_pure_union_inside_an_impure_one`.

**And check whether your *other* instrument could have caught it, structurally.** Here a
second, genuinely independent instrument was green too (`rawWriteRels` vs `RuleSet.apply`'s
real seed set, 744/744, with three positive controls). It could never have fired: it maps
`.closure _ => none`, and the offending key has no storage leaf, so **no closure-leaf
allocation error can move that number at all.** Two green instruments, one shared blind
spot — and the shared blind spot was not visible from either one's controls. When two checks
agree, ask what each is structurally incapable of seeing before you count them as two.

### "The only net" is a claim about a test, and it is usually untested (2026-08-20b)

The two sections above are about instruments that were blind. This one is about the *belief*
that a named test guards a property — a belief carried into a change's design without anyone
having watched the test fail, **while the repo's own ledger already said it wouldn't**.

**Worked example — `R6-10`'s star-expansion premise.** The `R6-10` memo is unsound if it
freezes `tupleset_parents`, because that fans a star parent through `_instances_of_type`,
which reads the global `Node` table — and `_reconcile` mutates that table mid-cascade
(step 2a interns, step 5 GCs). **No benchmark can catch the mistake**: `R6-3`/`R6-13`
measured 0 calls, so no benchmarked workload has an `RC2` star-tupleset shape at all. The
item's recon therefore named `tests/test_ttu_tupleset_parent_types.py` as *the only net*.

It is not a net. Sabotaging exactly the thing it supposedly guards — memoizing
`tupleset_parents` (S2), and again `derived_stored_parents` (S2b) — left **all 12 of its
tests green**. The module writes its pool in one batch and then queries, so it pins that a
star parent *is* expanded and never that the expansion stays *live*. Nor is it the only
blind one: under the same sabotage `tests/test_matrix.py` — the 4-way validation matrix
`CLAUDE.md` names as what pins "same semantics" — also stayed green (`24 passed`), as did
`test_lookup_oracle.py`. The sole evidence for that property is now
`test_star_expansion_is_not_frozen_by_the_memo`, written because the sabotage came back
green.

⚠ **The "26" this paragraph first carried is itself a worked example.** It was `pytest`'s
`26 passed` summary line from a **three-module** sabotage run (10 + 14 + 12 = 36, of which
10 failed), misread as a count of one module's tests — which collects **12**. It was written
into a permanent docstring in four places and propagated here as *literal observed output*
before a reviewer re-collected the module and caught it. A summary line is a fact about the
run, not about the module. **If you are recording a count as evidence, get it from
`pytest <target> -q --collect-only`, not from the tail of a run that spanned other targets.**

**The part that should sting: this was already written down.** The `2026-07-26` entry in
[`spec-deviations.md`](spec-deviations.md) says of a different fix that it *"passes every
pin in `tests/test_ttu_tupleset_parent_types.py`, because those write in one batch and
reconcile once; it would have failed only under incremental maintenance"* — the exact
limitation, in the right file, recorded a month earlier. It was not carried to the place
where someone would rely on the module, so it was re-derived from scratch by sabotage.
**A known limitation of a test belongs in that test's docstring**, where the person about to
lean on it will read it; a dated ledger entry records that you learned it, not that the next
reader will.

> **If you are about to rely on a test as the only guard for a property, sabotage the
> property and watch THAT test go red.** "Module X covers this" is a hypothesis. A module
> can pin the existence of a behaviour while pinning nothing about its liveness,
> freshness, or ordering — and the difference is invisible from the test names.

Note the shape: a **green sabotage is a finding**, not a non-event. It says either your
sabotage missed, or the guard you were counting on does not exist. Both are worth knowing
before you ship the change that depends on it.

**Two instrument failures from the same session, both caught by controlling the
instrument.** The first `S2` run returned `36 passed` — a green sabotage that was the
*probe's* fault: the test only drove `derived_stored_parents`, and step A had just rerouted
that path around `tupleset_parents`, so the sabotage was unreachable from the test. Widened
to drive all three routes, it went red. The first `S3` attempt (`outer = True`) produced
`33 failed, 3 passed` via `TypeError: object of type 'NoneType' has no len()` — an obvious
catastrophe, rejected under §"Choosing the sabotage" and replaced with the plausible
no-outer-flag form, which gave a clean `2 failed, 34 passed`.

### Never hand-write a Bool mirror of a `Prop` without PROVING it (2026-08-20b)

`#eval` probes over a Lean `Prop` need a `Bool` mirror, and a wrong mirror does not error —
it silently returns `true` for every clause, so the whole battery comes back green and reads
as a no-kill result. This has now bitten twice (the 2026-07-28 Leg-0 sweep, the 2026-08-16
`persistedLeaves` transcription), and a third time was caught in the act: the draft
`derNodeB` mirror of `CascadeStable.lean::DerNode` handed to the `P3` adjudication was
**wrong** — it omitted `variant == .plain`.

Two things caught it, and the cheap one is not enough on its own:

1. **A deliberately-failing control** — run the clause the mirror should *reject* and watch
   it come back `false` before trusting any green. (`CONTROL SlV: extrasDer=false`.)
2. **A proof, where the mirror is load-bearing**: `derNodeB_correct : derNodeB S k = true ↔
   DerNode S k`. A control shows the mirror is not *constantly* true; only the iff shows it
   is the *right* predicate. When a route decision rests on the probe — as `P3`'s did —
   pay for the iff.

### Prefer a mechanical refusal to a doc warning

Once you have found one of these, **do not fix it with a comment** — the next person
will not read the comment. Ranked by durability:

1. **Best — make the sabotage a permanent test.** Construct the degraded input in code
   and assert the guard raises. This converts "I checked it once by hand" into a check
   that survives you. (`test_required_leaf_kinds_are_exactly_the_compilers_kinds` is the
   pattern: it reads the kind literals out of the compiler's own source, so the floor
   and the compiler cannot drift.)
2. **Good — derive the expectation instead of hand-maintaining it.** Any hand-written
   list of "what should exist" is a future silent pass. Read it from the source of truth —
   and from one **independent of the subject**. Derived from the subject's *own* source,
   this rank degrades into a mirror (above): it stays green precisely when that source is
   the thing that is wrong.
3. **Acceptable — a hard floor with a stated provenance** (`-ge` with a measured number,
   a comment saying when it was measured and by what command).
4. **Weak — a docstring.** Use only when 1–3 are genuinely impossible, and say why.

Related standing rule: **prefer converting an `xfail` into a positive pin.** An `xfail`
*is* a failure that passes, which is why `verify.sh` budgets them explicitly
(`MAX_TESTS_XFAILED`) rather than tolerating them silently.

### A fix for a NON-DETERMINISM must be sabotaged ACROSS RUNS (2026-09-20g, `TK89`)

The usual sabotage — break the thing, watch it redden — **cannot see this class at all**,
because the defect is not a wrong answer on one run, it is two runs disagreeing. So a guard
against non-determinism can pass every test its author thinks to apply and still be wrong
about what it fixes.

`TK89` measured `_ensure/raw` at **6617** and **6589** in two back-to-back unseeded census
runs, and at **6627** twice under `PYTHONHASHSEED=0`. `PYTHONHASHSEED` is unset repo-wide and
`set` iteration order plausibly reaches a call count, so the diagnosis wrote itself: hash
randomisation. A mechanical fix followed — the probe re-exec'd itself seeded — and it passed
every *construction* check: it re-exec'd when unset, it did not when already set, the seed
printed into the table. Every one of those verifies that the guard **runs**. None verifies
that it **works**.

The one sabotage that could was: run the fixed thing twice. Two identically-seeded runs
booked **6609** and **6627**. The mechanism was refuted, and the guard was deleted rather
than kept — machinery whose comment claims something false is worse than none, because the
next reader trusts it.

Two rules fall out.

* ⚠ **`n=2` cannot establish reproducibility, only refute it.** Two runs that agree are
  evidence of nothing; two that differ are proof. The seeded arm's `6627, 6627` was read as
  stability and it was luck — the same arm later produced `6609`. Before writing "stable",
  ask how many runs would have been needed to *see* the instability you are claiming is
  absent, and say `n` out loud.
* ⚠ **Name what your control controls for.** "The guard fires" and "the guard fixes it" are
  different claims and the first is much easier to demonstrate, which is exactly why it gets
  substituted. This is § "Sabotage your instrument too" one level up: the instrument here was
  the *fix*, and its failure mode was succeeding at the wrong thing.

The useful residue when the mechanism is not found: **write the tolerance where the number
is produced, not where the code is read.** `TK89` printed the non-reproducibility warning
into every census table, because a number gets transcribed into a document far more often
than a probe gets re-read — both of the historical tables that started the item were pasted
from stdout. That is § "Prefer a mechanical refusal to a doc warning" applied to a
measurement rather than to a check.

## Evidence — what to record and where

The sabotage is worthless if nobody can tell it happened. Record, at the point a
reviewer will see it:

* **In the test's own docstring** — the property guarded, and the sabotage that was
  observed to break it. This is the primary location.
* **In the commit message** — a short table of sabotage → observed output for anything
  new in the gate.
* **In `formal/history/PROOF_STATUS.md`** (for formal-side work) or
  `docs/spec-deviations.md` (for backend work) when the sabotage revealed a real gap
  rather than confirming a good check.

A sabotage report is only evidence if it quotes the **literal observed output**. "I
verified it fails" is not evidence; `plan-leaf kind(s) ['derived-tupleset-ttu'] are
produced by NO corpus` is.

## What this procedure cannot do

It cannot be mechanically enforced — there is no way for the gate to know you ran a
sabotage, and a check that claimed to verify that would itself be an instance of the
failure mode it polices. **The mitigation is placement, not enforcement:** the evidence
goes in the test's docstring and the commit message, where review sees it.

It also cannot turn coverage into proof. The generator-coverage leg reaches a large
majority of pairwise cells with `UNACCOUNTED == set()` and no hand-written exemption list —
and **a large minority of the pair space is still unreached even at `deep`**. So read a
green gate as **"the instruments we have found nothing"**, never as "there is nothing".
Publish the residue rather than rounding it away
(`docs/design/generator-coverage/README.md` §6 is the model: a coverage design that claims
completeness is the failure mode it was written to fix).

But publishing a residue does not keep it *readable*, and this one had drifted (found
2026-09-10, `TK44`; fixed the same day, `GC-1`). The sentence above, the frozen design's
own, and the gate's docstrings at `tests/test_generator_coverage.py:68` and `:428` were
**four statements of one measurement, carrying four different values** — and those last two
contradicted each other inside a single module, under identical wording ("unreached even at
`deep`"). Note how ordinary the cause was: they measured different things (HIT-only vs
HIT+REJ, `ci` vs `deep`, this tree vs the frozen prototype), so all four could be written
in good faith and no two agreed. ⚠ **And the first attempt to WRITE THIS PARAGRAPH UP added
a fifth wrong value** — the sentence above once read "roughly a quarter", a figure derived
by pairing one instrument's floor with another's framing. A note about a drifting number is
still prose, and prose is what drifts.

All four are now deleted and point at the one home:
`tests/test_generator_coverage.py::test_report_cell_coverage`. Run it with `-s` and take
the residue together with the date you read it, never from prose.

Nothing mechanical catches this class yet:
`scripts/handoff_lint.py::check_restated_counts` scans top-level `docs/` and `tasks/`
markdown for restated *census* counts (`N checks`, `N tests`, `N open tasks`), so a
**percentage** sitting in a **`.py` docstring** is outside its scope on both axes. Widening
it is open work in the tree (`GC-1`), and is not free: that check was landed only after a
census showed it arrived red on six real lines and no legitimate ones, and a fourth pattern
is required by its own contract to name the rot that motivated it. Note what this settles, though: a practice, not
the question of whether that UNKNOWN residue is worth *attacking*. **That was decided
2026-10-12c (`TK44`)**, reasoning in
[`tk44-generator-coverage-census-2026-10-12.md`](tk44-generator-coverage-census-2026-10-12.md)
§ "Decision (2026-10-12c)": attack the part a generator can reach, publish the part no
accepted schema can carry, and derive the split rather than list it.
`tests/test_generator_coverage.py::_unknown_classes` computes the classes;
`::test_every_pair_of_hit_features_is_reached_together` holds the reachable gap at zero,
and `::test_refused_only_features_are_tupleset_shapes` fences the published refused-only
class to the tupleset-shape parse refusals. The residue's size still has one home,
`test_report_cell_coverage -s`.

And it says nothing about the **plan** you are executing. Treat a scope/design document the
way you treat a check: E-chain legs 2/3/4 each landed a correction to their own plan — two
instructions refuted by measurement, a gate specification found insufficient **three legs
running**, an obligation inventory that missed a hypothesis — and leg 7's §4 prescription
("fork `writeDirect`") was refuted outright by a 20-line probe. Measure a plan's load-bearing
cells before paying its cone. Corollary from `ttuStarFree` part (iv) (2026-08-16): a step
deferred because a question "might block it" is a *measurement you have not run* — the
analogous decidability question was answered NO-BLOCK in one session after two sessions of
assuming it.

It also does not replace the formal side's **attack-first** rule
(`formal/HANDOFF.md` house rule 2 — try to REFUTE a theorem statement with `#eval`
against the real definitions before proving it). The two are the same instinct pointed
at different objects: attack-first guards against proving something false, sabotage
guards against trusting a check that verifies nothing. **A session that kills a false
statement, or exposes a hollow check, is a GOOD session — record the finding.**
