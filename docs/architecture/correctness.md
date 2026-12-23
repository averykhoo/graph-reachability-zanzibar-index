# The correctness argument

What "correct" means here, why we believe it, and — honestly — where belief rests
on arguments vs. machinery vs. nothing. Companion to `theory.md` (the math) and
`verification.md` (the tooling).

## 0. The contract

For every store: after any accepted op sequence, every backend answers every
`check` query identically to the reference semantics; every backend accepts and
rejects the same op sequences (validity parity); a rejected or failed op changes
nothing observable (atomicity, I12); and under the async schedule, a caught-up
index is indistinguishable from a synchronously-maintained one.

The reference semantics is not a paper document — it is the **oracle**
(`tests/oracle.py`): a pointwise, boolean-aware evaluator with no shared code with
either backend (own parser, stdlib only). When implementations disagree, the oracle
is ground truth by definition; an engine is wrong until proven otherwise.

## 1. What is correct *by construction* (arguments, in theory.md)

| claim | argument | machine check of the precondition |
|---|---|---|
| removal of any edge restores exact reachability | path counts form a group; insert/delete are inverses (theory §1.2) | I1 (count algebra), I2 (acyclicity — the bijection's precondition), add-then-remove property tests |
| derived relations have one well-defined meaning | stratified perfect-model semantics; compile rejects SCCs (theory §1.4) | I8 (compile-time), cascade quiescence assert |
| the cascade terminates and lands on that meaning | idempotent reconcile + finite strata (theory §1.4) | I9 (fixpoint audit: a second reconcile changes nothing) |
| identical logical states have identical rows | canonical representation rule (theory §1.5) | permutation-invariance + row-multiset restoration properties; I6 |
| star×boolean answers are exact for `'*'`, concretes, and ghosts | normal-form closure of the star algebra (theory §2.1) | the pinned table asserted by MemberSet property tests + the matrix grids (which always include ghosts and `'*'`) |
| async ≡ sync after catch-up | index state is a function of (schema, log prefix); both schedules run the same step over the same order (theory §3) | async-vs-sync equivalence tests; replay-from-zero property |
| exactly-once apply across crashes | applied rows + cursor commit atomically; applier locks before reading the cursor (theory §3) | crash-injection tests (mid-batch failure, retry) |
| the log is replayable | validity enforced at admission ⇒ log contains only appliable ops | apply-time rejection is a hard failure (`InvariantViolation`), so any violation of this claim is loud, not silent |

"By construction" never means "unverified": each argument's *preconditions* are
what the invariant machinery re-checks continuously. I1/I2 are not tests of the
counting theorem — they are tests that the store still satisfies the theorem's
hypotheses after every commit.

## 2. What is pinned *empirically* (redundant implementations)

The deepest protection is not any single check but **independent redundancy**:
four evaluators of the same function (oracle, set engine × two set
representations, graph index) plus the composed system, compared in lockstep —
unanimous accept/reject and full-grid `check` equality after *every operation* of
randomized walks, over grids that always include the universe, ghosts, and `'*'`.
A bug must now be *correlated* across independently-written evaluators to slip
through. Uncorrelated-bug independence is explicit design: the oracle shares no
parser and no set code with the backends, and the two `SetOps` implementations
share no set representation.

On top of the matrix: handwritten scenario tables (every expected boolean computed
by hand with a justifying comment — the anchor that would catch a bug *common* to
all implementations of a misunderstood semantics), metamorphic laws
(`A∖B ≡ A∖(A∧B)`, distribution, De Morgan — schema-level identities that don't
depend on any implementation), compiled-output byte-identity goldens, and the
hypothesis stateful machine. The fuzzing layer has earned its keep: it found the
pinned-node leak, the duplicate-add divergence, and (via the S4 equivalence test)
the backfill enumeration gap — all after the example-based suites were green.

## 3. Paranoia mode: making violations loud at the moment of writing

Every commit in the test suite runs, inside the transaction, the invariant checker
(`check_invariants`: **I1–I7 + I10 + I13** — read off the function body 2026-07-26; its
own docstring says "I1–I6 + I10" and is wrong, and the schema-dependent half, I3/I4/I5/I6
+ I13, only runs when `schema_info` is supplied. I8 is compile-time, I9 is the
matrix/parity per-op fixpoint audit, and I11/I12 are test-level — none of those three
groups runs here; `verification.md` has the per-invariant table) and the delta-scoped
verifier (each outbox flip re-derived by BFS over
direct edges and compared to the closure row) — a violation aborts the commit — and
runs the checker again post-commit in a fresh session. **"Every commit in the test suite"
is literal:** paranoia is wired by `tests/wildcard_helpers.make_wildcard_index` and by
`Store.__init__`, which takes `paranoia=` and honours `ZANZIBAR_PARANOIA` but
**defaults to `'off'`**, so a production deployment that configures nothing runs this layer
dark (see §4's "Paranoia off" gap). This sentence read "`ConnectedStore` never installs
it" until 2026-09-19 — true before ZT-P1-3, stale after. An opt-in fourth tier,
`'fixpoint'`, adds a per-cascade I9 check above `'full'`
(`verification.md` §"Paranoia mode"; TK82). This converts "eventually a
grid comparison fails somewhere downstream" into "the writing transaction itself
refuses", which is the difference between a reproducible bug and an archaeology
project. The seeded-corruption tests prove each invariant class actually fires.

## 4. Known gaps (documented, not defended)

* **The oracle itself is unverified.** Mitigations: it is small, pointwise, and
  recursion-guarded; the handwritten scenarios pin it against human-computed
  expectations; metamorphic laws constrain it independently of any implementation.
  A semantics bug shared by the oracle *and* both engines *and* the hand
  computations remains logically possible.
* ~~Latent pure-union TTU divergence~~ **closed** (review round): untainted TTU
  tuplesets with computed/rewritten arms are now rejected at compile — the OpenFGA
  model-validation approach — so the graph can no longer silently propagate
  rewrite-derived parents the raw-tuple backends never see.
* ~~Check-level divergence on derived-TTU userset subjects~~ **closed**
  (found 2026-07-12 by the lookup-surface oracle gate; fixed 2026-07-13):
  userset-shaped subjects whose truth flows through a stored tupleset parent of
  a *derived* TTU answered False on the graph index where the oracle and both
  set engines answer True — the plan evaluator now applies the from-chain
  identity rule, reconcile enumerates from-chain keys, and `_leaf_concretes`
  lifts the target's residue `upos` into the audit. The strict xfails are
  flipped to plain regression pins in `tests/test_lookup_oracle.py`, and the
  matrix grids now query from-chain/userset subjects on derived-TTU families
  (the blind spot that let it survive) — mechanisms and adjudication in
  `docs/spec-deviations.md` (2026-07-13 entries).
* **SQLite rowid-reuse corners**: the dead-id-in-neg hazard is mitigated
  (full-reconcile pruning); I7's corner turned out to be a *false positive* (a
  same-transaction recreate reusing the max rowid), now handled by the version-1
  lineage-restart rule — the residual blind spot is an in-place regression to
  exactly version 1. Real databases with non-recycling sequences have neither.
* **Tokened reads against a stale evaluator catch up O(delta).** The `at_least`
  fallback is watermark-aware (`StaleRead` when the session snapshot itself predates
  the write), which makes it *correct* across sessions; a stale tokened read now
  tails only the committed log delta into the evaluator (`catch_up_evaluator` →
  `apply_logged`, O(delta)), not a full O(live tuples) rebuild. Fine at human scale;
  a hot multi-reader deployment would still want a shared invalidation signal to
  avoid per-reader tailing. ⚠ **That signal would be correctness-adjacent, not just
  throughput.** The freshness contract (`at_least`, `StaleRead`) is what makes tokened
  reads correct across sessions, and a shared invalidation signal is a *new way for a
  reader to believe it is fresh*. Any such design must state what happens when the
  signal is LOST or delayed, and the answer has to fail closed onto the token — a
  reader that treats silence as "nothing changed" has upgraded a lower bound into a
  recency claim, which the bullet below says the contract never makes.
* **Concurrency coverage is SQLite-shaped by default, with a real-server leg on
  demand.** `_lock_store`'s `FOR UPDATE` arm no longer runs only in the imagination:
  `tests/test_postgres_ha.py` drives it against a live PostgreSQL and observes the
  block, its row granularity, and its release. CI runs that leg on every push
  (`verify.sh pg`), but it needs a server (`ZANZIBAR_TEST_DSN`), so a default `pytest tests/` still proves nothing about the
  server path; the pysqlite transaction quirks worked around in the other tests mean
  the two legs exercise genuinely different isolation paths.
* **Paranoia off = most runtime checking off.** Production would run on the
  by-construction arguments plus whatever sampling is wired then; the 2× suite
  cost is paid only while prerelease.
* **Freshness tokens lower-bound, never upper-bound.** `at_least` guarantees "at
  least this fresh"; nothing bounds staleness of un-tokened replica reads except
  the worker's cadence. That is the intended zookie semantics, but it is a
  guarantee *shape*, and callers must not read it as recency.
* **Multi-writer admission is serialized, but concurrency coverage stays
  SQLite-shaped.** Multiple `TupleSource`/`Store` writer instances on one
  store are now correct by construction: each write runs a per-store critical
  section (`_lock_source`, a `FOR UPDATE` lock on the `SchemaRecord` row → catch the
  evaluator up → validate → append, one transaction), so duplicate / remove-existence
  / cycle-parity admission validates against caught-up committed state, and the
  in-section append makes log ids commit in order per store (closing the out-of-order
  log-id skip hazard). **Caveat, kept prominent but narrowed (2026-07-27)**: the
  `FOR UPDATE` semantics that make this hold are now *observed* on PostgreSQL —
  lock ordering, contiguous exactly-once log rows under 4 concurrent writers, and an
  index identical to a single-writer replay — but only on the opt-in server leg, and
  that leg also *falsified* three things this document used to assume (see
  `docs/spec-deviations.md` 2026-07-27). SQLite still renders the lock to a no-op and
  serializes writers itself, so the default CI run exercises a different path.
  Throughput under contention remains untested beyond the retry-on-busy convergence
  tests — and **this one is owed rather than accepted**, unlike its neighbours in this
  section. The open question is not correctness but shape: the critical section holds
  the source lock *and* runs an evaluator catch-up inside itself, so its length grows
  with the replica delta, and nobody has measured whether that degrades gracefully or
  pathologically as writers are added. The deliverable is a measurement and a recorded
  number, not necessarily a fix; the place for it is `tests/test_postgres_ha.py` on the
  opt-in server leg, since SQLite renders the lock to a no-op and cannot answer it.
  Budget for the result changing this prose rather than ratifying it — that leg has
  falsified three of this document's assumptions once already.
* **Supported backends, and where the dialect knowledge lives.** SQLite is the
  dev/test backend; **PostgreSQL is the supported server and the only one the gate
  ever exercises** (`tests/test_postgres_ha.py`, via `bash scripts/pg_local.sh start`
  + `ZANZIBAR_TEST_DSN=<dsn>`). **MySQL is not supported** — treat any InnoDB claim in
  this tree outside `docs/history/` as a bug, not as background: one such claim was
  half the justification for accepting `SERIALIZABLE`, which reproduced a live
  authorization fail-open. `READ COMMITTED` is the only accepted isolation level and
  `TupleSource`/`Store` refuse anything else at construction
  (`UnsafeIsolationLevel`). All access is otherwise flavour-agnostic through
  SQLModel/SQLAlchemy; the entire dialect-specific surface is three places —
  `src/zanzibar/graphindex/core.py::is_sqlite`, `src/zanzibar/graphindex/core.py::take_row_write_lock`, and
  `src/zanzibar/store/source.py::assert_read_isolation` — and new branching belongs there
  rather than spread across call sites.

## 5. How to extend without breaking the argument

New feature → say which row of §1's table it touches → keep the precondition
machine-checked (extend an invariant or add one) → add it to the matrix walk or a
metamorphic law → never edit a golden or an oracle answer to make a refactor pass
(the goldens and the oracle ARE the spec; a deliberate semantics change goes
through the deviations log and the handwritten scenarios first).
