# Spec deviations log — the dated divergence ledger

**LIVING — append-only.** Every entry is true *as of its date key* and is never rewritten;
a later entry, or a dated `>` blockquote appended inside the entry, names what it refutes
(`docs/README.md` §6). The `## YYYY-MM-DD[letter]` keys are stable citation targets cited
from code, tests, `formal/` and both boards — **keep them byte-stable.**

Opened per `docs/specs/graph-boolean-ivm-spec.md` §0, whose charter — *"append a dated
entry to `docs/spec-deviations.md` saying what changed and why"* — this file still keeps.
It has since outgrown that scope: it also carries connected-store, wildcard-spec,
zero-trust, incident and user-adjudication entries. What belongs here is a dated record of
where an implementation diverged from a spec's *adaptable* prescriptions (concrete names,
signatures, layouts, mechanisms marked *(adapt)*), plus P0 recon findings where a spec's
repo-facts differ from repo reality. Frozen items (§0 list) are never logged here — a
frozen conflict stops the work and goes to the user instead.

⚠ **This file does not answer "is it still open."** A dated entry is written in the present
tense of its own day and cannot be trusted for live status — several below say "NOT FIXED
here" about things fixed hours later. **What is still latent today lives in
[`latent-gaps.md`](latent-gaps.md)**, which has replace semantics; ranking lives in the
task tree (`python scripts/task.py show <id>`; the [`HANDOFF.md`](../HANDOFF.md) board
until the 2026-09-06 cutover). Split out 2026-08-20 (row `HS-2`).

**Ordering, so an append lands in the right place:** the entries from the top down to
`## 2026-07-29` are **newest-first**; the file then restarts at `## 2026-07-07` and runs
**oldest-first** to `## 2026-07-28` at EOF. New entries go at the TOP, directly under the
`---` below. (This note said "the first seven entries … 2026-08-14" until 2026-09-06b — a
count that went stale on the very next append; `grep -n '^## 20'` is the live list.)

---

## 2026-12-30 — the outbox is a per-store setting, off by default

**What changed.** The boolean spec (§4) has every reachability flip insert an outbox row. Now
`src/zanzibar/graphindex/overlay.py::Overlay._send_flips` writes rows only for a store whose
`zanzibar_store_v2.change_log` is on (`src/zanzibar/store/build.py::set_change_log`; the
statement that takes the store lock returns it, `src/zanzibar/graphindex/core.py::lock_store_row`).
The table has its own metadata (`src/zanzibar/graphindex/models.py::change_log_metadata`) and a
database that never had a log on has no table. Each switch writes a `SNAPSHOT` row, except a first
switch on of an empty index. With the log off the full paranoia tier holds the pairs the writes
changed against the pairs the cascade's memory took in (`closure flip not reported to the
cascade`), and I10 is not checked.

**Why.** DEC-49 (owner): the log was about 63 million rows for one grant on full Jira.

**Limits.** A follower of a log that was switched off reads empty lists after its one
`SnapshotRequired`; no check was built for that (owner, 2026-12-29). Pins, with the sabotages:
`tests/test_tk404_change_log.py`.

## 2026-12-30 — the cascade hears what changed from memory, not from the outbox

**What changed.** The boolean spec has the cascade read the outbox by keyset pagination from the
transaction's starting watermark. `src/zanzibar/graphindex/processor.py::DeltaProcessor.run_cascade` now takes
what its transaction wrote from a per-`Session` set in memory (`src/zanzibar/graphindex/unheard.py::drain`). The
outbox rows are still written where the log is on (the entry above); the watermark argument is
ignored.

**Why.** Step 1 of TK-404: the cascade must not depend on rows that a later step may not write.

**Limits.** A change committed by an earlier transaction without a cascade, made through another `Session`,
or undone or committed by a savepoint or commit of the raw `Connection`, is not heard; `backfill` repairs
it. The full list is in `CHANGELOG.md`. Pins, with the sabotages: `tests/test_tk404_cascade_memory.py`.

## 2026-12-27 — `TK-380` / `TK-387`: a graph-index read answers from one moment or refuses

Closes the 2026-12-25 `TK-349` entry below (`TK-355`): no lookup is returned unverified. A check of a stored answer
and a person's lookup are one statement each; a read of several statements (`lookup_reverse`, userset lookups, the one
check that evaluates a plan) is made again when the index moved and raises `StaleLookupIds` after
`src/zanzibar/graphindex/wildcard.py::LOOKUP_TRIES`. No spec says what a read answers when commits land during it;
this is the choice. Design and limits: `docs/tk380-rebuild-span-2026-12-27.md`.

---

## 2026-12-26b — `TK-349` blocks: at the path-count bound a move can be refused that was accepted

**What changed.** `graphindex/blocks.py::_write` writes all additions of a piece before its removals (it must: for one
round a key can gain a person who holds no stored tuple any more). A subject moved from one key to another, both
leading to one object, is counted on both paths for that moment, so at `core.py::MAX_PATH_COUNT` (2^31-1 paths on one
pair) the write raises `PathCountExceeded` where one object at a time accepted it; with a small `PAIRS_IN_MEMORY` the
keys fall into different pieces and it is accepted. No access is granted wrongly. Pinned by
`tests/test_tk349_blocks.py::test_a_move_at_the_path_bound_is_refused_when_one_piece_holds_both`.

## 2026-12-26 — `TK-357`: a cascade or apply step that raised part way refuses the commit

**What changed.** The boolean spec §5 runs the cascade in the write's transaction and says nothing about one that raises.
We told callers to roll back, or to run it again and commit; the second could commit a revoked permission as still granted,
because the dependents of a residue-only change are known from `processor.py::DeltaProcessor._bumped`, in memory only.
`run_cascade`, `reconcile`, `reconcile_subject`, `reconcile_subjects`, `backfill`, `store/apply.py::advance_index` and a
size refusal out of `WildcardIndex` now poison the session (`_interrupt.py`): the commit and further writes raise
`InterruptedWrite` until a rollback. Refuse, not repair. One repair, where nothing raises: the dependents a `reconcile`
outside a cascade leaves are kept on the session until the transaction ends
(`graphindex/cascade_mark.py::keep_bumps`), and every `run_cascade` checks them. Routes and evidence: `docs/tk357-cut-cascade-2026-12-26.md`.

## 2026-12-25 — `TK-349` step 3: a write call is worked out in memory and sent once

**What changed.** The wildcard spec and the boolean spec describe a write as row changes in the database, one after the other,
that the next step reads back. `src/zanzibar/graphindex/overlay.py::Overlay` now holds the rows one write call has read and changed;
the core, the bridges, the processor and the cascade's frontier read it first, and the database only for what it does not know. The rows go out
when the outermost call ends (`::write_call`), or before a change that would make more than `::PAIRS_IN_MEMORY` (50,000) pairs wait.
The rows, and the order of the outbox rows, are those of before. On PostgreSQL that order used to follow the order in which the server returned
rows, so it could differ from the one on SQLite; no difference was seen any more (`docs/tk349-seam-in-src-2026-12-25.md`).

**What a user can see.** (1) Nodes, edges and residues no longer pass through the session's flush. (2) A statement on the same
`Session` during a call (only a listener can run one) makes the rows go out first; one on the raw `Connection` does not. (3) A call cut off inside
one change drops what waits, and the commit raises `InterruptedWrite` until a rollback, also for `ReachabilityIndex` or `DeltaProcessor` without a `Store`.
Before, the half that had reached the database could be committed there. An ordinary refusal before the first change of an edge is as before: what the call had finished is
sent, and the caller decides. (4) A commit inside an open call raises `InvariantViolation`. (5) An operand that
the processor reads without having named it before raises `::UndeclaredRead` instead of asking the database.
Built and measured in `docs/tk349-seam-in-src-2026-12-25.md`; the model: `formal/CORRESPONDENCE.md` §7.1.

---

## 2026-12-25 — `TK-349`: a graph-index lookup under constant commits can still mix two moments (NOT FIXED here)

No spec says what a lookup answers when commits land while it runs. `src/zanzibar/graphindex/wildcard.py::WildcardIndex._read_once` (`lookup_reverse` of a
derived relation, `lookup` of a userset) now tests before and after that nothing was committed, and starts again, three attempts in all.
**The third is returned unverified**, so when commits land during all three the answer can mix moments, a stale ALLOW included. An independent
check produced it on SQLite and on PostgreSQL with commits forced into every attempt. It also produced it on `80021ac`, the code before, with commits
forced into the one attempt there was: the fault is older, and rarer now. The other lookups are never tested. Closing it needs either a read snapshot, which the
rule "`READ COMMITTED` only" forbids today, or an error after the last attempt; that choice is `TK-355`. Measurements:
`docs/tk349-lookup-parents-2026-12-25.md`.

---

## 2026-12-25 — `TK-28`: the bulk build is one builder over sets, and takes recursive schemas

`src/zanzibar/graphindex/closure_stream.py` and a new `src/zanzibar/graphindex/bulk_build.py` replace the in-memory builder (P13, N18) and
`bulk_backfill.py` (R4-BF). Same rows as the tuple-by-tuple load, `bulk=False`, which stays as the reference. **Two entries of
2026-12-08 below no longer hold:** `build_index` does not fall back for a recursive schema, and `bulk_build` does not refuse one.
One line moved in the processor: `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_cycle` starts from the keys of a data cycle in
sorted order, so that a residue's `version` (how often it changed on the way) is the same whichever builder made it; answers do not
depend on it. Design, measurements, limits: `docs/tk28-streaming-builder-2026-12-25.md`.

---

## 2026-12-25 — `TK-349`: a recursive component is solved inputs first; only a data cycle is cleared

**Spec §1.9 amended in place** (a dated clause). `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_scc` cleared every
key below the scheduled ones and derived them all again. It now reads up from the scheduled keys, takes the strongly connected
parts inputs first, reconciles a key that is on no cycle once and in place, and goes on below it only if it changed. A data cycle
(`a` parent `b`, `b` parent `a`) is cleared and iterated as before. Same rows, same answers; fewer outbox rows, because a pair that
does not flip is no longer deleted and written again. What it gives up: the old solve also repaired damage below a scheduled key by
accident. `audit_fixpoint` finds and `backfill` repairs such damage, as for every other relation. The argument is in the docstring;
measurements and limits: `docs/tk349-ordered-solve-2026-12-25.md`.

---

## 2026-12-25 — `TK-349`: the Lean model's derived-edge copies fall to one per ledger row

**What moved.** The Lean cascade now re-evaluates only the subjects a round changed, as Python has
done since 2026-12-24. The model adds one copy of a derived edge per re-evaluation of its subject
(`formal/CORRESPONDENCE.md` §7.2 item 6), so all 22 rows of the derived-arm ledger
(`formal/conformance/test_conformance_state.py::test_derived_arm_multiplicity_ledger`) now read 1
on both sides; 21 of them were 2 to 6 on the Lean side. No row appears or vanishes, and Python's
side, always 1, does not move. **The golden was regenerated on purpose the same day**, after an
independent check regenerated the same bytes: `formal/conformance/derived_arm_multiplicity.json` changed
in 21 Lean values and nothing else.
**The floor on stacked rows is gone** (it could only be 0). Its job, noticing a Lean binary that
reports every count as 1, is done by
`formal/conformance/test_conformance_state.py::test_edge_counts_channel_is_not_clamped`, whose
store the model still holds twice.

---

## 2026-12-24 — a build of the whole index writes one outbox row, and a reader that crosses it is refused

**What changed.** The boolean spec's outbox (§4) has a row for every reachability flip. `src/zanzibar/graphindex/bulk_build.py::bulk_build`
now writes ONE row with the action `SNAPSHOT` for the whole build instead of an `ADDED` row per closure pair, and
`src/zanzibar/graphindex/outbox.py::outbox_rows` / `::drain_deltas` raise `SnapshotRequired` when such a row lies above the
position they are given. `::prune_outbox` keeps the newest such row beside the head row. A rebuild through the incremental
constructor always writes the row too (`src/zanzibar/store/build.py::_materialise`), also when somebody emptied the outbox by
hand; a first incremental build into an empty outbox does not, because its stream is complete.

**Who read those rows (READ, 2026-12-24).** Nobody in the package. The cascade starts from a watermark taken under the store lock in
its own transaction; the paranoia verifier starts from the last commit; bitmap lookups and the id maps do not read the
outbox. Only an outside copy that follows the outbox could, and it was already wrong across a rebuild: the rebuild listed what it stored and
no `REMOVED` for what it threw away, so a pair revoked in between stayed in the copy (a stale ALLOW; blocker 4 of the 2026-07-29c
entry). It now fails and says what to do.

**Also changed.** `src/zanzibar/graphindex/invariants.py::verify_outbox_deltas` checks EVERY pair when its range holds a build and ignores the
claims below it, so a guard raised from `residue` to full after a rebuild no longer refuses a healthy commit.
`DeltaProcessor.run_cascade(0)` on a bulk-built store used to derive everything again; it is now refused with a pointer to `backfill()`.

**Measured (RUN, 182,030 closure pairs, table plus indexes).** Outbox after one build: PostgreSQL 26,673,152 -> 49,152 bytes, SQLite
15,638,528 -> 8,192; after a rebuild on top: 53,264,384 -> 49,152 and 31,485,952 -> 8,192. Rows: 182,030 -> 1, 364,060 -> 2.

**Upgrading.** Upgrade every process that uses the store before the next build or rebuild, the ones that only follow the outbox
included. An older version does not know the row: its `drain_deltas` returns it as an ordinary delta, its full paranoia check
refuses commits, and its `prune_outbox` can delete the row. A rebuild made by an older version left no such row and cannot be
recognised, so anyone who follows the outbox takes a new copy once after upgrading.

**Limits.** Code that reads the table with its own SQL is not refused; it must stop at a `SNAPSHOT` row itself (`userdocs/how-to/prune-outbox.md`).
On SQLite, emptying the outbox by hand makes its ids start at 1 again, so a copy from before that is not refused even though the
rebuild writes its row; `prune_outbox` keeps the head row for this reason. Pins, with the sabotages: `tests/test_outbox_snapshot.py`.

---

---

## 2026-12-09 — `TK-320` (`DEC-29`): the two backends accept the same schemas; the set engine no longer serves what the graph refuses

**What changed.** `src/zanzibar/setengine/engine.py::SetEngine.__init__` used to catch `UnsupportedByGraphIndex` /
`CyclicDerivedDependency`, set `_ruleset = None` and run oracle-only (data-cycle rejection off). It now re-raises, so a
standalone `SetEngine`, `Store` and `parse_openfga_schema` accept or refuse the same text with the same exception and
message. Census rows D3-D8 (an object-wildcard shape on, expanding onto, upstream of, or on the tupleset of a derived
relation; a star tupleset over a derived TTU target; a wildcard userset over a derived relation) are BOTH-REFUSED: none
occurs in the 50 OpenFGA sample stores or the Atlassian fixtures, so under `DEC-29` they are "not supported because no
known use yet", and every message now says so (`src/zanzibar/schema/errors.py::NO_KNOWN_USE`). D10 (data-cycle admission)
is gone with the ruleset-less mode. D1 (`enable_boolean=False`) stays, as a caller-chosen restriction that `SetEngine` and
`Store` cannot reach (decided PROVISIONAL, reasoning in the plan). D2 was `TK-312`. Pins:
`tests/test_tk320_acceptance_parity.py`, `tests/test_tk116_oracle_only_setengine.py`. Plan and every decision:
[`tk320-acceptance-parity-2026-12-09.md`](tk320-acceptance-parity-2026-12-09.md).

**Coverage retired, on purpose.** The set engine was differential-tested against the oracle, with removes, on those six
refused families (`TK116`, `TK142`, `TK148`). With no engine built on those schemas the walks have no subject; the oracle
still accepts them (it is independent and has no refusal). If a family is ever lifted, its `WITNESSES` entry keeps its
script for the walk to return.

---

## 2026-12-08 — `TK-312`: positive recursion through derived relations is accepted (SCC least fixpoint); the Confluence golden is new; `bulk=True` falls back on a recursive schema

**Spec §1.9 amended in place** (a dated sentence inside item 9, original text kept): the boolean spec said any SCC
through a derived relation is a compile error. Since `TK-312` (`DEC-25`) only a cycle through a negative edge (`but not`
subtrahend) is refused; a positive SCC is solved as a least fixpoint by
`src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_scc`, parked and solved by `::_run_cascade` after its
lower strata drain. In-fragment schemas run the unchanged one-pass wave. The set engine and the oracle already computed the
least fixpoint, so this closes a graph-side refusal, not a semantics change. The Lean gap is declared in
`formal/CORRESPONDENCE.md` §7.1 (2026-12-08 entry); the plan is
[`tk312-scc-fixpoint-plan-2026-12-08.md`](tk312-scc-fixpoint-plan-2026-12-08.md).

**Golden change, deliberate.** `tests/snapshots/compiled_ruleset/confluence.fga.txt` is a NEW file: Confluence was
refused by the graph before, so it had no compiled-RuleSet golden. Generated with
`ZANZIBAR_UPDATE_SNAPSHOTS=1 ... tests/test_compile_snapshot.py`; `git status` showed exactly one new snapshot file and no
existing golden moved (`Plan.scc` / `CompiledBooleans.sccs` are not serialised).

**Bulk build falls back (open call 1(a) of the plan).** `src/zanzibar/store/build.py::_materialise` takes the incremental
constructor when `compiled.sccs` is non-empty, even with `bulk=True`: `src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill.run`
mirrors one reconcile per key per stratum with no fixpoint and would build a wrong store silently on a recursive schema.
`BuildReport.constructor` says `'incremental'`, so the label stays honest. Cost: `build_index` is slower on exactly the
recursive (Confluence-shaped) stores; an in-memory SCC solve for the bulk path is a later row. The write path is also
O(downstream region) per scheduled SCC key (adds included); TK-316 decides whether a counting refinement is worth it.
> **2026-12-25:** no longer: see the entry of that date.

**`bulk_build` refuses a recursive schema (verifier fix, 2026-12-08).** `src/zanzibar/graphindex/bulk_build.py::bulk_build` raises
`ValueError` when `compiled.sccs` is non-empty, so a direct caller (and `_BulkBackfill.run` through it) cannot build a wrong store
silently; only `_materialise`'s fallback reaches the incremental path. Pinned by
`tests/test_tk312_scc_cascade.py::test_bulk_build_refuses_a_recursive_schema_called_directly`.
> **2026-12-25 (`TK-28`):** no longer: it builds one. See the entry of that date.

**The read-path guard returns False on a revisit (verifier fix, 2026-12-08).** Boolean spec §5 says the evaluator's revisit guard raises
and never returns False. That is the write-side `DeltaProcessor` evaluator and still holds. The read path
`src/zanzibar/graphindex/wildcard.py::WildcardIndex._derived_read_eval` guards a re-entrant question over a DATA cycle with
`_derived_read_active` and returns False: the least-fixpoint reading, equal to the set engine's. The spec carries a dated note.

## 2026-12-06 — `TK-323`: Jira DC archived issues are read-only; the `jira.fga` compiled-RuleSet golden regenerated

**Golden change, deliberate.** `tests/fga_schemas/jira.fga` gained `ticket.archived: [user:*,
anonymous:*]` and `can_edit` became `... but not archived` (build doc JD3: in Jira Data Center an
archived issue is read-only, https://confluence.atlassian.com/adminjiraserver/archiving-an-issue-968669980.html).
`tests/snapshots/compiled_ruleset/jira.fga.txt` was regenerated: the old golden file was deleted,
then `ZANZIBAR_UPDATE_SNAPSHOTS=1 ... -k jira.fga`. The diff (`git diff tests/snapshots/`) is
exactly 3 ADDED lines and nothing removed: 2 `Filter` lines for `ticket.archived` (subject types
`user:*` and `anonymous:*`) and 1 `Rule` line `archived -> can_edit.0`. The `can_edit` `but not
archived` itself is a derived plan, which the golden does not show. Detail:
[`tk323-dc-fixtures-build-2026-12-06.md`](tk323-dc-fixtures-build-2026-12-06.md).

## 2026-11-23 — `TK-304`: the list calls no longer return a userset `check` refuses

**What changed.** A TTU `p from ts` whose tupleset allows a type `T` that declares no `p`
reaches the userset `T:n#p`. Since 0.1.3 (`TK-185`, DEC-16) `check` refuses it as a subject,
but `lookup_reverse` and `expand` still listed it, on both backends (TK-185 residual D03,
`RISK-1`). Now `Store.lookup_reverse`, `Store.expand`, `SetEngine.lookup_reverse` and
`SetEngine.expand` drop every key, marker and exclusion whose `(type, predicate)` the read
refusal rejects, through one predicate (`src/zanzibar/schema/readcheck.py::lists_subject_shape`;
set side `src/zanzibar/setengine/engine.py::SetEngine._declared_members`). Such a userset has
no members (no write can name it), so no user is dropped. `WildcardIndex` read directly stays
lenient (DEC-16 §5) and still lists it. The oracle is unchanged and still calls the userset a
member; the lookup-oracle gate's set-side reference leaves such subjects out
(`tests/test_lookup_oracle.py::_listed`). Design: decision D1 of
`docs/tk304-prune-undeclared-usersets-2026-11-23.md` (PROVISIONAL); pins:
`tests/test_tk304_undeclared_userset_listing.py`.

**What this refutes in earlier entries (their bodies stay as of their dates):** the
`## 2026-11-20` entry's "including what still differs (`lookup_reverse` / `expand` still list
`team:1#viewer`)", and the "Still different" half of the 2026-11-20 blockquote inside
`## 2026-10-17b`. With a store at HEAD, the D03 model's `lookup_reverse("x", "doc:1")` is
`[('doc', '1', 'x')]` (the executed example in
`userdocs/explanation/semantics-vs-openfga.md`, "The difference").

## 2026-11-20 — `TK-185` step 4: a read naming an undeclared type or relation is refused (DEC-16)

**What changed.** The owner decided on 2026-11-01 that a READ naming an undeclared type or
relation is an error. Since 0.1.3, `Store.check` / `lookup` / `lookup_reverse` / `expand` and
`SetEngine.check` / `lookup` / `lookup_reverse` / `expand` / `filter_result` raise
`UndeclaredTypeOrRelation` (a `ValueError`) for an undeclared object type, a relation the
object type does not declare, an undeclared subject type, a subject relation its type does
not declare, and a lookup filter naming any of these; one validator,
`src/zanzibar/schema/readcheck.py`, runs on both backends against the set engine's
`DeclaredRelations` before any answer is computed. A NAME is never checked (`doc:999`,
`user:*` still match nothing). `WildcardIndex` read directly stays lenient (DEC-16 §5).
Design: `docs/decisions/DEC-16-tk-185-step-4-reads-refuse-an-undeclared-type.md`; map:
`docs/tk185-0.1.3-batch-2026-11-20.md` step 4.

**What this refutes in earlier entries (their bodies stay as of their dates):**
- `## 2026-10-17b`: the two kept OpenFGA differences `A14` (an undeclared relation answers
  False) and `D03` (the `ttu_leaf` disjunct answers True for `team:1#viewer`) are closed as
  CHECK differences: both checks are refused, as OpenFGA's `validation_error`, and
  `tests/test_tk138_userset_self_relation.py::REPO_EXCEPTIONS` is now empty (READ first-hand,
  2026-11-20). The inline note in that entry has the detail, including what still differs
  (`lookup_reverse` / `expand` still list `team:1#viewer`).
- `## 2026-08-21b` (`BL-2`): its adjudicated semantics, "DENY -- return `False`/empty, do not
  raise ... keeps reads lenient", now holds for `WildcardIndex` only. On `Store` and
  `SetEngine`, a read of a compiled leaf name such as `viewer.0` is an undeclared relation and
  raises `UndeclaredTypeOrRelation` (RUN by agent E, 2026-11-20:
  `check("user:alice", "viewer.0", "doc:1")` -> "check() names an undeclared relation
  doc#viewer.0: type 'doc' declares no relation 'viewer.0'; did you mean 'viewer'?"). The
  graph's leaf fence that entry added is unchanged and still needed: it guards
  `WildcardIndex`, which `Store` calls only after the refusal (REASONED from DEC-16 §4).

## 2026-10-17b — `TK144`: a userset IS a member of itself, as in OpenFGA (TK138 landing 2)

**What changed.** The rule the `## 2026-10-14 — TK138` entry describes is now applied in all
four corners in one change set: the oracle (`tests/oracle.py::Oracle.check.sat`, one
disjunct), the set engine (`src/zanzibar/setengine/engine.py::SetEngine._check_eval.sat`, its
twin), the graph index, and the Lean models. For a concrete userset subject `s = T:o#r_s`
at a declared node `(T', o', r)`: `member(s) = (s == T':o'#r) or eval(rewrite(r), s)`, the
self term outside the rewrite. `tests/test_tk138_userset_self_relation.py` now pins
AGREEMENT with the literal OpenFGA v1.22.0 tables (models A-E) on every corner, with two
named exceptions (below).
**How the graph index does it** (decisions on the plan doc's 2026-10-17 corrections): no
self edge is materialized (the self tuple stays refused as a cycle). The untainted read
probes from the SEED nodes of the subject's own object, the relations the self tuple would
fan out to through Computed rewrites (`SchemaInfo.self_seeds`, compiled); a seed SHAPE's
`w_any` probe counts only when the entity is witnessed, the twin of the oracle's
`instances`. A userset subject on a DERIVED relation is answered at read time by the plan
evaluated with a reflexive context (challenge C5); the reconcile, the invariants and the
I9 audit read non-reflexively, so the residue and the canonical state are unchanged.
**Lookups (D3a).** ListObjects / ListUsers follow check in OpenFGA, so `lookup` /
`lookup_reverse` / `SetEngine.expand` list implicit usersets; one with no node or interned
id arrives through the new key channel (`implicit_keys` / `implicit_excluded_keys`,
`MemberSet.ipos` / `.ineg`). Every `lookup_reverse(r, T:o)` now includes `T:o#r` itself.
Unlike OpenFGA's Expand (a rewrite TREE, which never shows the self member), the set
engine's `expand` is an evaluated member set and follows check.
**Answers that moved:** the `vx` row flips ALLOW to DENY (a userset in its own
subtrahend), `vy` DENY to ALLOW, and every self-shaped userset query that was False is
True where OpenFGA says so (`CHANGELOG.md` [Unreleased], a 0.1.0 break; `__version__`
stays 0.0.5 until that release).
**Still different from OpenFGA, deliberately (the pin's `REPO_EXCEPTIONS`):** an undeclared
relation answers False here and errors there (lenient reads, `A14`); and a TTU target
undeclared on one of the tupleset's types still answers True through the `ttu_leaf`
from-chain disjunct (sub-decision D4, challenge C3, row `D03`). Unchanged: bare and
`user:*` subjects, userset-star subjects (D1), and the write refusal of the exact self
tuple (both refuse it; this repo as a cycle, OpenFGA as implicit, C6).

> **2026-11-20: `A14` and `D03` CLOSED as check divergences, as of 0.1.3** (`TK-185` step 4,
> decision `DEC-16`; the owner's decision of 2026-11-01 that a read naming an undeclared type
> or relation is an error). `Store` and `SetEngine` reads now raise
> `UndeclaredTypeOrRelation` (a `ValueError`) where OpenFGA answers `validation_error`:
> `A14` (`check doc:1#nosuchrel nosuchrel doc:1`, an undeclared relation) and `D03`
> (`check team:1#viewer x doc:1`, a subject relation `team` does not declare) are both
> refused. The "lenient reads" sentence above is true only as of 2026-10-17. **Still
> different, RUN by agent E 2026-11-20 on the D03 model:** the `ttu_leaf` disjunct is not
> removed, so `lookup_reverse("x", "doc:1")` and `expand("x", "doc:1")` still list
> `('team', '1', 'viewer')`, a key `check` now refuses to take back. Pinned by the executed
> example in `userdocs/explanation/semantics-vs-openfga.md` ("The difference"). The
> `REPO_EXCEPTIONS` pin in `tests/test_tk138_userset_self_relation.py` (still `A14: F`,
> `D03: T` when this note was written) moves with the code change, not with this note.
> `WildcardIndex` read directly stays lenient (DEC-16 §5). The body above is as of
> 2026-10-17.
>
> **Later 2026-11-20:** `REPO_EXCEPTIONS` is now empty (`{}`), with a comment naming both
> rows (READ first-hand by agent E). See `## 2026-11-20` at the top of this file.
**Lean.** The spec is `Spec/SelfRelation.lean::semR` (the disjunct form, D2), with T0a
(`semR_fuel_stable`; C7 settled: the same `fuelBound`), T1 (`setEngine_correctR`), T2b and
the T3/T6 family over the reflexive reads (`GraphIndex/SelfRead.lean::graph_correctR` and
siblings, proved from `graph_correct` through `GraphIndex/SelfBridge.lean::
semR_untainted_userset`), and witnesses (`GraphIndex/SelfWitness.lean`). The base `sem`
and every theorem about it stay: they describe the residue the processor maintains. `zcli`
prints `semR` (spec mode) and `graphModeAnswersR` (graph mode). The model gaps are four,
each harmless on every state the theorems cover, and are recorded in
`formal/CORRESPONDENCE.md` §7.5: the `w_any` seed-shape witness gate (outside
`W4Fragment.wsBare`), leaf seeds, derived `Direct` arms, and the residue staying
non-reflexive. Map: `docs/tk138-userset-self-relation-2026-10-14.md`.
**Gate artifacts moved deliberately (2026-10-17).** The derived-arm multiplicity golden
(`formal/conformance/derived_arm_multiplicity.json`) gained entries for the two new
`GRAPH_FRAGMENT` corpora only; every prior entry was reproduced unchanged before the write.
The two verdict tables in `formal/conformance/test_conformance_fragment.py` gained a
`selfrel_boolean_flip` row each (`directArmsBare`; `storeValid`), and Lean's decider and the
DW-1 mirror probe agree on it.

## 2026-10-17 — `TK147`: an `object_wildcard_shapes` entry must name a declared relation

**What the spec says.** wildcard-materialization-spec §2.1: object-wildcard shapes have no
DSL syntax; "Accept them as a constructor argument", entries are `(object_type, relation)`,
and a star-object tuple is valid only for a declared shape. Nothing says what an entry
naming no declared relation does.
**What the code does since 2026-10-17:** one check,
`src/zanzibar/schema/compiler.py::_validate_object_wildcard_shapes`, refuses with
`ShapeNoLongerAccepted` an entry that is not a `(type, relation)` pair of strings, that names
an undeclared type, or that names an undeclared relation (a compiled leaf such as
`('doc', 'view.0')` included). It runs in `derive_schema_info` (so `parse_openfga_schema`),
in `compile_ruleset` (a hand-built `SchemaInfo`), and in `SetEngine.__init__` (the
`ruleset=` path). A store saved by 0.0.5 with such an entry raises `PersistedSchemaRefused`
on every open, worded as a version break ("saved by zanzibar-index 0.0.5 or earlier").
Not checked: a `RuleSet` built by hand and handed to `SetEngine(ruleset=)`, and
`WildcardIndex(idx, schema_info)`, which has no AST.

**Why.** Through 0.0.5 an undeclared type or relation was ACCEPTED and did nothing on
either backend (no star-object write was admissible for it), so the caller believed a
wildcard was enabled and it was not; the TK137 S8 typo class. A leaf name was refused by
the graph alone (`UnsupportedByGraphIndex`) while a `SetEngine` on its own accepted it and
ran with no graph partner (the retired TK116 witness `owc-names-a-leaf`); both backends now
refuse it, with the other entries' exception class. **Instead:** drop the entry (that
changes no answer) or correct it to a declared `(type, relation)` pair; a 0.0.5 store needs
a new store id. Map: [`docs/tk147-owc-shape-refusal-2026-10-17.md`](tk147-owc-shape-refusal-2026-10-17.md).
Pinned by `tests/test_tk147_owc_shape_refusal.py`.

## 2026-10-14 — `TK138`: a userset is not a member of itself here; in OpenFGA it is, at every node

> **Superseded 2026-10-17 (`TK144`, landing 2).** Adopted in all four corners; the
> divergence this entry records is closed except for the two rows it already named as kept
> (undeclared relations, and the C3 TTU asymmetry). See `## 2026-10-17b — TK144` at the top
> of this file. The body below is as of 2026-10-14.

**Open, pinned, not fixed.** The user's word on the row (2026-10-13d) is "verify against a
real OpenFGA server, then ADOPT". Verification is done (`docs/tk138-userset-self-relation-2026-10-14.md`
§ 1 and challenge C1, OpenFGA v1.22.0 build `a38d5d0`, live server). Adoption is landing 2
of that doc's decision, one atomic change set across the oracle, both backends and the
Lean models, sequenced behind `TK123`, `TK119` and `TK132`. Until it ships, this entry and
`tests/test_tk138_userset_self_relation.py` (a positive divergence pin with literal OpenFGA
answers and the exact set of divergent rows; no xfail) are the record.

**The rule OpenFGA applies.** For a concrete userset subject `s = o#r_s` (not a bare
subject, not a wildcard), at every evaluation node `(o', r)` of a declared relation:
`member(s, o', r) = (s == o'#r) or eval(rewrite(r), s)`. The self term sits OUTSIDE the
rewrite, so a `but not` cannot remove it and it satisfies an `and` arm. Because it fires at
inner nodes, it propagates through computed usersets (`doc:1#viewer` is in
`doc:1#can_view`), boolean bases (`doc:1#viewer` is in `doc:1#nb`, `nb: viewer but not
banned`), TTU targets, and across objects (model C: `group:1#admin` is in `group:1#member`
by the rule, so it is a viewer of every doc that `group:1#member` views). ListObjects and
ListUsers follow Check; Expand does not show the self member. This repo applies none of it:
`check(doc:1#viewer, viewer, doc:1)` is False on every corner.

**The security-relevant direction (`vx`).** With `vx: [user, doc#banned] but not banned`
and a stored `doc:1#banned vx doc:1`, this library ALLOWS `check(doc:1#banned, vx, doc:1)`
and OpenFGA DENIES it (`doc:1#banned` is in the subtrahend `banned` on `doc:1` by the
rule). The opposite flip exists too: `vy: [user, doc#editor] and editor` with a stored
`doc:1#editor vy doc:1` is DENIED here and ALLOWED by OpenFGA. Landing 2 flips both, so it
needs a CHANGELOG entry and a minor version bump, not a patch.

**Where the two already agree, by accident.** A TTU target reached through a STORED parent:
after `folder:1 parent doc:1`, `check(folder:1#viewer, fview, doc:1)` (`fview: viewer from
parent`) is True on both sides, even when the target admits no userset (`fplain`). That is
the 2026-07-13 X4a from-chain disjunct (`tests/oracle.py::Oracle.check.ttu_leaf`, the set
engine's twin, the untainted graph's materialized rewrite edge, the processor's reconcile
step 2a). It applies OpenFGA's rule at that one kind of node only, because the untainted
graph materializes an EDGE for a TTU but only a write-time rule for a computed userset. No
spec section chose it as a design.

**An asymmetry landing 2 keeps (challenge C3, sub-decision D4).** A TTU target may be
undeclared on one of the tupleset's types (ASK-1 requires it on at least one). With
`parent: [folder, team]`, `x: viewer from parent`, `team` declaring no relations and a
stored `team:1 parent doc:1`, this repo answers `check(team:1#viewer, x, doc:1)` True
through the from-chain disjunct; OpenFGA answers `400 validation_error: relation
'team#viewer' not found`. Reads are lenient here by contract. Landing 2's new disjunct is
declared-only, so deleting the from-chain disjunct would flip this live answer; it stays,
and so does this difference.

**Writes.** Both sides refuse the EXACT self tuple `doc:1#viewer viewer doc:1`, for
different reasons: OpenFGA because it is "implicit" (`400 ... cannot write a tuple that is
implicit`), this repo because it closes a cycle (`AdmissionRejected: ... would create a
cycle in the userset membership topology`, first-hand probe 2026-10-14, `SetEngine` and
`ConnectedStore`). The rules part on other same-object cycles: with `viewer: [user,
doc#can_view]` and `can_view: viewer`, `doc:1#can_view viewer doc:1` is refused here the
same way (same probe); whether OpenFGA accepts it is UNVERIFIED.

**Unchanged by the rule, either way:** concrete-user and `user:*` answers (it adds only the
subject `o#r` itself, never its members), and userset-star subjects such as `doc:*#viewer`
(sub-decision D1: excluded; OpenFGA has no userset wildcards).

## 2026-10-14 — `TK137`: the DSL refuses four shapes OpenFGA refuses, and keeps six OpenFGA-DSL extensions on purpose

**What changed.** Both checked parsers (`src/zanzibar/schema/parser.py::parse_schema_ast`, oracle
twin `tests/oracle.py::parse_schema_ast`) now refuse, each with a REFUSED SHAPE block: a
`schema` line naming any version but `1.1` (H1; it was ignored, and this is stricter than
OpenFGA, which also accepts `1.2`); extra words on a `model` / `schema 1.1` / `relations`
line, a trailing comment included (H2; `relations define viewer: [user]` silently dropped
`viewer`); `but not` sharing a level with `or` / `and` / a second `but not` (S7; it bound
loosest, so `a but not b or c` meant `a but not (b or c)`); and a restriction to a type no
`type` line declares (S8, also in the JSON front end; it extends ASK-1). `module`,
`extend type`, `condition` and `[user with c]` were already refused and now say which OpenFGA
feature they are (S9). `set-engine-spec.md` §2.2 and `formal/SEMANTICS.md` §4.1 carry dated
grammar corrections.

**Kept as extensions of OpenFGA's DSL SYNTAX (deliberate, documented in `PYPI_README.md`
"Schema shapes"):** more than one `[...]` block in a definition (`[user] or [doc]`, S5); a
`[...]` block that is not the leftmost operand (`a or [user]`, `a but not [user]`, S6); no
`model` / `schema 1.1` header (H3); a `define` with no `relations` line since its `type` (H4);
a `relations` line before any `type` (X1); a header after a `type` block (X2). S5 and S6 are
legal OpenFGA MODELS in JSON form (`typesystem.go::isUsersetRewriteValid` puts no positional
rule on `this`), the unparser emits them for such JSON, and the AST generators produce them
constantly; refusing them would make the JSON front end refuse valid OpenFGA JSON. H3, H4, X1
and X2 change no meaning. Names OpenFGA's lexer refuses (`self`, `this`, a leading digit,
`@+=`) and `[T#...]` stay accepted as before (`P23`). Map and census: the `TK137`
ACTIVE-PLAN doc (`python scripts/task.py show TK137` names it); sabotage record:
`tests/test_tk137_openfga_dsl_refusals.py`.

**Breaking, with no migration path:** a store persisted under 0.0.4 or earlier whose schema
text uses H1 / H2 / S7 / S8 refuses to open, because opening re-parses the persisted text, and
no public API drops a store id. `openfga_json_to_dsl` output before this change is exposed
(it declared no relation-less type, and rendered `a or b but not c` for a JSON difference over
a union).

## 2026-10-13d — `TK4` adjudicated, outcome (b): the §3.4 "hook" is a design note, and strict ∀⇒∃ is the mode FOR NOW

Settles the open question in the `## 2026-09-10 — TK4` entry below. Decided by the
session under `CLAUDE.md` "Who decides" and agreed by the user in chat, with a caveat
quoted verbatim: *"I just don't want a ruling that we'll be strict only forever, but I
think it's the reasonable choice for now."*

**Outcome (b): reword, do not build.** `docs/specs/wildcard-materialization-spec.md` §3.4
and §10 now carry dated corrections (the original sentences are kept): strict ∀⇒∃ is the
current mode, not a permanent ruling, and the "hook" is the documented recipe — a single
`w_all(S) → w_any(S)` edge per shape for the lenient/vacuous reading — not a code flag.
**Why not (a), the flag.** A flag that only the graph index honours would be unexercised,
unproven config surface, against the current goal (make the assurance surface honest, not
wider). It would also be a divergence switch: the set engine (`src/zanzibar/setengine/`),
the oracle (`tests/oracle.py::Oracle.check._member_of_granted`) and the Lean model
(`Spec/Semantics.lean::memberOfGranted`, `formal/CORRESPONDENCE.md`) all pin strict ∀⇒∃,
so turning it on would make the backends disagree. A real lenient mode is one change to
all of them together, which is the condition the corrections now state. §10 already listed
the mode as a non-goal, "hook only".
**Still true, unchanged:** no lenient code exists. The user-facing behaviour is now stated
in `README.md` and `PYPI_README.md` with a zero-folders example (`alice viewer folder:*`,
`folder:* parent doc:1`, `viewer from parent`: no folder stored means alice cannot view
`doc:1`), probed 2026-10-13d on the oracle, a standalone `SetEngine` and a `ConnectedStore`
(its graph index and its set engine): all False with zero folders, all True once
`folder:f1` exists.

## 2026-10-08 — `TK126`: the graph's I5 exclusivity checks are keyed on `(type, relation)`, not on the relation NAME

**What the spec says.** Boolean spec §3.3 (exclusivity, compile-time third): no plain
Filter admits a derived-public relation and no rewrite Rule lands derived state on one.
For a TTU rewrite rule that means its produced SUBJECT node must not be derived-public. The
spec states the property per derived FAMILY, i.e. per `(type, relation)`.
**What the code did until 2026-10-08:** both checks compared the TTU target's NAME with
the derived relations on EVERY type (`src/zanzibar/schema/compiler.py::_validate_ttu_tuplesets`,
`UnsupportedByGraphIndex`; the exclusivity loop in
`src/zanzibar/schema/boolean.py::compile_boolean_schema`, a bare `ValueError` dumping an
internal `Rule`). So `viewer from parent` with `parent: [folder]` and a plain
`folder#viewer` was refused whenever ANY type had a boolean `viewer` (variants B and C of
the 0.0.2 install trial, `docs/pypi-trial-0.0.2-2026-10-07.md` sec 1 B1), and
`define viewer: ([user] or viewer from parent) but not banned` (variant D) crashed BOTH
backends, because `SetEngine.__init__` compiles the graph `RuleSet` and lets a bare
`ValueError` surface. The set engine and OpenFGA serve all three. [2026-10-13: OpenFGA
has announced that models recursing through `and` / `but not`, as variant D does, will
fail to build once its weighted-graph fallback is removed, date not yet set
(https://openfga.dev/blog/weighted-graph-upcoming-changes).]
**What the code does since 2026-10-08:** a TTU rule's produced subject type is the stored
tupleset tuple's type, which admission pins to the tupleset's restriction types; both
checks now ask whether `(t, target)` is derived for such a `t`. The compiler check reads
`_member_types`; the exclusivity guard reads the types off the emitted Filters (unioned
with `_member_types`), so it is not a mirror of the function RC1 got wrong. When no type
can be pinned (an undeclared tupleset on a hand-built AST, a relation fed by a Rule) both
keep the old NAME test. From a checked parse neither can fire any more (`compute_taint`
taints every relation whose TTU reaches a derived target), so both are pinned on hand-built
inputs, with sabotage: `tests/test_tk126_ttu_target_name_collision.py`. The guard's message
is now prose, not a `Rule` dump.

**Why.** `CLAUDE.md` "Who decides": the graph refusing what the set engine serves is a
gap to close, and the name key guarded nothing the `(type, relation)` key does not. The
scout and the decision: `docs/tk126-ttu-target-boolean-name-2026-10-07.md` (design (a)).
Evidence the graph matches the oracle on B, C, D and five neighbours (`D_nested`,
`B_star`, `C_cross`, the retired TK116 witness, and the Lean probe `SlXt`): ParityEngine
4-way with paranoia, `ConnectedStore` sync and async, `build_index` bulk and incremental,
`rebuild_index`, and the lookup surfaces, all in the module above.
**What it costs in proof scope.** B and C are served but outside `W4Fragment` (field
`term`: Lean's `NoTtuTarget` is still name-keyed); D was already outside
(`computedOrDirect`). The Lean leaf-allocation model's `.ttu` purity test
(`GraphIndex/Leaf.lean::isPure` via `derivedAnywhere`) now differs from Python's on these
shapes; that gap is recorded in `formal/CORRESPONDENCE.md` §7.1 (`TK126` entry) and is dead
inside `W4Fragment`. Pins moved: `formal/conformance/w4_scope_probes.py::PYTHON_OUTCOME`
(`term.NoTtuTarget/mixed-member-types` RAISED -> ADMITTED) and the TK116 witness
`ttu-target-name-is-derived-elsewhere` (retired; its raise site is `UNREACHABLE`).
Still refused, for a different reason: a tupleset that admits the boolean relation's OWN
type (`parent: [folder, doc]`), a derived dependency cycle (`CyclicDerivedDependency`,
boolean spec §1.9).

## 2026-10-04c — `TK117` (c): the ParityEngine grid always asks the queries at the written object

**What the spec says.** Boolean spec sec 8.4: per op, *"assert check-parity over the
delta-affected pairs UNION a sampled grid"*. The 2026-07-07 entry, item 2, described the
implementation as *"full-grid check vs the oracle"* and, in the same entry, *"deterministically
sampled above a cap"*. Both were true, of grids of different sizes. Above `grid_cap` the
sample had no floor, so the delta-affected half was missing.
**What the code does since 2026-10-04c:** `tests/parity.py::ParityEngine._grid` appends
`ParityEngine._write_local_floor` after the cap. The floor holds the op's own tuple, plus
every grid subject x every target relation at the written object, minus what the sample
already holds. It is rng-free and applies to adds and removes alike. Below the cap it adds
nothing, except at an object-wildcard write. It approximates "delta-affected pairs" by the
written object. Effects on OTHER objects (a TTU child, an object naming the written userset)
stay sampled.

**Why.** P10 re-run witness 9 (2026-09-28): a lie on the last write's own check escaped at
cap 600 on 8 of 20 seeds. The exact delta set needs the oracle over the whole pool twice per
op, which is the cost the cap exists to avoid. Map, sweep and the stated limit:
[`docs/tk117-write-local-floor-2026-10-04.md`](tk117-write-local-floor-2026-10-04.md).
Pinned by `tests/test_tk117_write_local_floor.py`. Each claim has a control that stubs the
floor out and must show the same lie escaping.

## 2026-10-03e — `P23`: a declared name must be writable, and the two parsers refuse the same schemas

**What the spec says.** Identifiers are validated on WRITES (`[A-Za-z0-9_./@+=-]`, 1-256
chars). Nothing is said about declared names beyond the `.` leaf lock (boolean spec sec 3.2).
**What the code does since 2026-10-03e:** `parse_schema_ast` and `parse_openfga_json` refuse a
declared TYPE or RELATION name outside that charset (`src/zanzibar/schema/parser.py::_validate_declared_name`).
The oracle's parser refuses the same thing independently
(`tests/oracle.py::_validate_declared_name`). It also gained twins of six refusals production
already had: an unrecognised line, a malformed `type` line, a duplicate type, a duplicate
relation (`TK105`), `.` in a declared name, and an empty restriction entry or list (`TK109`).
It now picks the line head by whitespace, so `define<TAB>viewer` counts as a define.

**Why.** This closes the 2026-09-06 entry's "deliberately EMPTY-only" remainder. A name like
`*` could be declared but never written. Through `define *: viewer but not blocked`,
`ConnectedStore` accepted the schema and then refused a VALID write on `viewer`
(`AdmissionRejected invalid relation '*'`; PROBED 2026-10-03e). The oracle accepting shapes
production refuses meant it could not referee them. **Instead:** name it inside the charset.
`[group#...]` stays legal in both parsers and means `[group]`. Map and census:
[`docs/p23-parser-refusal-parity-2026-10-03.md`](p23-parser-refusal-parity-2026-10-03.md).
Pinned by `tests/test_p23_parser_refusal_parity.py`, which includes a seeded differential fuzz
asserting both parsers give the same verdict and keys.

## 2026-10-03b — `TK113`: `WildcardIndex.remove_node` refuses any node a write-time rewrite straddles

**What the spec says.** `remove_node` removes a node and all its edges (wildcard spec,
`remove_tuple` section). **What the code does since 2026-10-03b:** it REFUSES, with
`AdmissionRejected`, any node whose `(type, predicate)` is in
`SchemaInfo.unremovable_node_shapes`. That set holds every rewrite source and target, every
TTU tupleset subject and TTU-produced subject, and every derived/leaf family. It is filled
by `src/zanzibar/schema/compiler.py::_node_removal_fence`, on every schema, boolean or not.

**Why.** `RuleSet.apply` stores a COPY of a tuple on another node for every Computed/TTU
rewrite. Deleting one end left the graph diverged from the oracle and the set engine, and the
invariants could not see it. PROBED on the PURE schema `viewer: editor`: removing
`doc:x#editor` left three users as viewers. Removing a rewrite target made later
legitimate removes refuse. A cascading `remove_node` would need the tuple store, which the
index layer does not import. **Instead:** remove the node's incident tuples through the write
path. Map, census and sweep: [`docs/tk113-remove-node-fence-2026-10-03.md`](tk113-remove-node-fence-2026-10-03.md).
Pinned by `tests/test_tk113_remove_node_fence.py`.

## 2026-09-27b — `P12`: the 2026-08-09 sibling's severity sign, MEASURED — fail-OPEN under a negated consumer

**Closes the prediction the `## 2026-08-10` entry fenced off** (§"Severity: FAIL-OPEN,
correcting the original filing", ⚠ "NOT claimed"). Its completion criterion was *"either
this entry gains a measured severity for the 2026-08-09 sibling, or that sibling's 'fails
closed' wording is corrected in place"*; this entry is the measurement, and dated
blockquotes in both older entries point here (bodies untouched). Full record:
[`p12-severity-sign-revert-probe-2026-09-27.md`](p12-severity-sign-revert-probe-2026-09-27.md).

**The sign (MEASURED on the literal pre-fix tree, `33242de^`).** The OWC x star-parent x TTU
defect (the graph under-reporting when `folder:f1` exists but no `(folder, viewer)` node is
interned) is **fail-CLOSED under a positive consumer and fail-OPEN — an authorization
over-grant — under a negated one**, exactly as the severity-sign rule
(`docs/sabotage-procedure.md`, "Probe BOTH signs") predicted:

```
check(user:u1, access, doc:d1)   oracle=False  graph=True     schema: owc_star_ttu.fga +
                                                               define access: [user] but not viewer
tuples: (user:u9 editor folder:f1) (user:u1 viewer folder:*) (folder:* parent doc:d1)
        (user:u1 access doc:d1)

every subset of an 8-tuple pool, pre-fix tree, full check grid:
  case=B   states=256 queries=3072  access fail-OPEN 12   viewer fail-CLOSED 24
  case=D   states=256 queries=3072  access fail-OPEN  6   viewer fail-CLOSED 24
  case=E   states=256 queries=3840  access fail-OPEN  6   viewer fail-CLOSED 24  blocked fail-CLOSED 12
```

Three negated consumers, three mechanisms (a Computed arm, a TTU arm, a userset subject);
every OPEN cell is on a negated relation, every CLOSED cell on a positive one, zero
admission refusals. **So the 2026-08-09 entry's "it fails closed, so it is not a security
fail-open" is true only of the consumer it probed.**

**The probe the 2026-08-10 entry prescribed cannot be run as written.** A negated TTU
directly over the shape (`define access: [user] but not viewer from parent` on `doc`) is a
graph compile refusal on the pre-fix tree and today alike — blind-audit D4,
`src/zanzibar/schema/compiler.py::_reject_object_wildcard_scope`: *"object-wildcard shape (folder,
viewer) is the TTU target of derived relation doc#access"*. The consumers above read the
defective relation one hop downstream instead. Also: the fix hashes the older entries cite
(`c042056`, `ed46e54`) are not in `master`'s history; their byte-identical twins are
`33242de` and `7cd12b5` (RC2's fix is `0838bcf`).

**Kept permanently without shipping bad code.** `tests/test_p12_severity_sign.py` simulates
the pre-fix graph by no-op'ing `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_entity_middles`
on a paranoia-OFF store. That simulation on `d4ea804` reproduced the literal revert's
counts exactly for all three consumers (B: `divergences=36`, OPEN 12, CLOSED 24; D: 30;
E: 42; unsabotaged: 0), which is what makes the pin honest. It pins the sign for all three consumers, a live-code control, a
healing control, and a refusal pin for the unrunnable consumer; mutation sweep `M0`–`M6` in
its docstring.

**A detector gap found on the way (MEASURED).** Under the same simulated regression,
`ZANZIBAR_PARANOIA=residue` — the level `CLAUDE.md` recommends for production — does **not**
fire: the negated answer is the same silent `oracle=False graph=True`. Only `full` and
`fixpoint` abort (`I14: entity folder:f1 exists but its crossing middle folder:f1#viewer
... is missing`), because I14 lives in `check_invariants`. Not a live bug — the shipped code
maintains the middles — but a regression of the 2026-08-09 fix would be caught by the test
suite and missed in production. Pinned by
`test_which_paranoia_level_catches_the_simulated_revert`.

**RC1 / RC2, for completeness** (both signs were already measured 2026-08-10; these are grid
counts on their own pre-fix trees, both shapes are parse refusals since `TK106`):
`7cd12b5^` RC1 — `access` fail-OPEN 6, `inherited` fail-CLOSED 12 of 512 queries;
`0838bcf^` RC2 — `access` fail-OPEN 8, `inherited` fail-CLOSED 16 of 1024.

---

## 2026-09-27 — `TK108`: a `from`-tupleset may not restrict to a userset

**User adjudication, not a spec divergence found by a session.** Asked whether the graph
index could handle `parent: [folder#member]` as a tupleset, the user decided: *"Okay then
let's refuse the shape. Just to be sure, try the other shape to accomplish the same thing
and then document it somewhere."* OpenFGA refuses it too (tupleset relations must be
directly assignable types).

**Why.** `from` takes a stored parent's type and name and never reads its predicate
(`tests/oracle.py::Oracle.check`'s `ttu_leaf`; `src/zanzibar/setengine/engine.py::SetEngine.check`'s
`ttu_leaf` discards it as `_pp`). So a stored `folder:f1#member` meant just `folder:f1`,
and the `#member` was silently dropped. The graph refused the schema at compile time
(`src/zanzibar/schema/compiler.py::_validate_ttu_tuplesets`, `UnsupportedByGraphIndex`) while the set
engine degraded past the refusal and answered: the backends disagreed about whether the
schema existed. The graph could have been taught the same drop-the-predicate reading, but
that reading is exactly `[folder]`, so it would have added no expressible schema.

**Now it is a parse-time rule of the whole system**
(`src/zanzibar/schema/parser.py::_validate_tuplesets_direct`, oracle twin
`tests/oracle.py::_validate_tuplesets_direct`), wildcard usersets `[folder:*#member]`
included. Bare wildcards `[folder:*]` stay legal (`ASK-2`).

**The rewrite**, probed to give every refused schema's old answers (0 of 135 differ, with a
control that does differ) and pinned 4-way in
`tests/test_tk108_userset_tupleset_rewrite.py`:

```
define parent: [folder#member]            ->  define parent: [folder]
define viewer: viewer from parent              define parent_member: member from parent
                                               define viewer: viewer from parent
```

Store the link bare (`doc:d1#parent@folder:f1`). `parent_member` is what a check on the old
`parent` meant (members of the parent's `member`); `viewer from parent` is unchanged.
`[folder:*#member]` becomes `[folder:*]` the same way. A tupleset mixing both,
`[folder, folder#member]`, splits into `parent: [folder]` and
`parent_via_member: [folder]`, with `parent_member: member from parent_via_member` and each
`x from parent` extended by `or x from parent_via_member`.

Detail and measurements:
[`tk108-userset-tuplesets-2026-09-27.md`](tk108-userset-tuplesets-2026-09-27.md).

## 2026-09-26b — `TK106`: a `from`-tupleset must be direct-only; boolean and computed tuplesets are refused

**User adjudication, not a spec divergence found by a session.** The user decided: *"Okay
yes let's close block this shape then"*: refuse a boolean tupleset, as OpenFGA does ("the
relation is referenced in at least one tupleset and thus must be a direct relation").

**Why.** `from` walks the STORED tuples of its tupleset, never its computed membership. So
any non-direct arm on a tupleset was silently IGNORED by every `from` that used it, on
every backend alike. PROBED 2026-09-26 on ParityEngine: with `parent: [folder] but not
blockedp`, `check(f1 parent d1)` was False, yet `alice view d1` via f1 was True.

**Before this, the backends disagreed about refusing the shape:**
- the graph refused the UNTAINTED computed form at compile time
  (`_validate_ttu_tuplesets`, `UnsupportedByGraphIndex`);
- the set engine degraded past that refusal and answered;
- nothing refused the TAINTED (boolean) form.

**Now it is a parse-time rule of the whole system**, tainted or not
(`src/zanzibar/schema/parser.py::_validate_tuplesets_direct`, oracle twin
`tests/oracle.py::_validate_tuplesets_direct`). Only Directs, or a union of Directs, may
be a tupleset, wildcard restrictions included. `GraphAdmission.ttuDirect` goes MIXED ->
LOUD. The behaviour-preserving rewrite for every refused schema is
`parent_link: [<every type parent names>]`, used by the `from`. It is pinned to give the
old answers in `tests/test_tupleset_must_be_direct.py`.

**Golden and fixture changes, deliberate:**
- `tests/fga_schemas/tupleset_shapes.fga` is RETIRED with its snapshot golden: every
  relation in it was a refused shape.
- `tests/fga_schemas/demorgans_law_1.fga` is TRIMMED to its legal
  `_all_attrs` / `labels` / `non_labels` core. Its `from` chain over boolean tuplesets
  had always evaluated CONSTANTLY EMPTY.
- The `demorgans_law_1` golden was regenerated: the old golden file was deleted, then
  `ZANZIBAR_UPDATE_SNAPSHOTS=1`. The new golden is exactly the old one restricted to the
  three kept relations.

The RC1 regression pin (a type reaching a tupleset only through `but not`) now pins a
REFUSAL, because the shape cannot be written. RC2's star-parent fix and the 2026-08-21
userset-bridge release-leak fix are still live, and their pins moved to legal schemas and
were re-sabotaged.

Detail, measurements and sabotage:
[`tk106-boolean-tuplesets-2026-09-26.md`](tk106-boolean-tuplesets-2026-09-26.md).

## 2026-09-26 — `ASK-1`: schemas must be self-consistent; dangling references and reference cycles are refused

**User adjudication, not a spec divergence found by a session.** The user decided: *"I
think we can strictly expect schemas to be self consistent"*, then *"refuse both"*.
Until now both parsers ACCEPTED two kinds of schema, and both backends and the oracle
answered them the same way:

- a dangling reference was treated as constantly empty;
- a cycle of computed references was answered by a fixpoint.

Neither kind was inside any headline theorem's premise (`GraphAdmission.matchDecl`,
`GraphAdmission.ranked`). Both are now refused at parse time
(`src/zanzibar/schema/parser.py::_validate_ast_consistency`, oracle twin
`tests/oracle.py::_validate_consistency`), as OpenFGA refuses them (`ErrRelationUndefined`,
`ErrCycle`).

Golden change, deliberate: `tests/fga_schemas/tupleset_shapes.fga` lost its
`via_undeclared: viewer from ghost_parent` arm, and its compiled-RuleSet snapshot was
regenerated with `ZANZIBAR_UPDATE_SNAPSHOTS=1`. The diff is exactly one deleted line, the
`relation='ghost_parent'` rewrite rule. Rules, what is deliberately not refused, and the
pins: [`ask1-schema-self-consistency-2026-09-26.md`](ask1-schema-self-consistency-2026-09-26.md).

## 2026-09-17 — `TK70`: the ZT-P5 star self-edge rule held only at LENGTH 1, and the graph detonated on the next innocent write

The 2026-07-26 ZT-P5 entry below states the rule this one completes, and states it
correctly: on a shape bridged **in** and **out**, an edge `w_any(T,p) -> w_all(T,p)` is a
cycle *by construction*, because the bridges are **schematic, not data** — every present
**and future** concrete of that shape gets both — so admitting the edge *"does not avoid
the cycle, it defers it onto the next innocent write, which is then permanently rejected
(the 'detonation': the graph locks itself out of a grant the set engine and the oracle
both allow)"*. `WildcardIndex::_reject_star_self_edge` implemented that argument for the
case where the offending configuration arrives as **one routed edge**. Nothing in the
argument depends on the length, and the same configuration assembled from three separately
innocuous edges was admitted.

Measured (`formal/probes/tk70_latent_cycle_sweep_2026-09-17.py`, the tracked pre/post
instrument; map `docs/tk70-detonation-2026-09-17.md`). On the reg11 / `owc_star_ttu`
class, whose one crossable shape is `('folder','viewer')`:

    folder:*#viewer@any  ->  doc:d1#viewer      [folder:* parent doc:d1, via the TTU rewrite]
    doc:d1#viewer        ->  group:g#member     [doc:d1#viewer member group:g]
    group:g#member       ->  folder:*#viewer@all [group:g#member viewer folder:*]

Each was accepted alone. The next ordinary grant naming any folder — `user:u1 editor
folder:f1`, no wildcard, no userset, not the crossable relation — was then **permanently
refused**, because minting `folder:f1`'s I14 crossing middle emits the out-bridge that
closes the loop (`wildcard.py:279`, `AdmissionRejected: subject_id=2 is reachable from
object_id=9`). Through `ConnectedStore` that write is admission-validated by the set
engine, lands in the permanent log, and wedges `catch_up` on every later call
(`cursor=0 lag=4`, the whole index frozen; PROBED under `TK69` 2026-09-16).

Across all 720 orderings of six writes on the class: **80 of 4320 write decisions
diverged** between the backends, on `A` *and* on `E = user:u2 viewer folder:f1`, and
**156 store states held the latent cycle**.

**FIXED, in both backends, as one rule.** `WildcardIndex::_reject_latent_star_cycle`
refuses any routed edge that would complete a path `w_any(T,p) --> w_all(T,p)` on a
crossable shape — the length-n form of the rule above, placed beside it and before any
mutation. `SetEngine::_flow_reaches`'s I14 crossing hop, added 2026-09-16 gated on
`_any_entity_of_type(t)`, is now **schematic and ungated**, like the doubly-bridged ghost
hop three lines above it; `_any_entity_of_type` went with its last caller.

> ⚠ **This retracts a "must not be dropped" written the day before.** The 2026-09-16 hop's
> comment said the entity gate *was* the rule, because with no entity of type `T` the graph
> minted no middle and accepted the same write — so an ungated hop over-rejected **relative
> to the graph**. That premise was the defect, not a property worth matching. The gate was
> reading data about a rule that is about the schema. Post-fix, all 720 orderings agree on
> every write decision and admit **zero** latent cycles.

**The refusal MOVED; it did not spread.** Unanimous refusals rise 824 → 840, which reads
like a widened gate and is the opposite: the ordinary grants `A` and `E` go from refused-by-
the-graph-in-40-orderings-each to refused in **zero**, and the growth is entirely in the
three writes that form the path, because the refusal now lands on whichever of them arrives
last instead of being deferred onto a later victim. The over-reject control — all 120
orderings of the same corpus with the cycle-forming write removed — is **0 refusals before
and after**, which is what says none of the movement reached a write outside the cycle.
That control was built and run *before* the fix, per the `TK70` row's trap.

Pins: `tests/test_reg_tk69_entity_crossing.py` (4 tests → 32). Two were flipped on purpose.
`test_family2_detonation_is_still_open` pinned the divergence **positively** (never an
xfail) so that closing it would force a deliberate edit — this is that edit. And
`test_ctrl_no_entity_means_no_refusal`'s `[B,C,D]` arm asserted that the cycle-closing write
is accepted when no entity exists, which *is* the latent admission being removed; it is
restated over five corpora that contain no cycle-forming write at all, which is what the
over-reject control was always for. The seven-mutation sweep (with an `M0` attribution
control) is in the module docstring.

## 2026-09-16 — `TK69`: the set engine could not see the I14 crossing middle, and ACCEPTED a cycle-closing write the graph REFUSED

`docs/specs/set-engine-spec.md` §1 item 5 (*"Write-validity parity with the graph
backend … Reject them here too, with equivalent errors, so the 4-way matrix compares
identical stores"*, under a decisions-made heading) was UNIMPLEMENTED for the wildcard
crossing, and §6.2's prescribed mechanic (a DFS over the stored membership topology
treating star sentinels as connecting to their shape's population) stopped short of it.
On a CROSSABLE shape `(T, p)` — bridged in AND out — the graph index mints the crossing
middle `(T, x, p)` with both bridges for every live ENTITY of type `T`
(`src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_entity_middles`, invariant I14), because
`src/zanzibar/schema/rules.py::SchemaInfo.crossable_shapes` fixes the wildcard-materialization
spec §3.4 existential as ENTITY-wise. The set engine's flow graph, by contrast, holds a
node only once an edge is incident on it (`src/zanzibar/setengine/engine.py::SetEngine._shape_node_ref`,
"Added on the first incident edge"), so `::_flow_reaches`'s w_all OUT-bridge branch could
step only to concretes some edge already touched. An entity mentioned by an unrelated
relation was invisible, and with it the whole `w_all -> middle -> w_any` crossing.

Measured (`formal/probes/tk69_admission_parity_2026-09-16.py`, tracked, pre/post):
on the four-write witness in order A,B,C,D the graph refused the cycle-closing write and
both `SetOps` backends accepted it — `graph=False set:py=True set:roaring=True`. The
consequence in the COMPOSED system is not cosmetic: admission there is the SET ENGINE
alone (`src/zanzibar/connectedstore/source.py::TupleSource.add` validates via
`_engine._add_tuple_direct`), so the row reaches the permanent log and the graph's refusal
surfaces later inside the apply step, which is contractually forbidden to refuse anything
(`src/zanzibar/connectedstore/apply.py` promotes any `ValueError` — and `AdmissionRejected` subclasses
it deliberately — into `InvariantViolation` with a corruption message). On the async
schedule that wedges the cursor DURABLY: reopening the store re-reads the same lag and
`catch_up` fails identically, and with the default `batch=None` the batch is atomic so the
cursor never advances past 0 at all — the entire index stays empty and unrelated valid
grants read `False` forever.

FIXED by adding the crossing middle VIRTUALLY, in the same style as the bridges around it:
`SetEngine._flow_reaches` now steps `w_all(T,p) -> w_any(T,p)` on a crossable shape when an
entity of type `T` exists, with existence stated by `::_any_entity_of_type` — the
existential twin of `::_instances_of_type`, deliberately off the same set (any predicate,
name not the star sentinel), because `interner.ids_of_type` holds only `pred == '...'`
concretes and would miss an entity mentioned solely as a userset. The ENTITY GATE is the
rule, not an optimisation: with no entity of type `T` the graph mints no middle and accepts
the same write, so an ungated hop over-rejects. Pinned by
`tests/test_reg_tk69_entity_crossing.py`, whose CTRL case is exactly that over-reject
control and whose docstring carries both sabotages (remove the hop -> F1 red, CTRL green;
drop the gate -> CTRL red, F1 green).

Blast radius, measured 2026-09-16: NO `formal/conformance/` schema has a non-empty
`crossable_shapes` (all shapes censused, including `object_wildcard`, which declares an
object wildcard but is not bridged in), so that whole leg is inert to the change; the
`tests/` suite passes unchanged.

NOT FIXED here, and it is a SEPARATE divergence family found while fixing this one: the
same four writes in order B,C,D,A leave the graph ACCEPTING the cycle-closing write (no
`folder` entity exists yet) and then REFUSING the ordinary grant `user:u1 editor
folder:f1` — a write naming no wildcard, no userset and not the crossable relation. That
is the DETONATION `src/zanzibar/graphindex/wildcard.py::WildcardIndex._reject_star_self_edge` was written
to prevent, and its docstring is explicit that it is the graph locking itself out of a
grant the set engine and the oracle both allow. Its fix therefore belongs on the GRAPH
side — refuse the latent-cycle write early, as that method already does for the same-shape
`w_any -> w_all` routed edge it does cover — and NOT by teaching the set engine to
detonate too. Pinned positively (never an xfail) as
`tests/test_reg_tk69_entity_crossing.py::test_family2_detonation_is_still_open`, which
also fires if the detonation is ever propagated into the set engine.

ALSO REFUTED here, first-hand: the `TK69` row's instruction to couple the fix to audit
item 4d (*"`test_conformance_enum.py` has no non-vacuity floor, so an admission
OVER-REJECT stays green"*) is wrong in the part that matters. The gap is real — that
module asserts no surviving-store floor — but its `_tuple_space` emits `"*"` only as a
SUBJECT name and draws every object name from `_POOL`, so it cannot enumerate an
object-wildcard write at all and therefore cannot reach a `TK69`-class store however the
fix goes. A floor there would have been an assurance step advertised against a case it
cannot see. The over-reject guard that does bite is the CTRL pin above, which is a direct
witness.

## 2026-09-10 — `TK4`: §3.4 mandates a lenient-mode hook as a *per-shape config flag*; no such flag exists, and the adjudication is still a human call

Recorded as a divergence, not a decision. `docs/specs/wildcard-materialization-spec.md`
§3.4 (*Strict ∀⇒∃, pinned*) ends: *"Leave a documented hook (a per-shape config flag that
would add a single `w_all(S) → w_any(S)` edge for the lenient/vacuous reading) but do not
implement it."* That sentence names an artifact. **No such flag exists** — a sweep of the
backends for a `per-shape` / lenient / vacuous config surface returns only unrelated prose
(`src/zanzibar/schema/` on silent drops, `:1203` on vacuous tuplesets, and
`src/zanzibar/graphindex/wildcard.py:641` on *read* leniency, which is a different thing entirely).

**Why this is interpretive rather than a bug.** The same spec's §10 lists *"Lenient/vacuous
∀⇒∃ mode (hook only)"* under **Non-goals (do not build)**, with no condition attached — so
the mandate may already be discharged by the spec text itself, a *hook* being documentation
of where the edge would go rather than a code affordance. Two live sentences read it that
way without settling it: `docs/architecture/theory.md:82-83` ("A single lenient edge would
be the vacuous-truth mode; documented hook, not built") describes the **edge**, not the
flag, and predates the finding; and `docs/architecture/decision-log.md`'s "Non-goals
(documented hooks only)" list is inherited verbatim from `docs/specs/graph-boolean-ivm-spec.md`
(the BOOLEAN spec), so it does not speak to wildcard §3.4 at all. The ⚠ bullet immediately
above that list declines the question on purpose.

**Still open, and it is a human call** — either (a) add the flag, or (b) reword §3.4 so it
stops mandating an artifact. `CLAUDE.md`'s "where a spec and the code disagree on a name,
the code wins" settles naming, not existence. ⚠ Whichever way it goes, do **not** implement
the lenient reading: §3.4 pins strict ∀⇒∃ as the default and only mode, and the oracle and
both backends agree on it. Only the HOOK is at issue. Live status:
`python scripts/task.py show TK4`.

## 2026-09-10 — `TK35`: §2.3's "unnecessary bridges are harmless" is harmless *to answers*, not to state

`docs/specs/wildcard-materialization-spec.md` §2.3 closes with *"a few unnecessary
O(1)-degree bridge edges are harmless, a missed bridge is a correctness bug."* Both halves
of that trade have since been tested by real bugs, and they landed on opposite sides.
Recorded here rather than in the spec, which is held frozen at landing (`docs/README.md` §3
flags `docs/specs/` as the hand-held half of that rule).

The **missed-bridge** half is confirmed at answer level: the `## 2026-08-09` entry below
roots its under-report in `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_bridges` never
interning a crossing middle, making `check` a false negative against the oracle. The
**unnecessary-bridge** half is weaker than "harmless": `BL-1`, the released-userset bridge
leak (`## 2026-08-20b`, fixed `## 2026-08-21`), left a bridge alive past its endpoint's
release. It was measured **STATE-ONLY** and explicitly *not* an authorization fail-open — no
over- or under-grant on any read surface — yet it meant unbounded node/edge growth under
add/remove churn, and it poisoned rebuild-parity and permutation comparisons on any store
that had churned.

So read §2.3 as *harmless to answers, not to state*. The same unqualified sentence is
mirrored at `src/zanzibar/schema/rules.py::SchemaInfo` and needs the same reading. Any
bridge-elision proposal must clear the §7 lifecycle as well as the §2.3 creation rule.

## 2026-09-10 — `TK36`: a symbolic-delta expansion layer would deliberately breach the read-path enumeration rule

`docs/specs/wildcard-materialization-spec.md` §6 ends on a `PermissionDelta`s bullet noting
symbolic-wildcard-delta expansion as a future layer, and §10 lists *"Delta
post-processing/expansion of symbolic wildcard deltas"* under **Non-goals (do not build)**
with no condition attached. Recorded here rather than in the spec, per the freeze rule above.

The tension worth naming is with the bullet immediately above it, which makes *"Never
enumerate a marker into concretes"* a read-path invariant — expansion is exactly that
enumeration, done on purpose. The read side has since acquired a second, independent reason
to refuse it: `src/zanzibar/graphindex/wildcard.py::WildcardIndex.lookup_reverse` fences leaf families
because a leaf family is storage-internal and enumerating one hands out a whole operand set.
Whoever builds expansion must say why neither reason binds to deltas, and keep the
enumeration confined to that one place — otherwise the next reader copies it back onto a
read path.

## 2026-09-06 — `TK55`: an empty declared relation name was accepted by both parsers and diverged the backends

`define : [user]` parsed (both `src/zanzibar/schema/parser.py::parse_schema_ast` and
`tests/oracle.py::parse_schema_ast`) and compiled to a `Filter` on relation `''`. A
direct write on `''` was refused by both backends (the write-path charset,
`validate_write_identifiers`), but a COMPUTED reference (`define : viewer`) was
reachable through a valid write on `viewer`: untainted, the graph accepted the write
and answered `check=False` where the oracle and both set engines answered `True` (a
silent 3-way check divergence; `ParityEngine` raised `check parity broken`); boolean,
the graph refused the write in `DeltaProcessor._write_derived` while both set engines
accepted it (`ParityEngine` raised `accept/reject disagreement`). Both parsers now
refuse the empty name at parse time (message `type 'doc': a declared relation name may
not be empty (...)`, the same literal in `src/zanzibar/schema/` and `tests/oracle.py`,
deliberately NOT shared — the oracle's independence contract), pinned by
`tests/test_reg_empty_relation_name.py` (15 tests collected 2026-09-06; the pre-fix
probe output and both single-parser sabotages are in its module docstring). This is
also what turns `FullScope.lean::GraphAdmission.keysNonempty` from an assumption into a
Python-enforced scope claim (`formal/CORRESPONDENCE.md`, the `GraphAdmission` row).
Deliberately EMPTY-only: the same set-accepts / graph-refuses asymmetry still exists for
every other out-of-charset declared name (`*`, inner whitespace, `#`, non-ASCII, >256
chars, control chars) — those are caught by `ParityEngine` as an accept/reject
disagreement, not as a silent check divergence — and the oracle's parser has no `'.'`
lock on DECLARED names (its only `'.'` check is on userset-restriction predicates, so
`define ...: viewer` and `define a.b: [user]` are accepted there while production
refuses both; probed 2026-09-06). Both are filed as notes, not fixed here.

## 2026-08-21b — the graph index GRANTS a query for a minted LEAF PREDICATE name, bypassing the boolean guard

Board row `BL-2`, filed and fixed the same session. Found while scouting `P3` (leg 7), by a
Lean probe that was asking a different question — see `formal/history/PROOF_STATUS.md`
`## 2026-08-21b` for the formal half. **This entry is the Python half, and it is a live
divergence in the shipped system, not a modelling artifact.**

**The observed divergence.** Schema `viewer: editor but not banned`; one tuple written,
`user:alice editor doc:d1`; the query grid is the same three names on every backend:

```
check(user:alice, 'viewer',   doc:d1):  graph=True   set:py=True   set:roaring=True   oracle=True
check(user:alice, 'viewer.0', doc:d1):  graph=True   set:py=False  set:roaring=False  oracle=False
check(user:alice, 'foo.bar',  doc:d1):  graph=False  set:py=False  set:roaring=False  oracle=False
```

`viewer.0` is the compiled positive leaf of `viewer` (minted at
`src/zanzibar/schema/boolean.py::_build_plan_tree`, `leaf = f'{relation}.{counter[0]}'`; this schema
mints `viewer.0` for `editor` and `viewer.1` for the `banned` subtrahend). So a caller
querying the leaf name reads the **positive operand with the `but not banned` subtraction
never applied** — the boolean guard is bypassed by naming its own leaf.

**Mechanism.** `src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` routes derived reads by testing
`(o_type, relation) in self.schema_info.derived_families`. A *leaf* family is not a *derived*
family, so a leaf-name query falls through to the ordinary edge probe — and the delta
processor has materialized a real node for it (`('doc', 'viewer.0', 'd1')` is present in the
store). `foo.bar` returns False through the same code path purely because no node exists;
nothing on the read path rejects a dotted relation name.

**The write side already fenced this, which is what makes it a one-sided hole.** Both
`src/zanzibar/schema/rules.py::RuleSet.apply` and `src/zanzibar/setengine/engine.py::SetEngine.add_tuple` raise
`AdmissionRejected: relation 'viewer.0' is a compiled leaf predicate of a derived relation;
tuples must be written against the public relation name`. `validate_write_identifiers`
accepts the name (`.` is in the write charset `[A-Za-z0-9_./@+=-]`); the refusal is the
explicit leaf-family guard, and it exists only on writes.

**Why the differential net never caught it — the part worth carrying forward.** The
validation matrix and `tests/parity.py::ParityEngine` build their query grids from
**declared** `(object_type, relation)` pairs. A minted leaf name is by construction not
declared, so no grid in this repo has ever contained one. This is the house failure mode in
its purest form: four backends compared exhaustively, unanimously, on a grid that could not
express the failing query. `CLAUDE.md`'s standing instruction applies — prefer a mechanical
refusal over a doc warning — so the durable half of this fix is the grid, not the guard.

**Adjudicated semantics (user call, 2026-08-21):** DENY — return `False`/empty, do **not**
raise. Rationale: it agrees with the set engine, the oracle, and the `foo.bar` case, and
keeps reads lenient per the documented contract (*"an out-of-charset name just never
matches"*). Raising would be a caller-visible behaviour change and would itself diverge from
the oracle, which returns `False`.

> **2026-11-20:** this DENY now holds for `WildcardIndex` only. Since 0.1.3 (`TK-185` step 4,
> DEC-16), `Store` and `SetEngine` refuse a read of a leaf name such as `viewer.0` with
> `UndeclaredTypeOrRelation`, by the owner's decision of 2026-11-01. See `## 2026-11-20` at
> the top of this file. The body of this entry is as of 2026-08-21.

**Blast radius, measured before the fix.** 1,728 target-position leaf-name comparisons over
the 9 tainted `tests/fga_schemas/` fixtures plus the repro control → **201 divergences,
100% of them with the single signature `oracle=False graph=True sets=[False,False]`**;
residual under a simulated DENY = 0; the positive control fired 8/8. Subject position:
4,833 comparisons, **0 divergences** — which is why the subject-side guard below is a
CONTRACT, not a repair. The leak does not require the derived relation to be true:
`RuleSet.apply` fans a public write onto the leaf family at WRITE time. Surfaces that
leaked: `src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` (both the positive AND the negative
operand), `::WildcardIndex.lookup_reverse` (the enumeration form —
`lookup_reverse('viewer.1', 'doc', 'd1')` returned the whole banned set
`{user:bob, user:carol}`), `::WildcardIndex.lookup` (surfaced leaf-family node ids),
`src/zanzibar/graphindex/core.py::ReachabilityIndex.check_reachable` (schema-blind, no production caller —
deliberately NOT guarded), and `ConnectedStore.*` — which additionally FLIPPED with index
freshness, because its third rung falls back to `SetEngine.check`, which denies.
`SetEngine` (both `SetOps`) and the oracle were correct throughout.

**The fix (`src/zanzibar/graphindex/`, adjudicated DENY per above).**
`WildcardIndex.check` split into a fenced public entry — returns `False` for
`(o_type, relation) in self.schema_info.leaf_families` — and
`::WildcardIndex._check_internal`, carrying the old body verbatim.
`src/zanzibar/graphindex/processor.py::_EvalContext.leaf_check` and `::_EvalContext.leaf_stars`
retargeted onto `_check_internal`: they are the ONLY internal leaf-name readers and
legitimately need grants — fencing them too would have zeroed ALL boolean evaluation.
`lookup_reverse` returns the empty result for a leaf family; `lookup` gained the
symmetric subject-side guard (the contract case above); `::WildcardIndex._classify_ids`
skips leaf-family nodes. **The durable half is the grid**, per the "why the net missed
it" paragraph: `tests/parity.py::ParityEngine._grid` now unions leaf families into the
pre-cap pool (Layer A) and appends a deterministic post-cap floor slice so sampling can
never eat leaf coverage (Layer B); `tests/test_matrix.py::_boolean_grid` takes
`leaf_families`; `tests/test_parity_engine.py` gained two scope meta-pins;
`tests/test_hypothesis.py::_grid` got an explanatory comment only; and
`tests/test_lookup_oracle.py`'s tolerated leaf-pred skip (its G2 sweep) was TIGHTENED
into a positive assertion. Pins: `tests/test_reg18_leaf_name_read_leak.py`, 6 positive
pins (no xfails), every leaf name DERIVED from `compiled.leaf_families`.
`formal/CORRESPONDENCE.md` rows re-anchored onto `_check_internal` (anchor check 533/533
resolved) plus a new §7.1 entry for three stale Lean doc comments (owed to the next
Lean-touching session).

**Sabotage record — three legs, all restored byte-identically, verified by
`git hash-object`:**

* **S1** — fence set swapped `leaf_families` → `derived_families`: reg18
  `3 failed, 3 passed in 0.63s`; `test_matrix` `7 failed, 5 passed in 13.90s` —
  `boolean check disagreement seed=0 q=(...,'u1','viewer.1','doc','d1'): {'graph': True,
  'connected': True, 'oracle': False, 'set:py': False, 'set:roaring': False}`;
  `test_parity_engine` `6 failed, 13 passed in 2.68s`; the scope meta-pin ALONE stayed
  GREEN (`1 passed in 0.22s`) — the contrast is the point: the red points at the fix,
  not at the instrument. Noted: the swap also denies PUBLIC derived reads, because the
  fence precedes derived routing.
* **S2** — Layer-B floor slice deleted from `ParityEngine._grid`: the meta-pin red
  ALONE — `AssertionError: grid (cap=20) has NO query targeting leaf family
  ('doc', 'viewer.0')`; reg18 stayed green, which is Layer B's whole argument.
* **S3** — the routed write replaced by a bare `add_tuple`: the anti-vacuity assertion
  red ALONE. Note: the originally-specified sabotage "skip the cascade" would NOT have
  de-materialized the leaf edge — a probe showed `RuleSet.apply` routing, not
  `run_cascade`, is what materializes it.

## 2026-08-21 — the released-userset bridge leak is FIXED: the release path demotes before it strips

Closes the divergence filed by `## 2026-08-20b` below, which characterized and pinned but
deliberately did not fix. Board row `BL-1`; the gate is green again.

**The fix, one reordering.** `src/zanzibar/graphindex/processor.py::DeltaProcessor._gc_subject_node` now
calls `::DeltaProcessor._demote_released_node` **before**
`src/zanzibar/graphindex/wildcard.py::WildcardIndex._maybe_remove_bridges`, instead of after. The strip
guard is `fresh.implicit and fresh.reference_count == degree`, and a released userset
subject is still EXPLICIT at that point (the add-cascade's step-2d promotion; traced at the
filing tree as `implicit=False, rc=1`) — so the strip-first order was a **guaranteed no-op
on exactly the path that needed it**, and no path re-checked once the demote landed.

**Why not the other fix.** Relaxing the `implicit` guard is what the shape of the bug
suggests and it is wrong: that guard is how `src/zanzibar/graphindex/core.py::ReachabilityIndex.remove_node`'s
policy — *"explicit nodes keep bridges for as long as they exist"* — is implemented. The
2026-08-20b entry already called this out; it is repeated here because the wrong fix is the
reachable one.

**The two orders are otherwise identical**, which is what makes this the narrow fix rather
than a behaviour change: when the node is already implicit the demote returns immediately
(`if n.implicit: return`), and when a canonical explicit-reason still holds the node stays
explicit and the strip no-ops exactly as before. The only divergent case is the one that
leaked. The `reference_count == 0` branch is unchanged in effect (it now runs after the
strip rather than in an `else`, and `_maybe_remove_bridges` no-ops at `rc == 0`).

**Sabotage record** (`docs/sabotage-procedure.md`; the narrowest *plausible* weakening is a
later reader tidying the two calls back into their original order, not a deleted teardown).
With the order swapped and every other part of the fix intact:

```
FAILED tests/test_userset_bridge_release_leak.py::test_released_userset_subject_add_remove_restores_rows
FAILED tests/test_userset_bridge_release_leak.py::test_released_userset_subject_lookup_is_empty_after_drain
2 failed in 0.37s
```

and restored: `2 passed in 0.30s`. The pins therefore pin the ORDER, which is the property
that was broken. Recorded in the test module's docstring as well as here.

**Verified:** the ten-phase gate is green on the fixed tree (`python scripts/gate_status.py`
→ `VERDICT: the ten-phase gate is COVERED on this tree`; `tests/` collected **915**, zero
`xfailed`, zero `skipped`), plus a 3-seed fuzz sweep on both hypothesis files —
`tests/test_hypothesis.py` `30 passed` at seeds 7/19/31 (81.6 / 84.7 / 87.7 s, i.e. the
durations differ, which is the runbook's tell that the seeds actually varied) and
`tests/test_lookup_hypothesis.py` `17 passed` at the same three.

**No Lean change owed, and this is recorded rather than assumed.** `_gc_subject_node` /
`_demote_released_node` have never had a Lean counterpart — `formal/CORRESPONDENCE.md`
§8.1 lists them under *"Node GC + flag lifecycle AS AN ALGORITHM"*, and `ReconcileDiff.lean`
and `Cascade.lean` both say node GC is a modeled-away optimization. `BL-1` is the **second**
bug found inside that unmodeled region (`ZT-P0-1` was the first); that bullet now says so.

## 2026-08-20b — released userset subjects leak their `w_any` bridge: add-then-remove does not restore the row multiset. FILED NOT FIXED here.

**Found by** the hypothesis campaign,
`tests/test_hypothesis.py::test_add_then_remove_restores_row_multiset`, reproducing at a
clean HEAD (separate worktree, same `.hypothesis` example DB) — pre-existing, not
session-local. The cached counterexample is gitignored evidence, so the durable pin is the
new deterministic file below.

**Counterexample verbatim** (generated schema AST; draw 1 = `[]`, draw 2 = the tuple):

```
('doc','parent'): Exclusion(base=Direct([Restriction(type='doc', predicate='...', wildcard=True)]),
                            subtract=Direct([Restriction(type='folder', predicate='...', wildcard=False)]))
('doc','r0'):     Direct([Restriction(type='user', predicate='...', wildcard=True)])
('doc','r1'):     Union([TTU(target_rel='r0', tupleset_rel='parent'),
                         Direct([Restriction(type='doc', predicate='r0', wildcard=False)])])
('doc','r2'):     Computed(relation='r0')
('doc','r3'):     Computed(relation='r0')
('folder','r0'):  Direct([Restriction(type='user', predicate='...', wildcard=False)])
```

From an EMPTY store, add then remove `('r0','doc','d1','r1','doc','d1')`. The
`snapshot_rows` delta that should be empty (node rows are
`(predicate, type, name, wildcard, implicit, reference_count)`):

```
nodes leaked : [(('r0', 'doc', '*', 'any', True, 1), 1), (('r0', 'doc', 'd1', '', True, 1), 1)]
edges leaked : [((('r0', 'doc', 'd1', ''), ('r0', 'doc', '*', 'any'), 1, 1), 1)]
```

**Severity: STATE-ONLY, probed not inferred (2026-08-20).** Store A (add-then-remove) vs
store B (never added) vs `tests/oracle.py`, full candidate grid, both backends, all four
read surfaces: the 255-query `check` grid reported **0 disagreements**; the full
lookup-surface oracle battery (`test_lookup_oracle` checkers G1–G4/S1–S4) reported
`ALL SURFACES AGREE WITH ORACLE` on both stores. **Not an authorization fail-open — no
(subject, relation, object) is over- or under-granted.** The single observable trace is a
raw-surface artifact: `graph.lookup('r0','doc','d1')` returns markers
`[('doc', 'r0', 'any')]` on A where B returns `[]` — a forward variant-`any` marker,
which `test_lookup_oracle.py` (G3 note) documents as a bridge-topology artifact carrying
no pointwise claim. The real damage is the invariant violation itself: unbounded
node/edge growth under add/remove churn of userset-subject tuples, and I11/I12-style
state comparisons (rebuild parity, permutation invariance) poisoned on any store that
ever churned one.

**Minimal repro** (each listed feature measured load-bearing by dropping it singly;
wildcard on the target relation, the self-reference, `Union`-vs-single-arm hosting, and
the `r2`/`r3`/`folder` relations are all NOT load-bearing — and `Intersection` taint
leaks identically, so it is "derived", not "Exclusion", that matters):

```
type doc
  relations
    define parent: [doc:*] but not [doc]     # derived tupleset WITH an object-star arm
    define r0: [user]
    define r1: r0 from parent or [doc#r0]    # TTU over it + the userset arm
```

add then remove `('r0','doc','d1','r1','doc','d1')` (non-self `…,'r1','doc','d2'` leaks
the same rows).

**Located: the teardown is order-broken, asymmetric with its setup.** Setup: the derived
star tupleset puts the TTU target shape `(doc, r0)` in
`SchemaInfo.bridged_in_shapes`, so the raw leaf write bridges its subject —
`src/zanzibar/graphindex/wildcard.py::WildcardIndex._add_tuple_trusted` → `_ensure_bridges` →
`_ensure_own_bridges` writes `doc:d1#r0 -> w_any(doc, r0)`; the add-cascade records the
subject in the object's residue `upos` and step 2d promotes it EXPLICIT. Teardown, traced
at the filing tree:

* `src/zanzibar/graphindex/wildcard.py::WildcardIndex._remove_tuple_trusted` calls
  `_maybe_remove_bridges(subject)` after the leaf-edge removal, but the cascade has not
  run yet, the node is still explicit (state at call: `implicit=False, rc=1`), and the
  strip guard `fresh.implicit and fresh.reference_count == degree` refuses explicit
  nodes → no-op.
* **`src/zanzibar/graphindex/processor.py::DeltaProcessor._gc_subject_node`** then drops the recording
  and calls `widx._maybe_remove_bridges(n)` — but **BEFORE**
  `_demote_released_node(n)` flips the node back to implicit (still
  `implicit=False, rc=1` at call time) → no-op again; the demote then lands and **no
  path re-checks the bridges after it**. Result: an implicit bridge-only node whose
  refcount equals its bridge degree — exactly the state `_maybe_remove_bridges` exists
  to strip — plus the `w_any` node it alone keeps alive. (`remove_node`'s docstring rule
  "explicit nodes keep bridges for as long as they exist" is honoured by both callers;
  what is missing is the strip on the release path *after* the demote.) NOT FIXED here —
  this entry characterizes and pins only.

**Pinned deterministically:** `tests/test_userset_bridge_release_leak.py` —
`test_released_userset_subject_add_remove_restores_rows` (row-multiset restoration) and
`test_released_userset_subject_lookup_is_empty_after_drain` (the spurious marker). Both
are POSITIVE pins per CLAUDE.md (no xfail — an xfail is a failure that passes; no skip —
`verify.sh` counts a skip red anyway while hiding the signal), so **the gate is RED until
the fix lands**, deliberately. Not entered in `latent-gaps.md`: the step-1 probe verdict
is state-only (no live fail-open), and with a permanently red deterministic pin the bug
is not *latent* — the failing test is the live tracker until the fix lands.

## 2026-08-14 — the `_any_residue_reference` / `_keys_referencing` scan is FIXED: `ResidueRef`, the index `ZT-P0-1` prescribed

Closes the board item opened by the 2026-07-29b **measurement** entry below, which
deliberately measured and did not fix. Both node-release lookups were complete
`Residue` scans with a per-row JSON decode; they are now indexed seeks on a new
reverse-index table `src/zanzibar/graphindex/models.py::ResidueRef`
(`object_node_id`, `subject_node_id`, one row per id in `neg | upos`).

This is exactly the fix `ZT-P0-1`'s own note named — *"a subject-id → residue **index**
maintained in `_store_residue`, never a leaf-kind whitelist"* — and the N3-WITHDRAWN
block at the head of `processor.py` is updated to say it landed. The whitelist mechanism
stays retired: an index is keyed on the ids actually recorded, so widening
candidate-resolution maintains it automatically, which is precisely the coupling that
made a leaf-kind gate rot into an escalation.

**Measured** (SQLite in-memory, paranoia off, both implementations timed in the same
process on the same store; schema `viewer: [user:*] but not blocked`, R residue-bearing
objects). The old scan is linear in R; the new lookup does not move:

| R | scan (old) | index (new) | speedup |
|---|---|---|---|
| 25 | 0.30 ms | 0.114 ms | 3x |
| 100 | 1.05 ms | 0.222 ms | 5x |
| 400 | 3.40 ms | 0.140 ms | 24x |
| 800 | 6.17 ms | 0.126 ms | 49x |
| 1600 | 13.03 ms | 0.146 ms | 89x |

The headline is the **flatness**, not the 89x: the extrapolated ~1.4 s per node release
at 100k residue rows, and the quadratic churn past the crossover, are both gone by
construction rather than reduced. The 2026-07-29b instrument note is honoured — the
harness asserts its own residue-row and `neg`-id counts, because a run that built none
would have timed an empty table and printed a believable result.

**Maintenance and its checker.** `DeltaProcessor._sync_residue_refs` is called from
`_store_residue` (the only live-path `Residue` writer) and diffs against the rows that
exist, so cost is O(rows for this object). `bulk_build.py` populates the index itself in
a new `(2c)` block — it bypasses `_store_residue` entirely, and that omission is the
single most plausible way to ship this broken. `Residue.neg`/`upos` stay
**authoritative**; a new I6 clause asserts the index agrees with them exactly and in both
directions, plus an orphan clause for index rows outliving their residue. That clause
decodes the JSON directly and never consults `processor.py`, so it is an independent
check and not a mirror of its own subject.

**Not in the state gate, deliberately.** `formal/conformance/extractor.py` names the
tables it reads, so `ResidueRef` is not swept in. That loses nothing: its contents are
a pure function of `Residue.neg`/`upos`, which the gate already compares, and the I6
clause pins the function. It is therefore not a new projection — there is no independent
state here to drop.

**No Lean obligation, verified rather than assumed.** The whole region is already
declared unmodeled in `CORRESPONDENCE.md` §7.3 ("Node GC + flag lifecycle AS AN
ALGORITHM"), and `ReconcileDiff.lean` / `Cascade.lean` both state that node GC is a
modeled-away optimization. Nothing became dead code. The three function names in §7.3's
anchor list (`_any_residue_reference`, `_keys_referencing`, `_residue_references`) were
kept **for that reason** — renaming any of them would fail `verify.sh` step 4d.

### ★ The sabotage findings, which are the transferable part

Three source-level sabotages, all restored; full literal output in
`tests/test_residue_ref_index.py`'s module docstring. **Two of the three predictions
were wrong**, and the second correction is the one worth carrying:

* **(S1) the offline path forgets the index.** Predicted: the bulk differential gate
  stays green (it compares `snapshot_rows`, i.e. nodes and edges only) and the new file
  is the only witness. Observed: it goes `5 failed, 2 passed` — `test_bulk_build.py`
  calls `check_invariants`, so the new I6 clause fires inside the existing gate. Better
  coverage than designed for.
* **(S3) skip the sync on the residue-DELETE branch only** — the narrowest of the three.
  Predicted: caught by the teardown test. **Observed: the entire new test file was GREEN
  (`11 passed`)**; only `tests/test_matrix.py` caught it, via paranoia. **The reason
  generalises to any index maintained beside a deletable row:** an orphan is observable
  only when the indexed row goes from ref-bearing straight to deleted in ONE step, and
  every natural teardown ordering empties `neg`/`upos` while `stars` is still present —
  which clears the index through the *update* branch and leaves nothing to orphan. A
  teardown test is not a delete test.
  `test_residue_emptied_in_one_step_takes_its_index_rows_with_it` constructs that
  ordering explicitly (drop the wildcard grant first, then the userset grant) and is the
  file's only pin on the delete branch.

**Migration note, stated because there is no migration framework.** Tables are created by
`SQLModel.metadata.create_all`, so an index built before this change gets an empty
`residue_ref` and its node-release guards would believe nothing is referenced — the
ZT-P0-1 direction. There is no in-tree upgrade path and none is offered (schemas are
static; a new schema means a new store/index). What exists is detection: the cheap
`ZANZIBAR_PARANOIA=residue` tier fires on the first commit against such a store, with
`I6: residue_ref index disagrees with neg|upos on ...`. Rebuild with `build_index` to
recover.

---

## 2026-08-11 — ★★ RC2 FIXED: a stored `T:*` tupleset parent is represented, not dropped. The 2026-08-10 fail-open family is CLOSED.

RC1 was fixed 2026-08-10 (`ed46e54`); this closes **RC2**, the second and last root cause of
the entry below. Both had an authorization fail-open direction. The bounded exhaustive
sweep that mapped the family (2,302,854 queries over 346 compiled schemas, 26 minimized
divergences) found **exactly these two causes**, so the family is closed at two.

### What the fix is, and why it is not the one-liner

The `n.wildcard == ''` clause was **not** deleted — the entry below records both dead ends,
and both were re-confirmed before starting. The star parent is now *represented*, mirroring
the semantics the oracle (`tests/oracle.py::Oracle.check.ttu_leaf`, the `pn == '*'` arm) and
the set engine (`src/zanzibar/setengine/engine.py::SetEngine._check_eval.ttu_leaf` /
`::SetEngine.expand.ttu_expand`) already implement and have always
agreed on. A stored `T:*` tupleset tuple contributes **two things, not one**:

1. **the SHAPE `(T, target_rel)`, unconditionally** — every userset of that shape is a
   member whatever its name. New `DeltaProcessor.tupleset_star_types` /
   `derived_stored_star_types`, consumed by all four `_EvalContext` TTU methods and folded
   into the residue's `stars`. This is the direct analogue of `ms.star((pt, target))` at
   `src/zanzibar/setengine/engine.py::SetEngine.expand.ttu_expand`.
2. **an ∃-expansion over the tuple-mentioned instances of `T`** — folded into
   `tupleset_parents` itself, so every downstream consumer (`_from_chain_keys`,
   `_leaf_concretes`, `_derived_leaf_neg_ids`) became correct with **no edit**. The
   instance source is the interned concrete nodes, which are exactly the tuple-mentioned
   names because the graph interns only on write paths — query endpoints must never
   witness existence (strict ∀⇒∃, blind-audit O3), the same rule both other backends keep.

The split (`_stored_tupleset_subjects`) is what makes this expressible: returning
`('T', '*')` as if it were a parent name is precisely the naive fix that detonates, because
`('T','*')` is **not representable as a concrete node** (`core.py::ReachabilityIndex.node`
rejects `name=='*'` with an empty `wildcard`).

### ★ The part no design document predicted: the CASCADE FAN-OUT

Getting the read path right is not enough, and this is the transferable finding. A star
tupleset tuple hangs off the `w_any(T,'...')` node, **not** off any entity. So
`_stored_parent_objects_of_entity` — which finds "objects invalidated by a delta on this
entity" by walking the entity's own outgoing edges — saw nothing, and a later write to some
`T:x` would have invalidated no dependent at all. The read fix alone therefore **passes
every pin in `tests/test_ttu_tupleset_parent_types.py`**, because those write in one batch
and reconcile once; it would have failed only under incremental maintenance. Both that
helper and the `'ttu'` arm of the delta fan-out now read the `w_any` node as a second
source. *A correctness fix to a read path in an IVM system is not done until the
invalidation path has been asked the same question.*

### Assurance added with the fix — and what each one is worth

* **The bulk corpus gap is CLOSED.** `tests/test_bulk_build.py` was *measured* blind to this
  direction (see the 2026-08-10 entry: one-sided edit S1 left it 6-passed-GREEN while
  control S2 reddened it 2/6, so the gate reached the function and the gap was the corpus).
  New corpus `rc2_star_tupleset` — a `T:*` subject holding a stored tupleset tuple on a
  derived tupleset relation, carrying BOTH TTU directions. **Sabotage, literal output:**
  reverting the bulk half alone (S1, leaving `processor.py` fixed) now gives
  `1 failed, 6 passed` with `AssertionError: [rc2_star_tupleset] snapshot_rows differ`,
  and the other six corpora stay green so the red is attributable. Its anti-vacuity branch
  asserts three separate things, because each is a way the corpus could quietly stop
  testing what it exists for: the leaf kind is reached, a `doc:*` subject really lands on a
  **storage** leaf of `parent`, and some residue really carries the star shape.
* **A compile-time invariant, and deliberately NOT a mirror.**
  `src/zanzibar/schema/boolean.py::_assert_ttu_parent_types_cover_admission`: every TTU's frozen
  `parent_types` must cover every bare-entity type **admission** accepts onto that tupleset
  relation. ★ It reads the emitted `RewriteFilter`/`Filter` patterns, **never
  `_member_types`** — the function RC1 got wrong. An invariant reading `_member_types`
  would be a mirror (`docs/sabotage-procedure.md`), exactly like **I9**, which re-runs
  `reconcile`, reads the same wrong `parent_types`, agrees with itself, and stayed green
  through both fail-opens with paranoia ON. **Validated RED-before/GREEN-after:** reverting
  `_member_types`' `Exclusion` arm to `walk(e.base)` and compiling
  `parent: [folder] but not [doc]` gives

  ```
  ValueError: TTU 'viewer' from 'parent' in doc#inherited: compiled parent_types
  ('folder',) omits type(s) ['doc'] that ADMISSION accepts onto doc#parent. A stored
  tupleset tuple of that type would be silently dropped as a TTU parent (fail-open under
  a negated TTU). This is the RC1 class -- suspect _member_types, not this check.
  ```

  It catches RC1 **at compile time, before any tuple is written**. Made permanent as
  `test_compile_refuses_parent_types_narrower_than_admission`.
  *Honest limit:* it only sees types some Filter accepts, so a tupleset fed only by rewrite
  Rules is vacuous here rather than wrong — stated in the docstring.

### The gate

All five previously-red tests went green **with no test edit**, which was the stated
completeness criterion (`HANDOFF.md`): the two hand-minimised pins, the generated tupleset
grammar (`test_every_tupleset_kind_is_driven_against_the_oracle`), and both driving regimes
— three instruments sharing no derivation. `tests/` 823/823 across the four tiles; 6-seed
fuzz sweep (`--hypothesis-seed=` 7 19 31 53 71 97, the flag form) clean on
`test_hypothesis.py` and `test_lookup_hypothesis.py`, including seeds 53 and 97 where
`TestParityMachine` detonated pre-fix.

---

## 2026-08-10 — ★★ LIVE AUTHORIZATION FAIL-OPEN: two root causes drop STORED TTU tupleset parents. RC1 FIXED `ed46e54`; RC2 FIXED 2026-08-11 (see entry above).

> ⚠ **This entry was substantially REWRITTEN on 2026-08-10 (later the same day).** The
> original filing — preserved verbatim in the "superseded original" block at the end of this
> entry — was wrong in three ways that each mattered: it described **one** bug where there
> are **two independent** ones, it classified the severity as **fail-closed** when both
> causes have a **fail-open** direction, and its **mechanism was false** in a way that would
> have sent the next reader rewriting correct leaf-routing code. All three corrections are
> measured, not argued. The original is kept because a reader who acted on it would have
> done damage, and that is worth being able to see.

**Second and third bugs of the same family as 2026-08-09** — the graph index alone diverges
while the oracle and BOTH set engines agree against it. Reproduced by hand before filing.

### Severity: FAIL-OPEN, correcting the original filing

Read through a **negated** TTU (`define access: [user] but not viewer from parent`) the
graph **GRANTS what the oracle and both set engines DENY**:

```
RC1  check(alice, access, doc:d1):  oracle=False  graph=True   sets=[False, False]
RC2  check(alice, access, doc:d1):  oracle=False  graph=True   sets=[False, False]
```

**The general rule, which is the transferable part:** a dropped TTU parent is a false
NEGATIVE under a positive TTU and a false POSITIVE under a negated one. Probing only the
positive direction mis-classifies severity by exactly one sign — which is what happened
here, and what the original entry below recorded.

⚠ **NOT claimed:** the 2026-08-09 sibling (the `## 2026-08-09` entry below) carries identical "it fails closed,
so it is not a security fail-open" wording and the rule predicts it inverts too. It was
**not re-tested** — that bug is fixed (`c042056`) and testing would mean reverting. Open
question, not a finding. Do not propagate the prediction into that entry as measured fact.

**The probe, if anyone runs it (board row `P12`, ~½ session).** Revert `c042056` in a
**scratch worktree** — never the working tree — add a **negated**-TTU consumer over the
`owc_star_ttu.fga` shape, and re-measure the answer direction. **Completion criterion:**
either this entry gains a measured severity for the 2026-08-09 sibling, or that sibling's
"fails closed" wording is corrected in place. ⚠ Until then this remains a **prediction, not
an observation** — do not propagate it as measured fact anywhere, including into the
2026-08-09 entry itself.

> **2026-09-27b — MEASURED; the prediction held.** On the literal pre-fix tree (`33242de^`,
> the in-history twin of `c042056^`) the sibling is fail-OPEN under every negated consumer
> the graph compiles and fail-CLOSED under every positive one. The consumer proposed above
> does not compile (blind-audit D4). See `## 2026-09-27b`.

*(Context for triage: this repo ships no service wrapper — the store is a plain callable
API with no deployment — so this is a library correctness defect, not an exposed system.)*

### The two root causes

Both drop a stored tupleset tuple that `CLAUDE.md`'s pinned rule requires the TTU to walk.

**RC1 — a type reaching the tupleset relation only through the exclusion's subtrahend.**
`src/zanzibar/schema/boolean.py::_member_types` returns `walk(e.base)` for an `Exclusion`, so on
`define parent: [folder] but not [doc]` the type `doc` never enters the compiled
`parent_types`, and `src/zanzibar/graphindex/processor.py::DeltaProcessor.tupleset_parents` filters the stored parent out
with `n.type in parent_types`. Fix: union `walk(e.subtract)`. Its docstring encodes the same
mistake and must change with it.

**RC2 — a stored `T:*` parent when the tupleset relation is DERIVED.** The `n.wildcard == ''`
clause of the same filter drops it. Needs no exclusion and no object wildcard; the tupleset
relation only has to be tainted. ⚠ **Not a one-liner** — deleting the clause breaks admission
parity first (`accept/reject divergence on add ('...','doc','*','parent','doc','d1'):
graph=False set:py=True`) and a naive widening crashes at `src/zanzibar/graphindex/core.py::ReachabilityIndex.node`
(`name=='*' and a non-empty wildcard must go together`). The star parent must be
**represented** (the set engine's `MemberSet.stars` algebra is the analogue), not merely
admitted. This is a semantics decision, not a filter tweak.

### The mechanism the original entry got wrong

The original said the graph "respects the boolean evaluation of the tupleset relation
instead of its stored tuples" and that the storage-leaf split "is evidently not being
applied". **Both clauses are false**, measured on the RC1 fixture at `e136c8c`:

* the split **is** applied — `plan(doc,parent).leaves` carries `parent.0` *and* `parent.1`,
  both `storage=True`;
* the write **does** land on a storage leaf — `doc:d2#... -> doc:d1#parent.1`;
* `derived_stored_parents` **does** scan every storage leaf and reach that edge;
* the read path **never evaluates** `parent`'s boolean plan — it consults the plan only for
  its storage-leaf name list (`_ts_leaf_predicates`).

The parent is lost one step later, purely to compile-time metadata. Anyone fixing the bug as
originally described would have gone rewriting correct code.

### Scope, measured

A bounded exhaustive sweep (443 schemas generated → 346 compiled → 13,042 tuple states →
**2,302,854 queries** compared 4-way) found **26 distinct minimized divergences from exactly
these 2 root causes**, direction-symmetric, under every TTU consumer shape tried. Zero
admission divergences; both set engines matched the oracle on all 2.3M queries; 110
plain-relation schemas over the full `or`/`and`/`but not` arm cross were clean. So the
hand-found bug is one cell of a family, not a one-off — and the family is closed at two.

### Why nothing caught it

* **No invariant I1–I14 catches either**, and **I9 structurally cannot**: it re-runs
  `reconcile`, which reads the same wrong `parent_types` and agrees with itself. The
  instrument shares its subject's defect. Paranoia was ON throughout and stayed green.
* **The hypothesis campaign could not reach the shape at any budget.** `schema_asts`
  hardcodes `ast = {('doc','parent'): Direct((Restriction('doc','...',False),))}` — every
  TTU in every generated schema reads a plain single-type non-boolean tupleset. This is a
  grammar gap, not seed luck, and it is what the 2026-08-10 generator work addresses.
* **The bulk-vs-incremental identity gate is BLIND to the RC2 direction**, with an
  instrument control proving the blindness is real rather than an unreachable path.
  One-sided edits to `processor.py::DeltaProcessor.tupleset_parents`, `pytest tests/test_bulk_build.py -q`:

  | edit | result |
  |---|---|
  | S1 `n.wildcard == ''` → `in ('', 'any')` (RC2 direction) | **6 passed — GREEN** |
  | S3 drop the `n.type in parent_types` clause (RC1 direction) | **6 passed — GREEN** |
  | S2 control — body → `return []` | 2 failed (`snapshot_rows differ`) |

  S2 proves the gate reaches the function and can see a one-sided change. The gap is the
  **corpus**, not the comparison: no corpus has a `T:*` subject holding a stored tupleset
  tuple on a derived tupleset relation. The RC2 schema is a ready-made minimal corpus.

### Fix-site note that saves a wasted step

`parent_types` is **not** computed in `processor.py` or `bulk_backfill.py` — it is compiled
once in `src/zanzibar/schema/boolean.py::_build_plan_tree.build` from `::_member_types` and frozen onto
the plan node (`::PDerivedTTU.parent_types`), which both files merely read. So **RC1's single
fix repairs the incremental AND bulk paths together** (measured: `tests/test_bulk_build.py`
6 passed, byte-identity snapshots survive). **RC2 does need the duplicated fix** at
`bulk_backfill.py::_BulkBackfill._stored_userset_subjects` alongside
`processor.py::DeltaProcessor.stored_userset_subjects`.

### Superseded original (2026-08-10, earlier the same day) — kept as a record of the error

```
type user
type folder
type doc
  relations
    define parent:    [folder] but not [doc]
    define viewer:    [user]
    define inherited: viewer from parent

admit (doc:d2,     parent, doc:d1) -> True        # accepted by graph AND both set engines
admit (user:alice, viewer, doc:d2) -> True

check(alice, inherited, doc:d1):  oracle=True   graph=False  sets=[True, True]   <== DIVERGES
check(doc:d2, parent,   doc:d1):  oracle=False  graph=False  sets=[False, False] (all agree)
```

**The second line is the diagnosis.** `d2` genuinely is excluded from `parent` by the
`but not` — all four backends agree on that. But `CLAUDE.md` pins the Zanzibar semantics:

> **TTU parents are STORED tupleset tuples**, never computed membership (oracle-pinned
> Zanzibar semantics) … Storage leaves are split from rule-routed leaves for exactly this.

So the TTU must still walk the stored `(d2, parent, d1)` tuple regardless of how `parent`
*evaluates* for `d2`. The oracle and both set engines do. The graph index does not — ~~it
respects the boolean evaluation of the tupleset relation instead of its stored tuples.
Fail-closed (under-grant), so not a security fail-open, but it is a divergence on a rule
this repo states as an explicit invariant, and the storage-leaf split that exists precisely
to honour it is evidently not being applied when the tupleset relation is DERIVED.~~

> ⚠ **EVERY CLAUSE STRUCK ABOVE IS FALSE — see the corrected entry at the top of this
> section.** The graph does NOT evaluate the tupleset's boolean; the storage-leaf split IS
> applied and the write DOES land on a storage leaf; and it is NOT fail-closed — both root
> causes have a fail-open direction. Left in place, struck, because this is the reasoning a
> reader would otherwise have repeated.

~~**Not yet pinned or fixed**~~ — **PINNED 2026-08-10 as `d0010e2`**
(`tests/test_ttu_tupleset_parent_types.py`, 4 red pins + 7 controls); still **not fixed**,
deliberately, so the gate is knowingly RED. The house order was followed: pin RED in its own
commit first so the fix's green is attributable, then fix, then the full phased gate plus a
multi-seed fuzz sweep (it is an algorithm change).

**Relation to 2026-08-09:** different mechanism (that one was a missing crossing middle in
the wildcard bridge; this one is TTU tupleset routing on a derived relation), same shape of
failure — the graph index alone, under-reporting, on a shape no differential corpus
exercised. Two in two days from the same blind spot class is the signal worth acting on:
**shapes that the Lean fragment excludes are exactly where the differential corpora are
thin**, because the corpora were built to feed the model.

---

## 2026-08-09 — ★ the graph index under-reported the OWC x star-parent x TTU cross (answer level). FOUND, ADJUDICATED, FIXED same day.

**Found by** `tests/test_lookup_hypothesis.py::TestLookupSurfaceMachine` on a generated
walk. **Pre-existing** — it reproduces at `6d3c540` with byte-identical Python; the
session that found it changed no `.py` file. **Not previously documented anywhere** (see
"prior art" below). **The gate is RED on `tests-tile:2/4` until it is fixed**; the other
nine phases pass.

**The divergence.** Schema `tests/fga_schemas/owc_star_ttu.fga`, object-wildcard shapes
`{('folder','viewer'), ('doc','viewer')}`, three tuples:

```
(user:u1, editor, folder:f1)    # any tuple that makes folder:f1 exist
(user:u1, viewer, folder:*)     # OBJECT-wildcard grant     -> w_all(folder, viewer)
(folder:*, parent, doc:d1)      # SUBJECT-wildcard tupleset -> w_any(folder, '...')

check(user:u1, viewer, doc:d1):
    oracle = True   set:py = True   set:roaring = True   GRAPH = False
```

Three backends to one, and the oracle is the spec — so the **graph** is wrong. It is a
**false negative** (under-grant): it fails closed, so it is not a security fail-open, but
it breaks the repo's central contract that the two backends have identical semantics.

> **2026-09-27b — the "fails closed" half is true only of the POSITIVE consumer probed
> here.** Measured on the pre-fix tree: under a negated consumer
> (`define access: [user] but not viewer`) the same defect GRANTS what the oracle denies —
> `check(user:u1, access, doc:d1) oracle=False graph=True`. It was an authorization
> fail-open for every subtracting consumer measured (cases B/D/E); that it holds for
> every schema subtracting this relation is REASONED, not measured. See `## 2026-09-27b`.

**Root cause — measured, not inferred.** `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_bridges` only ever
links `w_all(T,p) -> concrete -> w_any(T,p)` through an **interned node of shape `(T,p)`**;
`backfill`'s own docstring says so ("Does not create a w node for a shape that has no
concrete instances"). `tests/oracle.py::Oracle.check.instances` witnesses the existential with any
**tuple-mentioned entity of type `T`**, whatever relation mentioned it. Holding everything
else fixed and varying only which relation mentions `folder:f1`:

| witness tuple | interns | oracle | graph |
|---|---|---|---|
| `u9 editor folder:f1` | `folder:f1#editor` | True | **False** |
| `u9 blocked folder:f1` | `folder:f1#blocked` | True | **False** |
| `u9 viewer folder:f1` | `folder:f1#viewer` | True | True |

So the two sides disagree about what satisfies
`wildcard-materialization-spec.md` §3.4's pinned rule — *"'granted on all S' implies
'reaches some S' only if at least one concrete instance of S exists ... which requires a
real concrete in the middle"*. The spec says "instance of S"; **the graph reads that as
"node of shape `(T,p)`", the oracle and the set engine read it as "entity of type `T`",
and that asymmetry is written down nowhere.** Adjudicating which reading is intended is
the first step of any fix — this entry does not presume the graph is the side to change,
only that three of four backends currently disagree with it.

**The pointer for the fix.** The set engine has an explicit, named mechanism for exactly
this composition and the graph has no analogue — `src/zanzibar/setengine/engine.py::SetEngine.lookup`, *"the
star-parent cross for the triple combo owc x star-parent x TTU where NO concrete
`(T, X, r')` is interned"*. `src/zanzibar/graphindex/core.py` contains zero occurrences of `ttu`.

### ✅ FIXED the same day — the middle tracks the ENTITY (invariant I14)

**Adjudication: the graph is the side to fix**, on three independent readings, none of
which needed a judgement call. (1) §4.1 defines `universe(T)` — the domain of §3.4's
existential — as *entity names appearing in any input tuple*, not "nodes of shape (T,p)".
(2) §3.6 pins "a wildcard grant … is the same row count as granting each instance
explicitly", and granting explicitly answered True while the wildcard answered False, so
the graph violated the spec's own stated equivalence. (3) The graph was
**self-inconsistent under irrelevant data** — an unrelated grant to another principal
flipped the answer. The oracle and both set engines stay untouched.

**The fix**, `src/zanzibar/graphindex/wildcard.py::WildcardIndex._ensure_entity_middles` /
`::WildcardIndex._sync_entity_middles`, with the property lifted into
`src/zanzibar/graphindex/invariants.py` as **I14**:

> for every crossable shape `(T, p)` (`SchemaInfo.crossable_shapes` — bridged in AND out)
> and every entity name `x` such that the store holds at least one node `(T, x, *)` that
> is not itself a bridge-only middle, the store holds the node `(T, x, p)` with BOTH
> bridges.

I3 says a concrete of a bridged shape must HAVE its bridges; I14 says the middle must
EXIST while the entity does. Paranoia runs `check_invariants` inside every commit, so a
write path that stops maintaining middles now aborts the first innocent write instead of
silently under-reporting again. **∀⇒∃ stays strict structurally** — a middle can only
exist while its entity does, so there is no counter to drift.

**`_ALLOWED_DIRECT` was NOT relaxed.** The cheap alternative — permit the forbidden
`('all','any')` edge and gate it on an entity count — was considered and rejected: it
converts a structural guarantee into maintained state. (For the record, that direction is
*not* the instance leak; the leak is `w_any → w_all`, and the same-shape cycle it enables
is already compile-rejected. The `('all','any')` prohibition is the ∀⇒∃ collapse plus a
"cannot arise from any tuple" guard, since the position rule makes subject wildcards
`w_any` and object wildcards `w_all`.)

Two subtleties that would have bitten a naive implementation: a middle must **not**
witness its own entity, or the middles keep each other alive as self-sustaining garbage;
and `remove_node` can orphan a **neighbour** entity, so concrete neighbours are captured
before the core removal and re-synced after. Mirrored into `bulk_backfill.py`/`bulk_build.py`
because `tests/test_bulk_build.py` is a byte-identity differential gate.

Cost is confined: `bridged_in_shapes` excludes bare `(T,'...')` shapes, so plain OpenFGA
`[user:*]` usage is never crossable and pays zero middles.

**Sabotage (`docs/sabotage-procedure.md`), the narrowest plausible weakening** —
`_ensure_entity_middles` made a no-op, exactly what a refactor that "simplifies the bridge
code" would do. The degraded store keeps every old bridge so **I3 stays green and only I14
fires**:

```
InvariantViolation: I14: entity folder:f1 exists but its crossing middle
folder:f1#viewer for crossable shape ('folder', 'viewer') is missing
```

Re-run independently on the committed tree: 7 of 10 pinned tests fail under the sabotage,
10/10 pass restored. Gates: `tests/` 773 passed, `formal/conformance` 494 passed.

**★ A third finding: the formal layer could not have caught this, by construction.**
Lean's in-bridge test (`UsStarWrite.lean::Schema.isSubjectWildcardUserset`) keys on a
*literal* `T:*#p` restriction, while Python's `bridged_in_shapes` also folds in
star-tupleset through-shapes. So Lean's crossable set is exactly the set
`_reject_doubly_bridged_shapes` refuses — empty among admissible schemas — and the arm
where the bug lived has no Lean counterpart at all. Filed as a fragment boundary in
`formal/CORRESPONDENCE.md` §7.3.

> **UPDATE 2026-08-14 — the "no Lean counterpart at all" half is no longer true.**
> Part (i) of the `ttuStarFree` lift added `UsStarWrite.lean::Schema.isStarTuplesetThrough`
> (the twin of `derive_schema_info`'s SECOND loop) and made
> `Schema.isSubjectWildcardUserset` the disjunction of both loops, as Python has always
> been. The arm now HAS a Lean counterpart.
> **What has NOT changed, and is the honest reading:** the finding's headline — *the formal
> layer could not have caught this* — still stands for the 2026-08-09 bug, and part (i)
> does not retroactively make it catchable. The new predicate is still **inert on every
> live chain**: `writeRules`/`writeLoggedRules` never call `ensureInBridges`, so nothing
> materializes the edge until part (ii) lands. Read this as "the definition-level gap is
> closed, the machinery-level gap is not".

**★ A fourth: a live comment was refuted.** `src/zanzibar/schema/compiler.py::wildcard_userset_restriction_shapes`
justified its narrowing partly with "…the legal reg11 / `owc_star_ttu` class … whose whole
write space is oracle-correct and unanimous on both backends". That clause was false —
`owc_star_ttu` is exactly where the graph disagreed. The narrowing itself still stands on
its own argument (the F1/F2 danger is a writable userset *subject*, which a through-shape
does not enable); the comment is corrected in situ.

**Pinned deterministically** by `tests/test_owc_star_parent_cross.py` (2 red + 1 green
positive control). It is a positive pin, NOT an xfail, per `CLAUDE.md`. Before that file
existed the shape was reachable by the hypothesis campaign but essentially never drawn
(`max_examples=12`, `stateful_step_count=8`, ~50-tuple pool) — **the gate was green by
seed luck**, which is this repo's named house failure mode (an assurance step that fails
by PASSING). That is a second finding in its own right: *the hypothesis campaign's green
is a sample, not a proof, and nothing in the gate says so.*

**Prior art checked, and none of it covers this** (2026-08-09 sweep):

| item | where | why it does not cover this |
|---|---|---|
| **F1** (graph-incomplete OWC check divergence) | filed in the `## 2026-07-16 — star-bridge fuzzer generator + out-bridge regression (reg11)` entry (there are two `2026-07-16` entries; not the bridge-aware-admission one), CLOSED by the `## 2026-07-17 — F1/F2 CLOSED` entry | a *doubly-bridged* topology, rejected at compile time by `DoublyBridgedShapeError`; this schema compiles fine |
| "all -> any is NOT read semantics, no completeness fix warranted" | `## 2026-07-17 — F1/F2 CLOSED` §"(b)" | decided on an **oracle-False** probe (no concrete in the universe). Here the oracle is **True** because `folder:f1` is in the universe, so it adjudicates the vacuous variant only |
| `ZT-P5` bullet 2 / "Target 3", object wildcards at state level | the `## 2026-07-26 — ZT-P5` entry §"Target 3" (live status: [`latent-gaps.md`](latent-gaps.md) "Target 3") | ran this exact fixture, but only for live-vs-rebuild / order / restoration — **never against oracle answers**, so a check-level under-report was invisible to it |
| "zero check-level divergence observed on the object-wildcard corpus" | `formal/FINAL_REVIEW.md` §3.1, `formal/CORRESPONDENCE.md` §7.3 | that corpus (`formal/conformance/corpus.py::SCHEMAS`) is one type, `define viewer: [user]`, one tuple — no TTU, no star tupleset. The sentence is flagged in situ as a hypothesis; this is the first evidence against it |
| `test_reg5_triple_combo_star_parent_cross_no_concrete` | `tests/test_lookup_oracle.py::test_reg5_triple_combo_star_parent_cross_no_concrete` | pins the **set engine** on the structural case; the graph is never constructed there |

---

## 2026-07-29c — the hub-topology DoS: store-level quota DECLINED by the user; "bulk rebuild instead" MEASURED and rejected; the async schedule is the answer

**Decision (user, 2026-07-29): no store-level write quota.** *"I don't want to limit
what can be added to a permission store — it might be slow but it should not be
limited by perf."* Board item (A) is closed as DECLINED, not deferred. The decision is
coherent with the codebase's own reasoning: `src/zanzibar/graphindex/core.py` already exempts removals
from the fan-out cap because "a cap that can refuse a REVOCATION is a fail-open".

**Proposal evaluated instead:** *"if we detect a DoS-causing fan-out, do a bulk rebuild
instead of adding the thing the usual way."*

**Measured** (hub topology, `N/2` users into `group:hub#member` + `N/2` inheriting
groups, SQLite in-memory):

| N tuples | closure rows | sync per-write | async write phase | bulk `build_index` | `SetEngine.rebuild` |
|---:|---:|---:|---:|---:|---:|
| 60 | 960 | 0.53 s | 0.08 s | 0.036 s | 0.0015 s |
| 240 | 14,640 | 7.35 s | 0.65 s | 0.824 s | 0.0084 s |
| 480 | 58,080 | 22.1 s | 1.43 s | 2.65 s | 0.0104 s |
| 960 | 231,360 | 74.0 s | 2.90 s | 10.1 s | 0.0298 s |

Rows are exactly `(N/2)² + N` at every size — **N² confirmed**, and the original
240 → 14,640 finding reproduces verbatim. Peak per-write fan-out at N=240 is **exactly
120**, so `ZANZIBAR_MAX_CLOSURE_FANOUT` is confirmed useless here.

**Verdict: the proposal does not work as stated.** Separating three costs it conflates:

| cost | does a bulk rebuild help? |
|---|---|
| TIME to build | **Yes, 7–15×** — and bulk wins at every size; there is no crossover. |
| closure SIZE | **No.** Row counts are byte-identical in every arm. It is a property of the topology. |
| LOCK HOLD / tail latency | **Worse, decisively.** Total lock-seconds fall 18.0 → 2.7 s, but the worst single stall goes 105 ms → 2,685 ms at N=480 and 237 ms → 10.1 s at N=960. It trades a bounded per-write hold for an O(store) one that grows forever. |

Four independent blockers on top:
1. **The trigger cannot fire.** The only fan-out signal that exists is the per-write
   region size, measured at 120 — the same signal already known not to fire. Detecting
   this needs a *store-level* signal, i.e. the quota that was declined.
2. **`build_index` structurally refuses mid-stream** (verified live: `ValueError:
   index 'inc' already exists (cursor at 14); build_index is for fresh builds`), and
   there is no teardown API anywhere.
3. **It requires quiescence** (`RuntimeError: concurrent writes ... retry when the
   store is quiescent`) — precisely the condition a write burst violates. It also takes
   no store lock at all, so making it safe mid-stream reintroduces the lock problem.
4. **★ The delta outbox loses every REMOVED.** Measured: incremental produced 185
   outbox rows (143 ADDED / 42 REMOVED) on a boolean schema; the rebuild produced 101,
   **100% ADDED, zero REMOVED**. Downstream consumers would never learn a revocation
   happened. **And §8.3 `verify_outbox_deltas` is blind to it** — it checks each pair's
   final action against BFS reachability, so a missing `REMOVED` is never examined.
   In an authorization system this is the fail-open direction.

**The answer that already exists: `ConnectedStore(sync=False)`.** `advance_index` is
NOT unconditionally inline — `store.py::ConnectedStore._write` calls it only when `self.sync`.
Measured at N=480: the async write phase is **1.31 s for 480 writes (2.7 ms/write, max
6.6 ms)** against 19.1 s / 105 ms max in sync — a **14.5× drop in write-path latency**,
with the closure work off the write path entirely. Lock-wise strictly better: writers
hold the source lock (`SchemaRecord` row), catch-up holds the graph store lock (`Store`
row) — different rows, so on PostgreSQL a catching-up worker does not block writers.
`catch_up(batch=k)` is a direct lock-hold knob (batch=8 → max 733 ms). The consistency
contract already exists and is pinned (`check(at_least=)` falls back to the always-fresh
set engine; `lookup` raises `LookupNotFresh` rather than serve stale enumerations;
`test_connectedstore_async.py::test_async_equals_sync_after_catch_up`). **This bounds
whose latency pays, not total work — which is exactly what "don't limit what can be
stored" asks for.**

Two further options, recorded not adopted: **rebuild-instead-of-applying-K-pending-
deltas** is a sound IVM amortisation with a measured crossover at **K\* ≈ 30–40** for
this store — a better idea than the per-write version and composable with async — but
it inherits blockers 2–4. And **routing hub-like workloads to the set engine** is the
strongest number of all (`rebuild` at N=960: **0.03 s vs 74 s**, zero closure rows),
consistent with `benchmarks/results/M2_FOLLOWUP_2026-07-15.md`. The honest framing:
*the hub topology is not expensive to STORE, it is expensive to materialise the CLOSURE
of — so don't materialise it.*

### Fixed here: the cap misreported itself as corruption through `ConnectedStore`

Found while measuring the above. `AdmissionRejected` subclasses `ValueError`, and
`src/zanzibar/connectedstore/apply.py::_apply_row` promotes every `ValueError` to
`InvariantViolation('... the log is admission-validated, so this is corruption or a
validity-parity bug ...')`. So a tuned-down cap surfaced as a corruption report — **the
exact opposite of what `src/zanzibar/graphindex/core.py`'s own raise-site comment says** ("not an
InvariantViolation, because nothing is corrupt"). The two comments contradicted each
other and neither was tested through the composed system (`tests/test_reg17_*` drove
only the raw `ReachabilityIndex`).

Fix: new `ClosureFanoutExceeded(AdmissionRejected)`, raised at the cap site and allowed
to escape `_apply_row`'s promotion. It is the one refusal family admission provably
cannot predict — every other family is a property of the tuple and schema, decided
before the row reaches the log, so promoting *those* is right. The real consequence is
now stated rather than disguised: **the cursor cannot advance past such a row until the
cap is raised.** Does not bite at the 100,000 default; bites the moment anyone follows
the cap's own error message and tunes it down.

**Corrected 2026-10-03b (`TK112`).** "Does not bite at the default" was false: granting
or banning a group of more than 100,000 members bites at the default. "The cursor cannot
advance past such a row" no longer holds either. Since 2026-10-03b the cap is a
SYNC-ADMISSION bound, and `ConnectedStore.catch_up` and the non-bulk `build_index` run
inside `ReachabilityIndex.fanout_cap_suspended`, which applies an over-cap row with a
warning. Its escape from `_apply_row` now goes through the common base `IndexResourceLimit`,
which also covers `PathCountExceeded` (`TK111`); that bound is never suspended. Decision:
`docs/tk111-stall-aware-freshness-2026-10-02.md` sec 7.

Sabotage (remove the escape, re-run `test_cap_through_connectedstore_is_a_refusal_not_a_corruption_report`):
```
E  zanzibar.graphindex.invariants.InvariantViolation: log row 13 (ADD) was rejected by the index --
   the log is admission-validated, so this is corruption or a validity-parity bug:
   closure fan-out cap exceeded: this edge would materialise 12 closure rows ...
```

---

## 2026-07-29b — `_any_residue_reference` / `_keys_referencing` MEASURED (`ZT-P5` bullet 6)

Both are complete `Residue` scans (select every residue row for the store, then
JSON-decode `neg` and `upos` per row) on every node-release path.
`_keys_referencing` became **unconditional** when the N3 leaf-kind elision was
withdrawn as unsound (`ZT-P0-1`, 2026-07-26). It had never been measured; the board
carried it as "unbenchmarked" and it was reachable only from inside a closed item's
residual list.

**Measured** (SQLite in-memory, paranoia off, `base: [user:*] / viewer: base but not
blocked`; residue rows scale with objects):

| residue rows | one scan | µs/row | per-remove (2 blocks/obj) | scan share |
|---|---|---|---|---|
| 25 | 0.35 ms | 14 | 13.1 ms | ~3% |
| 100 | 1.6 ms | 16 | 25.5 ms | ~6% |
| 400 | 6.8 ms | 17 | 26.7 ms | ~25% |
| 800 | 10.1 ms | 13 | — | — |
| 1600 | 22.2 ms | 14 | — | — |

**Verdict: the scan is cleanly O(R) at ~15 µs per residue row** (x1.98 per doubling
at the top end — linear, not worse). It is a *minority* term below ~1–2k residue
rows and becomes the *dominant* term above that; a full churn over R objects turns
quadratic past the crossover. Extrapolating the measured slope, a store with 100k
residue-bearing keys costs **~1.4 s per node release**.

**Scoping, so this is not over-read:** a `Residue` row exists only for a DERIVED
key carrying symbolic star coverage. R is the number of `(object, derived relation)`
pairs with a wildcard grant, not the number of tuples. Stores with no boolean
relations, or with only concrete grants, have R = 0 and pay nothing.

**Not fixed here.** The fix is the one `ZT-P0-1`'s own note named — *"replace the
full `Residue` scan with a real index rather than eliding it"* — i.e. a
node-id-keyed reference table maintained alongside `neg`/`upos`. That is an
algorithm change (gate + multi-seed fuzz + a Lean/CORRESPONDENCE look), not a
measurement, so it is recorded rather than smuggled in.

> **FIXED 2026-08-14** — `ResidueRef` landed; see the entry at the top of this file
> for the design, the re-measurement (the new lookup is FLAT in R), and the sabotage
> findings. The numbers in this entry are the *pre-fix* baseline and are kept as such.

**Instrument note, recorded because it is the house failure mode.** The first
*two* versions of this benchmark measured **nothing** and printed a perfectly
plausible table — 0 residue rows, timing only SQLite `SELECT` overhead on an empty
table, with a churn column that looked superlinear and meant nothing. The cause is
a real fact about the system worth writing down: **`neg` records subjects excluded
from a WILDCARD-covered population**, so a schema whose grants are all concrete
produces no residue rows at all (an excluded concrete subject is handled by simply
not writing the edge). It was caught only by adding a non-vacuity assert on the row
count — which is exactly what `docs/sabotage-procedure.md` demands of an
instrument, and which I added only after the first table looked believable.

---

## 2026-07-29 — the P3 edge-multiplicity blind spot, ADJUDICATED and closed

`CORRESPONDENCE.md` §7.2's finding of 2026-07-28 (filed UNADJUDICATED) is resolved.
No backend behaviour changed; the change is to the conformance seam and to two
docstrings that stated a correspondence which does not hold.

**The finding.** The Lean graph model's cascade re-enumerates edges it already holds
(`edgeHolders` reads the edge LIST; `admitEdge` has no presence test; `addEdge` conses),
so a derived edge's multiplicity compounds per cascade leg. Python does not. State-gate
projection **P3 compared edges as a SET**, so the difference was structurally invisible.

**What the investigation actually established** (each measured, not argued):

1. **Python's derived arm is capped at 1 by construction, not by luck.**
   `DeltaProcessor._reconcile_subject` writes a derived edge by a presence DIFF
   (`want_edge and not has_edge`), so re-deriving is a total no-op. Measured: all 18
   processor-written derived rows across `GRAPH_FRAGMENT` are `direct_edge_count == 1`.
   The filed text's "Python dedupes by node id" is true but is not the operative
   mechanism.
2. **The divergence is exactly co-extensive with the derived arm.** Of 171 compared
   edges: 153 untainted-arm agreeing EXACTLY (including `nary_union`'s genuinely
   non-unit 3-arm fan-in, 3 == 3), 18 derived-arm all diverging (Python 1, Lean 4 …
   **1013**). Zero set-level asymmetry — the pre-existing gate was honestly green.
   **The filed `1 → 2 → 4 → 8` understates it**: that is the single-candidate shape.
   > ⚠ **QUALIFIED 2026-08-08 by the `rewriteClosure` dedup leg.** "153 untainted-arm
   > agreeing EXACTLY" was true, and it was true *conditionally on no corpus being
   > reconvergent* — a condition nobody stated, because nothing measured it. The
   > untainted arm ALSO diverged on any schema with two rewrite paths from one tuple
   > to the same key (`lean=2 python=1`); the fragment simply contained no such
   > schema, so "the pre-existing gate was honestly green" meant green-on-the-shapes-
   > it-had rather than green-on-the-property. Two corpora now cover the shape and
   > the model dedupes. Counts in this item are the 2026-07-29 measurement over the
   > then-23-corpus fragment; the live figures are in `FINAL_REVIEW.md`'s generated
   > block. Detail: `formal/CORRESPONDENCE.md` §7.2 item 6,
   > `formal/history/PROOF_STATUS.md` 2026-08-08b.
3. **It is removal-inert**, so there is no modelled fail-open — but by ASSEMBLY, not
   by a theorem: derived edges are retracted only by filter-ALL (`removeEdgePair`),
   and the erase-ONE primitive's targets are untainted under a hypothesis
   `removeGateB` decides at runtime. Recorded as a caveat rather than glossed.
4. **A whole-set multiset compare was assessed and REJECTED.** It fails on 18 of 171
   edges for a declared model artifact and nothing honest makes it green short of a
   multi-session model change. Worse, **it would have reported green if done naively**:
   multiplicity died TWICE, first inside the Lean binary (`Cli.lean::canonJsonArr`
   de-duplicates) and again in the extractor's `set`, so a Python-side `Counter` alone
   would have read all-ones from Lean and compared nothing. That is the sabotage
   procedure's "instrument as broken as the subject" case, found before it bit.

**What landed.** P3 is NARROWED, not dropped:

* `Cli.lean` emits a new `edgeCounts` field (`edgeCountsJson`); `edges` is unchanged.
* `extractor.py::diff_states` compares `direct_edge_count`-weighted multiplicity
  EXACTLY on the untainted arm — in the 23-corpus state gate AND the ~257-store
  enumerated state gate. **This is net-new assurance**: 153 edges' multiplicity had
  never been compared by anything.
* the derived arm is golden-pinned per corpus
  (`formal/conformance/derived_arm_multiplicity.json`,
  `test_derived_arm_multiplicity_ledger`), so the artifact's shape is a checked
  quantity. This **supersedes the E-chain plan's §D.6 hand-probe**.
* the exemption boundary comes from the SCHEMA (`compute_taint`) and is cross-checked
  against `Edge.derived` (`_classify_edges`), so a corrupted flag cannot move it.
* two docstrings corrected: `ReconcileDiff.lean`'s "list multiplicity ==
  `direct_edge_count`" and `Cli.lean`'s dedup justification both asserted a
  correspondence that fails on the derived arm.

**Sabotage evidence** (procedure per `docs/sabotage-procedure.md`; literal output):

| # | sabotaged | observed |
|---|---|---|
| 1a | `Cli.lean` `edgeCountsJson` emits count `1` (i.e. someone reuses the de-duplicating `canonJsonArr`) | `edge MULTIPLICITY (untainted arm, P3) ('user','alice','...','') -> ('doc','d1','any_of',''): lean=1 python=3` + `ANTI-VACUITY: … 18 row(s) (0 with lean multiplicity > 1)` |
| 1b | `extract_sql_state` weights by `1` instead of `direct_edge_count` | same untainted-arm line, `lean=3 python=1`; **exactly one** test fails, `nary_union` |
| 2 | `derived_relations` returns `frozenset()` | `AssertionError: P3 edge classification disagreement (schema taint vs Edge.derived)` |
| 3 | one golden value `13 → 12` | `[boolean_exclusion] user:alice#.../ -> doc:d1#viewer/: golden=[12, 1] observed=[13, 1]` |
| 4 | **subject-side:** drop `_reconcile_subject`'s presence guard (`if want_edge:`) | `PYTHON derived-arm direct_edge_count is no longer uniformly 1: {'nary_union_derived4:…': 4, …, 'two_stratum_cascade:…': 4}` |
| 5 | ledger floor `18 → 19` | `ANTI-VACUITY: … observed 18 row(s) (18 with lean multiplicity > 1); floors are 19/18` |
| 6 | remove `edgeCounts` from `stateJson` | `graph-state output shape unexpected: keys=['edges', 'residues']` |
| 7 | `MIN_CONF_ALL/REST` `465/369 → 466/370` | `FAIL: formal/conformance/ collects only 465 test(s); the gate floor is 466` |

Note sabotage 1b's shape: it fails on **exactly one** corpus, the only one with a
non-unit untainted multiplicity. That is the check having precise content rather than
being a blanket assertion — and it is why `nary_union` must not lose its three-arm
fan-in.

**A near-miss worth recording, because it is the house failure mode pointed at me.**
`diff_states` gained a `tainted` parameter. I first gave it a `None` default with a
docstring saying "used by nothing in the gate" — i.e. a doc warning where the repo's own
procedure demands a mechanical refusal — then made it REQUIRED. That change immediately
exposed a SECOND call site I had missed,
`test_conformance_state.py::test_residue_rich_corpus_is_really_rich`, which had been
silently getting the pre-2026-07-29 set-only comparison. Two lessons, both already in the
house rules and both re-learned the hard way: (1) **the mechanical refusal earned its
keep within minutes** — with the default left in place that call site would have kept
comparing blind, at full green, which is precisely the blind spot this entry closes;
(2) **I did not re-run the suite after the signature change**, so my earlier "all ten
phases green" was true of the tree as it stood when measured and NOT of the tree after
the next edit. Re-run after the last edit, not after the last interesting edit.

**Left open, deliberately.** The faithful model fix is to mirror the presence diff in
`reconcileKeyDR`'s fold guard; it ripples through the edge-characterisation and
settledness stacks and was not attempted. **Do not instead make `admitEdge` reject a
present edge** — that global version breaks the untainted arm, which is load-bearing for
`untOccCount`/erase-one removal and is now checked. A second, opposite untainted-arm
divergence (model `rewriteClosure` does not dedupe where `RuleSet.apply` does) is
recorded in `RemoveOccCount.lean`'s header; **no corpus exercises it today** — all 153
untainted comparisons agree — and the new compare is what would catch it if one did.

---

## 2026-07-07 — P0 recon findings (spec-fact vs repo-fact)

Baseline: **309 passed in 42.12s** (full suite, green, commit `32ebcf4`).
Compile snapshots for all 6 pure-union fixtures captured in
`tests/snapshots/compiled_ruleset/` (boolean fixtures skip until the P7 flip).

Facts verified against the repo, with deviations from the spec text noted:

1. **Count invariant exact form** (spec §2 "match the core's actual count asserts"):
   `indirect_edge_count >= direct_edge_count` and `indirect_edge_count > 0` per
   persisted row (`src/zanzibar/graphindex/models.py::Edge.indirect_edge_count`, checked by the I1 clause
   of `src/zanzibar/graphindex/invariants.py::check_invariants`); zero-reachability rows are deleted,
   not persisted. I1 uses this form.

2. **`LookupResult` field names** (spec §6 says "concretes"/"markers"): actual fields
   are `node_ids: set[int]` and `markers: set[tuple[str, str, str]]` — markers are
   **3-tuples** `(type, predicate, variant)` with variant ∈ {'any','all'}
   (`src/zanzibar/graphindex/wildcard.py::LookupResult`), not 2-tuple shapes. Residue `stars` rendered as
   markers will use variant `'any'` (subject-side coverage). `excluded_node_ids` is
   added in P5 as specced (additive, default empty).

3. **Oracle surface** (spec §8.4 implies parity over lookups): the oracle is
   **check-only** (`tests/oracle.py::Oracle.check` is its whole surface) — no
   lookup/lookup_reverse/add/remove; it is
   stateless and rebuilt from the raw-tuple multiset per comparison. ParityEngine
   therefore asserts *check*-parity 3-ways (oracle + set engine + graph) and
   lookup-parity only between the two live engines. This matches the existing matrix
   harness, which also compares checks only.

4. **No backend has `load_schema`** (spec §8.4 lists it in the common op API): every
   backend takes its schema at construction (`SetEngine.__init__`,
   `make_wildcard_index(schema_info)`, `Oracle(schema, tuples)`). ParityEngine keeps
   construction-time schema loading; `load_schema` exists on ParityEngine itself as
   the constructor argument, not as a retrofit onto the backends.

5. **`check` today is ≤4 *separate* SQL point reads**, not one round trip
   (`src/zanzibar/graphindex/wildcard.py::WildcardIndex.check` → `core.check_reachable_by_id` per probe). The
   single-round-trip consolidation is P5 work as planned, not a present fact.

6. **`backfill()` precedent is idempotent but NOT chunked** (spec §5.5 says "chunked,
   idempotent, mirroring the wildcard backfill precedent"): `wildcard.py::WildcardIndex.backfill`
   loads each shape's concrete list in one query. The new derived-relation backfill
   will chunk by object node; the *idempotency* pattern (presence-guarded writes) is
   the part actually mirrored.

7. **Filters do not rewrite and are first-match today**
   (`src/zanzibar/schema/rules.py::RelationalTriplePattern`): Filters are pure admission gates (first match
   admits the raw triple, then `break`); all rewriting is Rule-driven and all-match.
   `Filter.rewrite_relation` (spec §3.3) is a new field with default `None`;
   `RuleSet.apply` keeps the existing first-match admission path for pure-union
   relations **unchanged** (byte-identity gate) and adds the all-match fan-in
   expansion only for triples admitted by rewriting Filters.

8. **`.` is currently a legal identifier char everywhere** (`IDENTIFIER_CHARSET`,
   `src/zanzibar/schema/errors.py::IDENTIFIER_CHARSET`), and the DSL parser never runs the
   write-validators, so
   relation *declarations* are entirely unvalidated today. The §3.2 lexical lock
   ("schema declarations reject `.` in relation names") is enforced at parse time in
   P2 — a new check in the schema parser, not a change to tuple-side validation
   (entity names keep `.`; fixture data like `domain:example.com` stays legal).

9. **Spec-citation numbering in code comments**: existing code cites "spec §N" against
   `wildcard-materialization-spec.md` / `set-engine-spec.md` (per CLAUDE.md, the
   set-engine spec). New code citing the boolean spec says "boolean spec §N" to avoid
   aliasing.

10. **MemberSet fold is module functions, not operators** (spec §5.3 "lift the fold
    rules/table, not the type"): the star fold to lift is exactly
    `a.stars | b.stars` (union), `a.stars & b.stars` (intersection),
    `a.stars - b.stars` (exclusion) — `src/zanzibar/setengine/memberset.py::union` / `::intersect` /
    `::subtract`, each handing the folded stars to `::_normalize` — over
    plain `frozenset[tuple[str, str]]`. `neg` is never folded there (it is
    renormalized against interner-backed populations); the processor computes `neg`
    per spec §5.3 step 2 instead. Nothing bitmap/interner-coupled is imported.

11. **`parse_openfga_schema(schema, object_wildcard_shapes=...)` is the compile
    entrypoint** (spec §3.4 calls it `compile_schema(ast, schema_info) ->
    CompiledSchema`). Kept: the existing entrypoint name and pipeline
    (`parse_schema_ast` → `derive_schema_info` → `compile_ruleset`), extended to
    return a `RuleSet` that additionally carries the compiled boolean artifacts
    (namespace map, plans, leaf_owner, dependents, strata). Names adapted to repo
    convention; contents as specced.

---

## 2026-07-07 — P1 (verification foundation)

1. **Paranoia wiring mechanism** (spec §8.1 *(adapt)*): SQLAlchemy session events.
   `zanzibar.graphindex.invariants.install_paranoia(session, store_id, schema_info)` listens on
   `before_commit` (flush + check inside the transaction; `InvariantViolation` aborts
   the commit) and `after_commit` (re-check in a fresh `Session` on the same bind).
   Wired on by default in `tests.wildcard_helpers.make_wildcard_index` — i.e. every
   test that builds a graph store now runs under paranoia (`paranoia=False` opt-out
   for benchmarks and for tests that corrupt state on purpose).

2. **ParityEngine parity scope** (spec §8.4): per-op parity is *check*-parity
   (unanimous accept/reject + full-grid check vs the oracle). `lookup` /
   `lookup_reverse` are served by the richest live backend without per-op
   cross-assertion, because the oracle is check-only (P0 finding #3) and the two live
   engines use different id spaces; lookup correctness stays pinned by its dedicated
   tests and P5 adds the derived-lookup ones. Grid: universe (names seen in applied
   ops) ∪ ghosts ∪ `'*'`, subjects from Direct restrictions, deterministically
   sampled above a cap.

3. **ParityEngine is additive, not a retrofit**: existing matrix/property tests keep
   their own harnesses (they are the pinned artifact P7 flips); ParityEngine drives
   the handwritten scenarios + new random walks, and is the default engine for all
   *new* phase tests going forward. Suite-wide paranoia comes via
   `make_wildcard_index` (see #1).

4. **Façade rejection-family fix** (validity parity, frozen): `WildcardIndex.
   remove_tuple` leaked `KeyError` when an endpoint node never existed, while the set
   engine and `ReachabilityIndex.remove_edge` reject the same op with `ValueError`.
   Surfaced by ParityEngine's unanimity assert; fixed by translating `KeyError` →
   `ValueError('Non-existent edge cannot be removed')` in the façade, matching
   core.remove_edge.

---

## 2026-07-07 — P2 (compile)

1. **⚠ Decision-15 override: derived-tupleset TTUs are SUPPORTED, not rejected.**
   Decision 15 rejects "a `TTU` whose *tupleset* relation is derived", but the §0
   **frozen** acceptance event requires `demorgans_law_1.fga` to flip 4-way — and that
   fixture is built on three such TTUs (`required_by from non_labels`,
   `assigned from matchable_conds`, `granted from matched_roles`). Frozen list beats
   the decision list, so the shape is implemented as a fourth plan-leaf kind,
   `PDerivedTuplesetTTU`: evaluation enumerates candidate parents from the *subject's
   own target edges* plus a residue scan keyed by the tupleset relation — data-bounded,
   never universe-bounded, so the cost-model row ("symbolic write: data-bounded") is
   preserved. New compile artifact `target_feeders` routes deltas on the (possibly
   untainted) target relations into the processor. The decision's underlying fear
   (object-star-shaped parent sets) is real but answerable: ghosts/star-covered parents
   contribute no members under strict ∀⇒∃ because they hold no target tuples.
   **If the rejection was intentional and demorgans_law_1 was meant to stay 3-way,
   say so — the plan-node + feeder wiring is cleanly removable.**

   **Resolved 2026-07-13 — KEEP (owner decision).** Avery confirms the decision-15
   override stands: derived-tupleset-TTU support is retained and `demorgans_law_1`
   stays 4-way (not reverted to 3-way). Consistent with P5 #1 below, which corrected
   this path's semantics (TTU parents are STORED tupleset tuples) rather than removing
   it — the plan-node + feeder wiring stays.

2. **`Filter.rewrite_relation` is a subclass** (`RewriteFilter(Filter)`), not a new
   field on `Filter`: keeps pure-union compile output (and its P0 snapshot reprs)
   byte-identical. Mechanism-only change; behavior as specced (§3.3).

3. **Namespace keys are `(object_type, predicate)`**, not bare predicate strings
   (§3.4 says `dict[predicate_str → Family]`): the same relation name may be tainted
   on one type and plain on another (`demorgans_law_2.fga` declares `_all_users` on
   two types), and node identity in the store is `(type, name, predicate)`. One dict
   hit either way.

4. **Boolean compilation is opt-in until P7** (`parse_openfga_schema(...,
   enable_boolean=False)` default): compile capability lands green in P2 while the
   default path still raises `UnsupportedByGraphIndex`, because a graph backend that
   compiles boolean schemas but has no delta processor yet would answer derived checks
   wrongly (ParityEngine auto-joins the graph on compile success — the P7 seam).
   P7 flips the default and replaces the refusal tests; until then they stay green.

5. **Added scope restriction (beyond decision 15): wildcard userset restrictions over
   derived relations (`[T:*#P]` with P tainted) are rejected** with a loud
   `UnsupportedByGraphIndex`. Star coverage of `T:*#P` composes through *residue*
   stars of every instance, which the leaf-probe star fold cannot see (needs
   symbolic composition through residues — same hook family as object wildcards on
   derived). No fixture or OpenFGA-standard schema uses this shape; the set engine
   still handles such schemas 3-way.

6. **Indexed dispatch preserves list order across buckets** (position-tagged merge),
   so pure-union first-match admission is provably byte-identical; verified by the P0
   snapshot suite plus the unchanged 330 green tests.

7. **Leaf indexes count both closure-leaves and userset storage leaves** in one
   pre-order sequence (§3.2 says "closure-leaf positions"; tainted userset
   restrictions also need a persisted family for their raw tuples, so they draw from
   the same counter — deterministic and collision-free either way).

8. **Derived-dependency cycles raise `ValueError`** (naming the cyclic keys), not
   `UnsupportedByGraphIndex` — §3.4 reserves the latter for decision-15 scope
   rejections. Cyclic boolean schemas stay set-engine-only permanently.

   > **2026-12-08 (`TK-312`, `DEC-25`) and 2026-12-09 (`TK-320`, `DEC-29`), appended; the
   > sentence above is as of 2026-07-07.** "Stay set-engine-only permanently" no longer holds:
   > a POSITIVE derived cycle compiles (SCC least fixpoint), and a cycle through `but not` is
   > refused by the parser (`TK114`) or by `boolean.py::_stratify` on EVERY backend, the
   > standalone `SetEngine` included. No schema family is set-engine-only any more.

---

## 2026-07-07 — P3 (models + outbox)

1. **Residue `stars`/`neg` are JSON text columns**, not a JSON list + roaring-bitmap
   bytes (§4's sketch): graph node ids are plain autoincrement ints and residues are
   per-object small, so JSON keeps the column debuggable and avoids coupling the graph
   backend to pyroaring. Layout was explicitly *(adapt)*; uniqueness
   (`store_id, object_node_id`), the relation index, and `version` are as specced.

2. **Write-path return type is now `None`** (`add_edge`/`remove_edge`/`remove_node`/
   `add_tuple`/`remove_tuple`): flips go to `DeltaOutbox` inside the transaction.
   Back-compat drain: `zanzibar.graphindex.outbox.drain_deltas(session, store, after_id)` +
   `outbox_watermark`. `PermissionDelta` survives as the drained value type.
   Delta-consuming tests migrated to watermark+drain; stream equivalence pinned by
   `tests/test_outbox.py::test_outbox_stream_matches_legacy_flips` (order included).

3. **`Edge.derived` is written by the façade's processor context** (`processor_writes`
   flag → `ReachabilityIndex._writing_derived` around the direct-edge update), set on
   direct-count increase, cleared when the direct count retires. Equivalent to I5's
   "incoming direct edge on a derived-public family" because exclusivity (P2) already
   guarantees only the processor writes those.

4. **Delta-scoped verification cost**: wired into paranoia's `before_commit` (per-
   transaction range from the last committed watermark; BFS over direct edges per
   affected pair). Full suite 60s → 110s with it on everywhere — accepted while
   prerelease per §8.1; `paranoia=False` opts out (benchmarks).

---

## 2026-07-07 — P4 (delta processor)

1. **Outbox rows denormalize their endpoints** (type/name/predicate captured at
   emission): implicit-node GC can delete an endpoint's node row *inside the same
   transaction* (e.g. removing a subject's last tuple), and the §5.2 delta→key mapping
   must still resolve the flip. Ids alone would leave unmappable rows and stale
   residue-neg ids (an id-reuse hazard under SQLite rowid recycling). A delta whose
   subject node is already gone maps to a *full-object* reconcile so the neg recompute
   prunes the dead id.

2. **Derived-public nodes are pinned non-implicit**: they anchor `Residue` rows
   (star-only objects legitimately have residues with zero edges), and implicit GC on
   the last derived edge's removal would orphan the residue.

3. **§5.2 gap fixed — tupleset-tuple deltas**: a new/removed *tupleset* tuple of a
   `PDerivedTTU` (e.g. `doc:d1 parent doc:d2` under `inherited: viewer from parent`)
   changes the parent set but maps to no key under §5.2's enumeration. New compile
   artifact `tupleset_feeders` routes those deltas to the dependent on the same
   object; `target_feeders` also covers mixed-type untainted TTU targets.

4. **Canonical edge representation (order-independence)**: a derived edge exists iff
   eval-true AND NOT star-covered; star-covered subjects are answered exclusively by
   the residue (`neg` iff expr-false). Without the covered-⇒-no-edge half, a subject
   holding transient concrete support kept its edge across op orders that never
   re-audited it, breaking permutation invariance and the "star-only members: zero
   edges" space rule. Same read semantics, deterministic rows.

5. **§5.3 step-2 neg candidates pull the neg sets of ALL derived-leaf kinds**
   (computed, userset, ttu, tupleset-ttu) — exclusions propagate up strata through
   residues; the ttu case is what makes `inherited`'s neg inherit `viewer`'s
   exclusions on the tupleset parent.

6. **No revisit guard needed in the evaluator**: the compiled plans evaluate against
   persisted lower-stratum state only (edge probes + residues) — there is no recursive
   eval path to guard. The §5.3 guard's intent (a corrupted store must fail loudly,
   never spin) is carried by the cascade's quiescence check and the hard-fail cycle
   guard on derived writes (`InvariantViolation`, not a rejection).

7. **Cascade rounds process every mapped key per round** (spec §5.1's own structure),
   ordered by stratum inside a round; residue-version bumps are carried in-memory to
   the next round's key set (they emit no outbox rows). Quiescence is asserted after
   `len(strata)` rounds.

---

## 2026-07-07 — P5 (reads)

1. **⚠ TTU semantics correction (oracle-pinned): parents are STORED tupleset tuples,
   never computed membership.** The oracle's `tests/oracle.py::Oracle.check.ttu_leaf` iterates
   raw tuples with `tup.relation == tupleset_rel` — authentic Zanzibar semantics. My
   P4 derived-tupleset-TTU enumerated *computed* members of the derived tupleset,
   which disagreed with the oracle on demorgans_law_1 (caught by the P5 grid-parity
   walk). Consequence: a derived tupleset with no Direct restrictions can hold no
   stored tuples, so its dependent TTUs are constantly empty — exactly the oracle's
   answer (demorgans_law_1's `unmatchable_conds`/`matched_roles`/`matched_users` are
   ∅ by construction; the fixture's live semantics are in `non_labels` and
   `matchable_conds`). This also retro-simplifies the decision-15 override: no
   residue-scan parent enumeration exists; `target_feeders` fan-out uses the entity's
   stored tuples on the tupleset's storage leaves.

2. **Storage leaves are split from routed leaves**: Direct restrictions of a derived
   relation always compile into their OWN leaf (marked `storage=True` on
   PClosureLeaf/LeafSpec/LeafFamily), never merged with Computed/TTU references in
   the same pure subtree. Rule-routed edges on a shared leaf would otherwise be
   indistinguishable from raw stored tuples, corrupting TTU parent sets (the bug the
   grid walk exposed). Affects derived compile only; pure-union output remains
   byte-identical.

3. **`tupleset_parents` uses DIRECT incoming entity edges** on the tupleset node (not
   closure reachability): a member of a granted userset is not a tupleset parent.
   Note: rule-routed members of an *untainted* tupleset relation still count as
   parents (the pre-existing pure-union TTU-rule behavior); the oracle counts raw
   tuples only. No fixture exercises the difference; noted as a latent gap in the
   pure-union path, not introduced here.

   **Resolution (2026-07-13, fixture added — `tests/test_pure_union_ttu.py`).** The
   gap is **unreachable on the graph; closed as benign.** For rule-routed members to
   land on a tupleset node the tupleset relation would need a Computed/TTU arm (a
   rewrite rule only ever lands edges on the relation it *defines*, `_rewrite_rule` /
   `_emit_expr`), but `_validate_ttu_tuplesets` (src/zanzibar/schema/) **rejects** any
   untainted tupleset that is not directs-only with `UnsupportedByGraphIndex`. So the
   only untainted tuplesets that compile receive raw stored edges exclusively, and
   `tupleset_parents` cannot see a rule-routed member — the over-granting shape never
   materializes. The fixture pins this three ways: the graph *rejects* the rule-routed
   schema at compile time (both `enable_boolean` paths); the set engine and oracle
   (stored-only) *accept* it and agree it does **not** grant `can_read` through the
   rule-routed `backlink` arm (no over-grant), while a genuinely stored `linked` tuple
   does grant; and on the compilable directs-only sibling all three backends agree
   pointwise. No backend fix was needed — the guard already adjudicates to the
   oracle/Zanzibar stored-parent semantics.

4. **Untainted `check` consolidation counts**: node-id resolution (≤2 concrete
   lookups; w-ids cached) stays separate from the single edge-probe statement
   (`tuple_(subject_id, object_id).in_(keys) ... LIMIT 1`), per the spec's own
   description. The statement-counter test asserts exactly one edge statement per
   check (zero allowed on a no-key miss).

5. **`lookup_reverse` on derived relations returns the canonical representation**:
   star-covered members appear via markers + `excluded_node_ids` (never enumerated,
   and they hold no edges by the P4 canonical rule); `node_ids` carries only
   uncovered concrete members.

---

## 2026-07-07 — P6 (new-state invariants + backfill)

1. **I7 lineage is per residue ROW**, keyed `(row id, object_node_id)` with absent
   keys pruned each check: empty residues are deleted (spec §4), so a legitimate
   delete-then-recreate restarts at version 1 — the §8.2 wording ("checker keeps
   last-seen versions in memory") tripped on cascades whose intermediate rounds
   emptied a residue that a later round refilled (caught by the demorgans_reverse
   parity walk under paranoia). In-place regressions on a live row still fail.
   Residual corner: SQLite rowid reuse of a just-deleted max-id row for the same
   object could mask one regression — accepted for a prerelease checker.
   *(Correction, review round: this claim was wrong — the corner produced a FALSE
   POSITIVE (a legitimate same-transaction recreate reusing the max rowid would trip
   I7 and abort the commit), not a mask. Fixed: version-1 rows always restart their
   lineage; the residual blind spot is now an in-place regression to exactly 1.)*

2. **I9 wiring**: `audit_fixpoint` (all live keys — the paranoia dose) runs per-op in
   the P5/P7 parity walks and per scenario in the processor tests, not inside every
   `session.commit()` — it needs a processor instance, which the commit hook doesn't
   have; the per-commit paranoia layer covers I1–I7/I10–I12 plus §8.3.

3. **I8**: stratification acyclicity is compile-time (`_stratify` raises); the
   runtime re-assert is the cascade's quiescence check, which fails loudly if the
   strata bound is ever wrong.

4. **Backfill enumerates positive leaf families + the public family** per key
   (subtrahends never generate candidates), chunked and idempotent; residue-only
   objects are covered because derived-public nodes are pinned non-implicit (P4).

---

## 2026-07-07 — P7 (matrix flip — THE ACCEPTANCE EVENT)

**Boolean fixture stores run 4-way** (`boolean_wildcards.fga` in the randomized
matrix; the `demorgans_*` trio pointwise across every relation): graph (delta-
processor-maintained, I9-audited per op) · oracle · set engine under both `SetOps`,
unanimous accept/reject, identical checks over the same grids as before. Suite:
411 passed, 0 skipped.

1. **`enable_boolean` defaults flipped to True** in `compile_ruleset` and
   `parse_openfga_schema`; `enable_boolean=False` keeps the historical refusal
   reachable (one test pins it). Refusal tests replaced with compile-success +
   plan-shape assertions (test_schema_ast, test_schema, test_integration).

2. **Set-engine cycle parity now covers boolean schemas**: `compile_ruleset`
   succeeding means `SetEngine._ruleset` exists, so its flow-graph reproduces the
   graph's raw-write edge set (leaf-routed) and both backends reject the same data
   cycles — required for 4-way unanimity. Schemas the graph still refuses
   (decision-15 scope, cyclic derived deps → the new `except (UnsupportedByGraph
   Index, ValueError)`) degrade to no-cycle-rejection as before.

3. **Derived check with a `'*'` object answers False** without node resolution
   (decision 15: no object-star state can exist on a derived relation) — the grid's
   star-object queries surfaced that `_get_concrete` would otherwise reject the
   reserved name.

4. **Compile snapshots now cover boolean fixtures too** (they compile, so the P0
   golden gate extends to them automatically).

5. **Latent graph-vs-oracle divergence NOT introduced here (pre-existing)**: rule-
   routed members of an *untainted* TTU tupleset count as parents in the graph's
   rewrite semantics but not in the oracle's raw-tuple semantics (P5 entry #3). No
   fixture exercises it; the 4-way matrix pins all shapes that are exercised.

---

## 2026-07-07 — P8 (hypothesis campaign)

1. **The ParityEngine is the machine's oracle**: rather than re-implementing per-op
   assertions, both the property layer and the `RuleBasedStateMachine` drive
   ParityEngines, which already assert unanimity, I12, full-grid oracle parity,
   paranoia (I1–I7/I10/§8.3), and the graph's I9 audit on every accepted op.

2. **Schema strategy**: relations generated in topo order over a fixed `user`/`doc`
   universe with a `parent` tupleset — stratifiable by construction, exactly as §9
   prescribes; cyclic boolean schemas asserted separately as compile rejections.

3. **CI profile**: `max_examples=12`, `stateful_step_count=8`, `deadline=None`
   (each example spins up 3–4 full backends); `HYPOTHESIS_PROFILE=deep` gives
   120/25 for local/nightly runs.

4. **The deep profile found two real bugs** (CI profile was green; §11-P8's "fixes may
   reopen earlier phases" happened exactly as predicted). Both shrunk, triaged, fixed,
   frozen as named regressions:

   * **Pinned public-node leak** (`test_add_then_remove_restores_row_multiset` +
     `test_cascade_replay_from_zero`): derived-public nodes are pinned non-implicit
     (P4, residue anchoring), so add-then-remove left an empty pinned node behind,
     breaking exact row-multiset restoration. Fix: the processor GCs its own public
     node once neither residue nor edges remain (`_gc_public_node`; refcount 0 ⇒ no
     closure rows can reference it). Frozen:
     `test_processor.py::test_regression_public_node_gc_on_add_remove`.
   * **Duplicate-raw-add divergence** (stateful machine): adding the SAME raw tuple
     twice then removing once left the graph's ref-counted edge at count 1 while the
     set engine/oracle (raw tuples are a SET; RelationTuple unique) dropped it — a
     pre-existing pure-union divergence no pool ever exercised (matrix pools filter
     `raw not in present`). The graph core stays ref-counted (two *different* raw
     tuples may rewrite to the same derived edge — counts are load-bearing there);
     idempotence belongs at the raw-tuple API boundary, implemented in
     `ParityEngine._apply`. Frozen:
     `test_parity_engine.py::test_regression_duplicate_raw_add_is_idempotent`.

   Deep-profile status after fixes: all property tests + the stateful machine green
   at `max_examples=120` / `stateful_step_count=25`. Final suite: 425 passed.

## 2026-07-07 — P9 (docs)

README: boolean-operators section rewritten (both backends), rewrite-table rows
updated, memoization-spectrum + cost-model tables reflect derived predicates and the
outbox, new "Booleans in the graph index" section with the honesty notes (write
amplification multiplicative in strata depth; symbolic-write full-object reconcile
cost; TTU stored-tuple semantics; paranoia ~2× suite time), non-goals updated
(boolean-in-graph delivered; async workers/pruning/residue-GC hooks listed).
CLAUDE.md: layout notes for processor/outbox/invariants, compile-layer description,
4-way matrix + ParityEngine + paranoia + hypothesis testing conventions, derived
gotchas, spec pointer now names `graph-boolean-ivm-spec.md` (the earlier two spec
files were removed from the working tree by the author; noted as living in git
history).

---

## 2026-07-07 — connected-store round, S4 (build_index)

**P6 backfill enumeration gap found and fixed** by the built-vs-live equivalence
test: `_live_keys_of` discovered objects via leaf *families* only, so derived
relations with no storage family of their own — TTU-only (`inherited: viewer from
parent`) and computed-only (`approver: viewer`) shapes — were never reconciled by
`backfill()`/`audit_fixpoint` (live maintenance reaches those objects via
dependents-invalidation, so the gap was invisible until an offline build). Fix:
enumeration now follows what non-storage derived leaves *read* — the tupleset-tuple
family for `derived-ttu`, the referenced relation's live keys for
`derived-computed`/`derived-tupleset-ttu` (strictly lower stratum ⇒ recursion
terminates). P6's own backfill test had only closure-leaf relations, which is why it
passed.

---

## 2026-07-07 — connected-store round, S7 (concurrency & stale reads)

Three findings, all product-relevant:

1. **Cursor lost-update**: two concurrent appliers could read the same cursor value
   before either committed and double-apply log rows onto ref-counted state.
   `advance_index` now takes the index store's write lock (`_lock_store`) **before**
   reading the cursor and re-reads it fresh — FOR UPDATE on PostgreSQL/MySQL; on
   SQLite the database write lock + caller retry-on-busy give the same serialization.

2. **W-id cache cached misses**: the wildcard façade cached `None` for absent w
   nodes, invalidated only by the session's own writes — sound single-session, wrong
   for a replica reader (another session creates the w node; the reader's probes
   stay off forever). Misses are no longer cached; positive ids remain safe (a GC'd
   w node had no wildcard state left, so a dead-id probe is correctly False).
   `ConnectedStore.refresh()` is the replica poll API: fresh snapshot + rebuilt
   evaluator + cleared w-id cache.

3. **pysqlite defaults tear snapshots** (the spec §1.8 caveat, met in practice):
   SELECTs run in autocommit, so multi-statement reads straddle commits. The
   concurrency tests install the SQLAlchemy-documented workaround
   (`isolation_level=None` + BEGIN on the `begin` event) and `journal_mode=WAL` —
   snapshot-isolated readers that never block the writer, the honest local
   simulation of primary-write/replica-read.

---

## 2026-07-07 — external review round (triage + fixes)

An external code review raised seven issues; verified against the code, five were
real (two with wrong details), two were by-design/documentation items. All
addressed:

1. **Cross-session freshness-token gap (real, the important one).** The
   `at_least` fallback consulted the set engine's in-memory state, which is only as
   fresh as its last rebuild — a write committed after a reader opened was not
   honored by that reader's tokened reads. (Our own S7 test masked it: the reader
   opened *after* the write.) Fix: `TupleSource.evaluator_watermark` tracks exactly
   what the in-memory evaluator reflects; a tokened read whose token exceeds it
   rebuilds on demand (the honest cost: one rebuild per stale tokened read), and if
   the token is *still* not visible — the session's read snapshot predates the
   write — raises `StaleRead` rather than silently serving stale under an explicit
   freshness demand. Rollback paths reset (not max) the watermark so a discarded
   token can never overstate freshness.

2. **`lag()` materialized every pending row (real).** Now a `SELECT COUNT(*)`.

3. **Pure-union TTU divergence (real, previously logged as latent; now closed).**
   An *untainted* TTU tupleset with computed/rewritten arms would let the graph's
   TTU rule propagate rewrite-derived members that the oracle and set engine
   (stored-tuple semantics) never see. Fix: compile-time rejection
   (`UnsupportedByGraphIndex`, "stored tuples only") — exactly how OpenFGA
   validates its models. Derived (tainted) tuplesets are exempt: their storage
   leaves already isolate raw tuples. Fixture scan confirmed every untainted
   tupleset in the repo is Direct-only, so nothing existing was rejected.

4. **`remove_node` dangling-edge worry (speculative — the counting theorem +
   `_lock_store` + I1's missing-node check cover it).** Hardened anyway with a
   cheap in-transaction post-condition: any edge row still referencing the deleted
   node fails loudly instead of persisting a ghost.

5. **I7 rowid corner (reviewer right, our log wrong).** The corner was a false
   positive, not a mask — corrected above and fixed in code (version-1 lineage
   restart).

6. **Façade multigraph semantics (by design).** `WildcardIndex.add_tuple` is
   deliberately ref-counted (rewrite fan-in requires it: two different raw tuples
   may derive the same edge and must retire independently); set-semantics
   idempotence lives at the raw-tuple boundary (`TupleSource`, harness adapters).
   Now documented loudly on the method itself.

7. **`is_valid_identifier` naming (fair nit).** Docstring now states the sentinels
   (`'*'`, `'...'`) are admitted positionally by `_require`, never by the charset
   predicate.

---

## 2026-07-08 — external review round 2 (triage + fixes)

Two claims; one confirmed, one half-right:

1. **`_find_leaf_node` crash on derived-userset leaves (CONFIRMED).** The helper
   only knew TTU node kinds, so a FULL reconcile of any plan holding a tainted
   userset restriction (`[T#P]` with P derived) died with "plan node not found".
   The reviewer's diagnosis of the blind spot was exact: no fixture places a
   tainted userset inside a plan, and the cheap per-subject path masked the naive
   repro — the trigger is any full reconcile (symbolic delta, dependency
   invalidation, `audit_fixpoint`, `backfill`). Fixed (userset leaves match on
   their storage predicate); the previously-unexercised PDerivedUserset path is
   now covered end-to-end against the oracle, including the three-relation
   invalidation chain (`gblocked` → `member` → `banned` → `viewer`) both ways.

2. **`WildcardIndex.remove_node` missing (half-right).** The quoted "docstring" is
   actually `wildcard-materialization-spec.md` §remove_tuple — a spec-mandated
   façade API that was never implemented; that part stands, and it now exists
   (bridge-strip first, derived-exclusivity guard, KeyError→ValueError parity).
   The claimed SYMPTOM was empirically refuted: core `remove_node` retires bridge
   edge rows fine via the count math (no dangling rows, no post-condition trip).
   The *actual* value of strip-bridges-first, which the review missed: the core's
   node-removal shortcut doesn't decrement neighbour reference counts, so façade-
   level bridge removal keeps w-node refcounts honest and lets an orphaned w node
   be implicit-GC'd instead of lingering with a stale count. (The general
   neighbour-refcount staleness of core `remove_node` is pre-existing and remains
   — noted as a core wart; it affects only GC eagerness, never reachability.)

---

## 2026-07-08 — blind self-audit (7 fresh-context agents; consolidated fixes)

Seven agents audited the code blind (oracle, set engine, graph core, wildcard
façade, processor, schema layer, connected store). Findings triaged to 7 CRITICAL
+ 12 HIGH confirmed; everything below is fixed and pinned in
`tests/test_blind_audit_regressions.py` (plus suite-local additions). Four were
**semantic decisions**, flagged for veto:

**D1 — `'*'`-subject queries are flow-through (SEMANTIC CHANGE).** Live 3-way
divergence: for a star that reaches a relation only *through a granted userset*
(`user:*` member of `group:g`, `g#member` granted viewer), the graph answered True
while oracle + set engine answered False ("per-branch only"). Per-branch was
structurally unimplementable in the graph (the closure cannot distinguish how the
star arrived), and the flow-through reading is a literal-subject treatment (`user:*`
is a subject like any other; membership composes). [Corrected 2026-10-13: this said the
reading "matches OpenFGA's"; no OpenFGA doc states that, and OpenFGA's check refuses a
`user:*` subject on a `but not` relation
(https://openfga.dev/blog/weighted-graph-upcoming-changes), where this repo answers.] Oracle and
set engine now flow through; the graph was already correct. The wildcard spec's
"intensional, per branch" wording (§7) now applies to **object**-side stars only.

**D2/P4 — userset subjects on derived relations are edge-free (`Residue.upos`).**
CRITICAL: a derived EDGE from a userset node (`group:g#member` satisfying the
expression) is transitive — the closure grants every member, silently defeating
each member's own pointwise exclusion (`a but not b` leaked to excluded members).
Boolean membership does not distribute over a userset's members, so it must not be
an edge. New residue column `upos` records true userset memberships
(pos-without-transitivity); check/lookup/lookup_reverse answer userset-shaped
subjects from `upos` ∪ (stars ∖ neg) with no closure probe; reconcile settles
usersets wholesale (step 2c) and audits edges over bare-entity subjects only. I6
extended (upos: live + userset-shaped + uncovered + edge-free + disjoint from neg).

**D3 — userset restrictions in tuplesets rejected (OpenFGA model rule).** A
userset restriction on a tupleset relation bypassed taint analysis entirely and
had drop-the-predicate parent semantics no spec defines. Wildcard restrictions in
tuplesets stay ALLOWED — star tuplesets are this repo's deliberate object-wildcard
extension (w_all machinery, pinned by `test_wildcard_through_from_chain`);
`derive_schema_info` now derives their TTU through-shapes
(`(parent_type, target_rel)`) so the rewritten write resolves on the graph (this
was the oracle-agent's wildcard-tupleset divergence).

**D4 — object-wildcard shapes on TTU targets of tainted plans rejected**
(decision-15 family). Derived evaluation probes the closure directly and cannot
see w_all state, so such a grant would be silently invisible to the plan.

**D4 widened (review 3) — the decision-15-family guards run on the EXPANDED
shape set and cover every TTU position.** `_reject_object_wildcard_scope` runs
twice in `compile_ruleset`: on the declared shapes before plan construction and
again after `_expand_object_wildcard_shapes` closes them over the rewrite rules
(a shape one Computed/TTU hop upstream of a rejected position is the same shape
post-expansion — guarding declared shapes only re-admitted the rejected class,
and the first legal star-object write crashed the delta processor). Newly
rejected alongside the original two: shapes expanding onto compiled leaf
predicates, shapes on the TUPLESET relation of a tainted plan's TTU
(`tupleset_parents` reads direct stored tuples and never consults w_all —
silent wrong denials with no invariant tripping), and star-tupleset
through-shapes landing on a derived TTU target (an underived wildcard userset
over a derived relation; it structurally violated I3). The set engine now
adopts the compiled RuleSet's expanded `SchemaInfo`, so star-object write
admission agrees across backends.

The rest, by area:

* **Memo poisoning under the recursion guard (CRITICAL, oracle + set engine +
  expand).** The revisit guard returns a provisional False, but frames computed
  *while the guard was active* were memoized as final — `reader=True`,
  `editor=True`, `reader and editor=False`, internally inconsistent; and since the
  oracle shared the scheme, the validation matrix was structurally blind to it.
  Fixed with a Tarjan-lowlink-style guard in all three evaluators (memoize a frame
  only if its subtree consulted no in-stack key above it). Both auditor repros
  pinned.
* **Processor:** `_fan_out` called a method deleted in the P5 rework
  (AttributeError on any tainted-target fan-out); `_find_leaf_node` resolved leaves
  by first-match instead of the compile-time binding (wrong-node reconciles) — plans
  now carry `leaf_nodes` zipped to `leaves`; userset-storage deltas with a userset
  subject now force a full reconcile; `userset_check` answers the exact-granted
  userset directly from stored tuples.
* **Graph core:** the node-removal shortcut never decremented neighbour
  reference_counts (the review-2 "wart", upgraded to CRITICAL: it defeats bridge GC
  and `_gc_public_node` under churn) — debits are computed from incident direct
  edges and applied at the tail with the same implicit-GC rule, *after* the
  expansion loops so every REMOVED delta still denormalizes live endpoints (I10).
  New **I13**: `reference_count` == direct-edge degree, checked after I3 (bridges
  are the more specific diagnosis for bridge corruption). `add/remove_edge_by_id`
  re-verify endpoint liveness inside the store lock (TOCTOU); self-edges rejected
  as 1-cycles; `add_edge`/`remove_edge` lock before resolution.
* **Wildcard façade:** the `_w_id` cache returned stale ids across
  rollback/session boundaries — removed (resolve fresh; `_invalidate_w_cache` kept
  as a documented no-op); `remove_node` rejects `name='*'` cleanly.
* **Schema layer:** tokenizer hung on a stray `]` (zero-progress loop) — now a
  ValueError; multi-`#` and empty-predicate restrictions rejected; unrecognized
  schema lines and duplicate type/define blocks rejected; `'.'`-reservation
  enforced on restriction/Computed/TTU references; exclusivity asserts promoted to
  ValueError; single-child union/intersection collapsed (and empty children
  rejected) in `_json_rewrite`.
* **Oracle (O4):** its independent parser had the same stray-`]` hang and silent
  multi-`#` misparse — mirrored fixes (independence contract kept: no production
  imports).
* **Connected store:** `build_index` re-reads the watermark after snapshotting and
  raises on movement (lost-write race); idle `catch_up` rolls back instead of
  pinning its read snapshot (and, on PostgreSQL, holding the store lock) forever;
  the constructor commits its bootstrap so a second session can reopen
  self-describing; ParityEngine catches ValueError too, so cyclic boolean schemas
  degrade to 3-way instead of being unconstructible (X7 — exactly the schema class
  where the memo bug lived); tokens documented as store-local (X6).

Full suite after: 497 passed (18 of them the new regression pins).

---

## 2026-07-12 — lookup-surface oracle gate (`tests/test_lookup_oracle.py`)

Closes the gap logged as P0 recon finding #3 / P1 finding #2: the oracle is
check-only, so `lookup` / `lookup_reverse` / `expand` had **no independent
reference** — ParityEngine serves them from a single "richest live backend"
with no cross-assertion. The new gate composes `oracle.check` over a
schema-derived candidate universe into brute-force reference lookups
(`oracle_lookup(subject, rel, T) = {n | check(subject, rel, T:n)}` and its
reverse) and asserts BOTH backends' lookup surfaces against it after every
accepted op of seeded add/remove walks (drained to the empty store) plus
dense scripted states — **exact (two-sided) where the API is exact, one-sided
where the API drops information by design** (set `lookup_reverse` drops `neg`,
`src/zanzibar/setengine/engine.py::SetEngine._ensure_flow_graph`). Coverage: `wildcards.fga` (+object wildcards),
`boolean_wildcards.fga`, `demorgans_reverse.fga`. Permanent tamper tests
(leaked id, dropped id, cleared exclusions, dropped neg) prove the checkers
bite. 15 tests: 10 pass + 5 **strict xfails** — the xfails pin GENUINE
divergences (the properties were NOT weakened around them; fix the surface,
then flip the xfail):

1. **X4 — CHECK-level graph divergence on derived-TTU userset subjects (the
   significant one; wider than lookups).** On a derived TTU, userset-shaped
   subjects whose truth flows through a stored tupleset parent answer False
   on the graph index where the oracle AND both set engines answer True. Two
   shapes: (a) the from-chain userset itself — after `doc:d1 parent doc:d2`,
   `check('viewer','doc','d1','inherited','doc','d2')` = graph False / others
   True (the graph's own *untainted* TTU path answers the analogous
   `wildcards.fga` query True via the rewrite edge); (b) cross-object userset
   membership lift — after `group:g1#member editor doc:d2` +
   `doc:d2 parent doc:d1`, `check('member','group','g1','inherited','doc','d1')`
   = graph False / others True, even though the graph answers the `viewer`
   query on `doc:d2` True: the dependent's residue `upos` never receives
   cross-object userset memberships (reconcile settles usersets from the
   object's OWN stored tuples only). Also reproduces on
   `demorgans_reverse.fga`. The matrix/property grids never query userset
   subjects on derived-TTU families, which is why it survived P7. Formal
   scope note: the shape is outside `W4Fragment` (`computedOnly` bans `ttu`
   leaves in derived defs; `PDerivedTTU` was already a documented proof gap),
   so the Lean theorems are untouched — but the repo-wide "identical
   semantics" claim now carries this known, pinned exception
   (`formal/FINAL_REVIEW.md` §3 note) awaiting a fix.
2. **X1 — set forward `lookup` drops TTU-only objects.** Objects reachable
   ONLY via TTU whose `(type, name, relation)` key was never interned are
   silently missing (`engine.py::SetEngine._ensure_flow_graph`: the candidate universe is interned keys
   only) where set-engine spec §6.4 prescribes reverse propagation including
   TTU. The graph returns them.
3. **X2 — graph `lookup_reverse` on a derived relation with `o_name='*'`
   raises `ValueError`** (the `_get_concrete` → `core.node` reserved-name
   guard) where `check` answers False (P7 #3) and the set engine returns
   empty — an inconsistent refusal, not a wrong grant.
4. **X3 — set `expand`/`lookup_reverse` cannot represent an oracle-true
   uninterned from-chain userset subject** (no interned id exists; `check`
   answers it True via the from-chain rule, and the graph returns its node).
   Representational, not evaluative.

> **2026-10-13 (TK139 review), refutes one clause above:** "set `lookup_reverse` drops
> `neg`" is no longer true. Since TK139 `SetEngine.lookup_reverse` carries `expand`'s
> `neg` as `excluded_node_ids`, and the gate's S3 check is two-sided on it
> (`tests/test_lookup_oracle.py::_check_set_reverse` asserts `excluded_node_ids ==
> expand.neg` and oracle exactness of marker minus exclusions). Map:
> `docs/tk139-lookup-reverse-exclusions-2026-10-13.md`.

---

## 2026-07-13 — set-engine lookup completeness (X1 + X3 fixed)

Both set-engine entries from the 2026-07-12 gate are fixed and their strict
xfails flipped to plain regression pins (`tests/test_lookup_oracle.py`); the
gate's S1/S3/S4 properties are now **exact two-sided over the whole candidate
grid** (the one-sided uninterned escapes were removed, not relaxed).

1. **X1 root cause**: `SetEngine.lookup`'s candidate universe was the interned
   keys, and an object reachable only through TTU (or a Computed hop over
   another relation's stored tuples) never interns its own
   `(type, name, relation)` key — no id existed to return. **Fix (spec
   set-engine §6.4 reverse propagation, mechanism adapted)**: reverse
   propagation is realized at WRITE time instead of per-lookup. Compile-time
   tables (`_candidate_reverse_deps`) invert the schema: for each stored tuple
   of relation `r` on `(T, n)`, `_apply_add` also interns `(T, n, R)` for every
   relation `R` on `T` that reaches `r` through Computed chains or holds a TTU
   over tupleset `r` (any TTU-derived membership implies exactly such a stored
   tuple on the object — TTU parents are stored tuples, P5 #1). All expression
   positions count (subtrahends included): over-approximate candidates are
   pruned by lookup's check-verification. `_apply_remove` releases
   symmetrically, so interner refcounts stay balanced, `rebuild()` replays
   identically (conformance `driven == rebuilt` fingerprints re-verified, incl.
   full-churn drain-to-empty), and reads remain side-effect-free. Forward
   `lookup` markers are now intensional and exact by construction: one
   star-object `check` per **declared** relation (instead of per interned star
   key), so star coverage arriving through Computed/TTU hops surfaces as a
   marker. Cost: lookup stays a check semi-join, `O(declared relations +
   interned relation keys)` checks; interner growth is linear in stored tuples
   (× schema-bounded fan-out), never universe-bounded.

2. **X3 adjudication: fixable, not representational.** The missing piece was
   only the id: `ttu_expand` already emitted the from-chain userset when its id
   existed (`singleton_entity(fid)`). The same write-time pass interns the
   from-chain userset key `(subject_type, subject_name, target_rel)` for every
   stored tupleset tuple with a bare concrete subject (star parents stay
   symbolic via `stars`; userset-shaped parents are D3-rejected), so
   `expand`/`lookup_reverse` now carry it in `pos`. No read-time interning, ids
   stay recycled-int32, the `(type, name, predicate)` key remains the
   surrogate.

   Population note: pre-interned keys join `ids_of_shape[(T, rel)]`, so a
   `[T:*#rel]` star's extensional population can now include from-chain-only
   usersets — strictly more faithful (their exclusions become representable in
   `neg`); no fixture stars a shape that pre-interning feeds.

---

## 2026-07-13 — graph derived-TTU userset subjects (X4 + X2 fixed)

Both graph entries from the 2026-07-12 gate are fixed and their strict xfails
flipped to plain regression pins (`tests/test_lookup_oracle.py`); the walks no
longer skip any (subject, object) pair (`_make_derived_ttu_userset_gap`
removed) and derived `'*'`-object reverse lookups are asserted like every
other object. The repo-wide "identical semantics" claim no longer carries the
X4 exception.

1. **X4 root cause (both shapes).** The boolean spec is **silent** on
   userset-shaped subjects flowing through a derived TTU's stored parents —
   §5.3/§6 define residues over closure-leaf state and same-object usersets
   only; the oracle (`ttu_leaf`) is the pin. (a) *From-chain*: the plan
   evaluator's `ttu_check`/`tupleset_ttu_check` never implemented the
   from-chain identity rule (a stored tupleset parent `p` makes `p#target_rel`
   itself a member — exactly what the untainted path materializes as the
   rewrite edge), and no reconcile step enumerated the from-chain keys.
   (b) *Cross-object lift*: userset memberships of a tainted TTU target are
   edge-free (`upos`, P4), so the dependent's audit set — built from closure
   reverse lookups on the parents' public nodes — could never see them.
   **Fix (processor only)**: `ttu_check`/`tupleset_ttu_check` gain the
   identity rule; `reconcile` gains a from-chain pass (step 2a: keys per
   stored parent, both polarities, interning a subject node ONLY when the
   outcome must be recorded — upos: true∧uncovered, neg: false∧covered; the
   other two outcomes are already exact via stars) and `_leaf_concretes`
   lifts the tainted targets' residue `upos` members into the audit.
   Cross-object recordings are not edge-justified on the recording object, so
   two lifecycle pieces close the id-liveness loop: `_gc_public_node` keeps a
   node that another residue's `neg`/`upos` still references (and the new
   `_gc_subject_node` collects dropped anchor nodes symmetrically, keeping
   add-then-remove a row-multiset round trip), and `_map_deltas_to_keys`
   full-reconciles every residue referencing a subject node GC'd in the
   transaction. Read paths unchanged — `check`/`lookup`/`lookup_reverse`
   answer userset subjects from the (now complete) residue exactly as before.
   Formal scope: derived-TTU shapes are outside `W4Fragment` (`computedOnly`),
   and every new processor path is gated on `derived-ttu`/`derived-tupleset-ttu`
   leaf kinds or on states (cross-residue references of dead/ref-0 nodes) that
   in-fragment runs never reach; the state-level conformance gate (exact
   edge+residue equality vs Lean) stayed green unchanged.

   Residual THEORETICAL note (recorded, not observed): if a from-chain TARGET
   were an untainted subject-wildcard-bridged shape with grants already sitting
   in its `w_any`, interning a from-chain subject node mid-cascade could create
   new bridge-fed truth and so require extra cascade rounds. No
   currently-compilable schema class reaches this shape, and if one ever did it
   fails LOUD — the cascade-quiescence check raises `InvariantViolation` —
   never silently wrong.

   > **SUPERSEDED 2026-07-26 — the *reachability* half is DISPROVED by a structural
   > route; the *loud-failure* half is NOT contradicted.** A `derived-ttu` leaf
   > needs only SOME parent type tainted (`_is_pure` false), but `_from_chain_keys`
   > enumerates **all** stored parents — so a parent of a DIFFERENT type whose
   > `target_rel` is UNTAINTED and wildcard-bridged reaches exactly the excluded
   > shape; "no currently-compilable schema class reaches this shape" is false.
   > (A second route: `derived-tupleset-ttu`, where the TUPLESET itself is tainted,
   > leaves the target unconstrained outright.) The "fails LOUD" half stands as the
   > actual safety property: 400 randomized trials (88 reaching a fresh
   > untainted+bridged from-chain intern) produced 0 admission/answer/invariant
   > problems across 3 seeds — a hypothesis, not a proof (not established for
   > intersection-rooted grant relations, no bounded search over >2 strata). See
   > `## 2026-07-26 — ZT-P5 …` (Target 2) at the end of this file and
   > `tests/test_zt_p5_readjudication.py::test_zt_p5_from_chain_target_shape_IS_reachable`.

2. **X2**: `lookup_reverse` on a derived relation with `o_name='*'` now
   short-circuits to the empty result before node resolution (decision 15: no
   object-star state can exist), matching `check`'s False (P7 #3) and the set
   engine's empty result instead of raising through the reserved-name guard.

Grid widening (regression cover beyond the lookup gate): `_boolean_grid` adds
the `doc#viewer` from-chain subjects, and the De Morgan grid derives every TTU
from-chain userset shape from the AST (`_from_chain_userset_subjects`), so the
matrix now queries userset subjects on derived-TTU families after every op.

---

## 2026-07-13 — FIXED: self-referential TTU-parent add/remove state non-restoration (answer-benign)

**Status: FIXED 2026-07-13** (`src/zanzibar/graphindex/processor.py` reconcile step 2a; regression
`tests/test_self_referential_tuples.py`). Found by the hypothesis campaign
(`tests/test_hypothesis.py::test_add_then_remove_restores_row_multiset`); a
falsifying example was discovered and persisted to the (gitignored) `.hypothesis/`
DB. Pre-existing — reproduced on a clean tree; not introduced by the surrounding
session's work.

**Self-referential tuples ARE supported** (OpenFGA's attribute-marker idiom — a
`resource:r1 activated resource:r1` flag). [Corrected 2026-10-13: this cited OpenFGA
`IsSelfDefining` and `document:1#viewer@document:1#viewer`; that function is about a
userset being implicitly related to itself, and OpenFGA's API refuses to store that
tuple "because they are implicit".] The bug was a canonicalization drift,
not an evaluation error, so the fix keeps accepting them (does NOT reject).

> **Amended 2026-10-14 (`TK138`, challenge C6).** On that userset self tuple the two sides
> agree in OUTCOME only: both refuse the exact tuple `document:1#viewer@document:1#viewer`,
> OpenFGA as "implicit", this repo as a closure cycle (`AdmissionRejected`). This repo also
> refuses other same-object userset cycles that OpenFGA's rule does not name; and OpenFGA
> treats the userset as a member of itself at READ time, which this repo does not. See
> `## 2026-10-14 — TK138` at the top of this file.

**Shape.** A self-referential tupleset tuple `doc:d1 parent doc:d1` (d1 is its own
`parent`) present in the store, a derived intersection `r0: [user] and [user]`, and
a TTU that reads it back on the same object `r4: r0 from parent or [user, user:*]`.
Adding then removing `u1 r0 d1` does **not** restore the materialized state.

**Symptom (answer-benign).** After the add/remove: `check` is CORRECT on every
query (`check(u1,r0,d1)` and `check(u1,r4,d1)` both False, matching the oracle),
and `DeltaProcessor.audit_fixpoint()` PASSES — the ending state is a valid
fixpoint. What drifts is a single NODE row (`snapshot_rows`): the node
`(r0, doc, d1)` ends with `implicit=False` where the before-state and a fresh
add-only build have `implicit=True`, both at `reference_count=0`. So it is a
refcount-0 node left un-GC'd with a stale `implicit` flag on the remove path — the
"node GC" representation class the formal state gate deliberately projects out
(`extractor.py` P5). It violates the repo's canonical-representation *uniqueness*
guarantee (add/remove exact-state restoration), which `test_add_then_remove_...`
pins, but does NOT affect answers, the fixpoint, or any check-level parity.

**Root cause.** By node keying `(predicate, type, name)`, the object's own derived
node `(r0, doc, d1)` is the SAME node as the from-chain userset subject `doc:d1#r0`
that the self-referential TTU records in `r4@d1`'s residue `upos` (X4a from-chain
rule). That node therefore plays two roles: a derived-public node (pinned
`implicit=False` while it holds an edge) AND a recorded from-chain subject (kept
alive by the `upos` reference). Reconcile step 2a interned the from-chain subject
node with the DEFAULT `implicit=True`, so a fresh build created it implicit; but on
the add path it had first held r0's derived edge, which promoted it to explicit
(`implicit=False`, and "explicit is sticky" — `core.py::ReachabilityIndex.node`, the
`if implicit is False and found.implicit:` promotion). Add-then-remove
thus ended explicit where a fresh build was implicit — a one-node canonical-form
divergence. Answers were never affected (the read path resolves the from-chain
identity directly; `audit_fixpoint` passed). Note the graph's closure-cycle
rejection (`core.py::ReachabilityIndex._add_edge_locked`, T4 acyclicity) does not catch
this: `parent` tuples
are tupleset/entity edges consumed by the TTU rule, not closure self-loops.

**Fix (allow, don't reject).** From-chain subject nodes are now interned
**NON-implicit** in reconcile step 2a (`processor.py`): a recorded subject must
survive on its `upos`/`neg` reference alone and be collected only by
`_gc_subject_node` (step 5) — an implicit one would be premature-GC'd and dangle
the reference. Both the incremental and fresh-build paths now intern it explicit,
so add/remove is again an exact row-multiset round trip. Rejecting self-referential
tuples was NOT chosen: OpenFGA supports them and they have real use (the flag
pattern above).

**Formal scope:** unaffected. Derived-TTU shapes are outside `W4Fragment`; the
Lean chain is add-only (no remove legs); and the state-level conformance gate
projects the node-GC class out (P5). No theorem, gate, or bound is touched.

---

## 2026-07-15 — set-engine lookup completeness ×2 + accept/reject parity (star tuplesets)

Three pre-existing set-engine divergences, all on states combining star tupleset
parents (`[T, T:*]`) with TTU chains — a constellation NO prior corpus built. The
first was found by the N17 design review (a `check`-recursion vs walk-hop audit),
the other two by N17's new fuzz artifacts on their first runs. All fixed
2026-07-15 (`src/zanzibar/setengine/engine.py`), landed with N17; the graph index and oracle
were never wrong — these are set-engine-only surface/admission bugs.

1. **Walk drops downstream objects behind a STAR bare parent (H3 gap).** A stored
   star parent tuple `Q:q ts T:*` makes every tuple-mentioned instance of `T` a
   parent of `Q:q` (`ttu_leaf`'s ∀⇒∃ star branch), but `_reverse_neighbors`' H3
   hop folded only the CONCRETE bare sibling — so a subject confirmed on
   `(T, X, rel)` never hopped to `(Q, q, R)`. `check` said True (engine AND
   oracle), `lookup` dropped the object, no marker covered it — an S4 violation
   live on any walked schema with a star-able tupleset. **Fix:** H3 also folds the
   star bare sibling `(t, '*', '...')` through the same `member_of × _ttu_map`
   cross. Pinned: `test_reg1_star_bare_parent_from_chain` + the `owc_star_ttu`
   corpus gates.

2. **Walk seed empty for uninterned from-chain star-identity subjects.** A userset
   subject `T:X#r` (ghost, or the `*` shape itself) is a member of every object
   with a stored `T`/`T:*` tupleset parent whose TTU targets `r` (`ttu_leaf`'s
   identity branches) — with NO stored tuple at the subject key, so the old
   interned-id seed (and its star-sentinel fallback) produced nothing. Found by
   the walk≡sweep differential on its first run, oracle-confirmed. **Fix:** the
   seed is addressed by SHAPE (`_reverse_neighbors_key`); H2/H3 need only the
   bare siblings interned, not the subject node.

3. **Accept/reject divergence: routed same-shape wildcard self-reference.** A
   same-type star parent `folder:* parent folder:f2` routes (TTU-rewrite
   through-shape) to `folder:*#viewer viewer folder:f2`, which the graph rejects
   by construction (bridge-before-grant: the object's in-bridge to the star
   userset node + the grant edge = two-cycle; `src/zanzibar/graphindex/wildcard.py`'s reworded
   cycle error). The set engine's §1.5 same-shape check only saw the RAW tuple
   (bare subject) and its flow graph carries only RuleSet-derived edges, never
   the materialized bridges — so it ACCEPTED. Found by the seed-7 hypothesis
   sweep over the new corpus (`_Gate` unanimity assert). **Fix:** the same-shape
   wildcard self-reference test now also runs over every DERIVED pair
   (`_would_cycle`), guarded by the through-shape's presence in
   `subject_wildcard_shapes` (always true for routed stars — the D3 derivation —
   so it never blocks a pair the graph accepts). Pinned:
   `test_reg9_same_type_star_parent_accept_reject_parity` (both backends reject
   same-type, both accept cross-type).

   **Known residual — NOW FIXED (2026-07-16, see the dated entry at the end of this
   file).** The multi-hop version turned out to be *constructible* after all (the
   "no current corpus" claim was true only of the existing fuzz pool, not of
   reachability): a 3-relation schema + 2 writes builds it. The flow graph is now
   bridge-aware and rejects it, restoring accept/reject parity.

**Formal scope:** unaffected. Forward `lookup` is unmodeled (CORRESPONDENCE §8.1
N17 entry); set-engine write admission is unmodeled (`GraphAdmission` mirrors the
GRAPH's admission, unchanged); conformance corpora contain no star tupleset
parents, and all three verify.sh phases re-ran green.

---

## 2026-07-16 — bridge-aware set-engine admission (the "Known residual" §3 above, FIXED)

**What.** The multi-hop star-bridge accept/reject divergence documented as the
"Known residual" in §3 (set engine accepts a bridge-mediated cycle the graph
rejects) was believed unbuildable ("no current corpus/pool can build it"). It is
**buildable** — a minimal red repro (pinned as
`tests/test_lookup_oracle.py::test_reg10_multihop_star_bridge_cycle_accept_reject_parity`):

```
type folder
  relations
    define parent: [folder, folder:*]
    define admin:  [user, folder:*#admin, folder#viewer]
    define viewer: [user] or admin from parent
```
writes `folder:* parent folder:c` then `folder:c#viewer admin folder:y`. The graph
rejects the 2nd (cycle `(folder,c,viewer) → (folder,y,admin) →[in-bridge] w_any(folder,admin)
→[rule] (folder,c,viewer)`); the set engine's flow graph carried the two rule edges
but not the materialized in-bridge, so it accepted. `ParityEngine` fires.

**Fix (set engine only — `src/zanzibar/setengine/engine.py`).** The write-time cycle check
(`_flow_reaches` / `_would_cycle`) is now **bridge-aware**, mirroring
`src/zanzibar/graphindex/wildcard.py` `_ensure_bridges`: concrete `(T,x,p)` → `w_any(T,p)` for
`bridged_in_shapes`, and `w_all(T,p)` → concrete for `bridged_out_shapes`, with
`w_any`/`w_all` kept **distinct** (flow-graph star nodes are position-tagged 4-tuples
`(T,'*',p,'any'|'all')`) so an in-bridge and an out-bridge on the same shape can't fuse
into a spurious path. Bridges are computed virtually during traversal (no new state, no
DB reads); an OUT-bridge shape→concrete index is maintained only when the schema
declares object wildcards. Both `SetOps` now reject the repro, matching the graph.

**Fix direction rationale.** The graph's exact path-counting closure fundamentally
requires an acyclic routed graph; its admission is the authoritative acyclicity gate,
and Lean's `GraphAdmission` models *it*. The set engine must mirror that gate (reject),
not the other way round — so **no Lean change** (set-engine write admission is unmodeled;
the graph/Lean side already rejected). Verified: full `pytest tests/` (544+24), all three
`verify.sh` phases (lean + conf 68+195), and a 6-seed hypothesis fuzz sweep — all green.

**Residual (hardening follow-up, not a divergence).** The fuzzer's schema generator
still can't *build* this shape class (that's why the bug hid); `test_reg10` pins the
instance. Teaching the generator to emit star-tupleset-parent + self-referential-userset
shapes would fuzz the class — filed in `HANDOFF.md` backlog.

*(subsequent phases append below)*

## 2026-07-16 — star-bridge fuzzer generator + out-bridge regression (reg11); two new latent OWC divergences filed

**What (hardening, the follow-up above, DONE).** Closed the fuzzer blind spot that let the
reg10 bug hide. Two additions:
- `tests/test_lookup_oracle.py::test_reg11_out_bridge_object_wildcard_self_cycle_accept_reject_parity`
  — the **object-wildcard / OUT-bridge analog of reg10**. Where reg10 closes a cycle through
  a subject-wildcard IN-bridge (concrete→`w_any`), reg11 closes one through an object-wildcard
  OUT-bridge (`w_all`→concrete): `folder:a parent folder:*` (with `(folder,parent)` and
  `(folder,viewer)` object-wildcard shapes) routes via the `viewer from parent` TTU to
  `folder:a#viewer → folder:*#viewer`, and the `w_all(folder,viewer) → folder:a#viewer`
  out-bridge closes the two-cycle. Both backends reject; blinding `bridged_out_shapes` to
  empty flips the set engine to *accept* (the pre-fix divergence), so reg11 gives real
  coverage to the OUT-bridge branch of the fix (reg10 exercises only the IN-bridge branch).
  **Only this single-hop out-bridge self-cycle is realizable**: any derived edge into
  `w_all(T,p)` is minted by a `T:x <tupleset> T:*` write whose own subject is a same-shape
  concrete `T:x#p`, which the out-bridge immediately reaches back — so such a write always
  self-cycles at admission and can never persist for a later write to build a longer loop on.
  The multi-hop generalization of reg10 is therefore **unreachable** in the out-bridge
  direction (verified: `folder:b parent folder:a` then `folder:a parent folder:*` is still
  rejected on the second write, both backends).

  > **SUPERSEDED 2026-07-26 — DISPROVED by repro; the "unreachable" argument was an
  > artefact of this test's own self-referential TTU.** With a TTU whose TARGET
  > differs from its HEAD (`viewer: [user] or admin from parent`, the reg10 shape —
  > not reg11's own `viewer: … or viewer from parent`), `folder:a parent folder:*`
  > is **ACCEPTED and PERSISTS** on both backends, and a later
  > `folder:a#viewer admin folder:a` closes the genuine multi-hop out-bridge loop,
  > rejected by both — parity holds, but the reachability claim above does not: it
  > was true only of reg11's own self-referential schema, not of the out-bridge
  > direction in general. See `## 2026-07-26 — ZT-P5 …` (Target 1) at the end of
  > this file and
  > `tests/test_zt_p5_readjudication.py::test_zt_p5_reg11_multihop_out_bridge_IS_reachable`.
  > The same re-adjudication also found a NEW accept/reject divergence on this
  > schema family (a `folder:* parent folder:*` write: graph-accepted / set-rejected,
  > then detonating on a later innocent write) — filed strict-xfail there, not fixed;
  > see the ZT-P5 entry's "★ NEW DIVERGENCE" section rather than duplicating it here.
- `tests/test_hypothesis.py` — a dedicated **star-bridge schema generator** (`star_bridge_configs`
  + `_star_bridge_pool`) emitting the `parent:[T,T:*]` / `A:[user,T:*#A,T#B]` /
  `B:[user] or A from parent` class the stock `schema_asts` cannot build, plus a deterministic
  pin and a `StarBridgeParityMachine` (order-dependent admission fuzzing through a 4-way
  ParityEngine). Authoring check: blinding the set engine's bridge awareness makes both fire
  the reg10 accept/reject disagreement, confirming the class is now actually fuzzed.

**Two NEW latent divergences surfaced by the generator (NOT chased — out of scope; filed).**
Both require an **object wildcard on the relation that also carries the `T:*#A`
wildcard-userset restriction** (i.e. `(T, A) ∈ object_wildcard_shapes`) — a pathological
config where the `T:*` star node plays both the object-wildcard and the subject-userset role.
This is an orthogonal axis to the star-bridge *cycle* class, so the generator draws OWC only
over `{(T,'parent'), (T, B)}` and these stay unexercised by the committed fuzzer. Minimal repros:
- **F1 (graph incomplete — check divergence).** Schema `viewer:[user,folder:*#viewer,folder#admin]`,
  `admin:[user] or viewer from parent`; OWC `{(folder,parent),(folder,viewer)}`; writes
  `folder:* parent folder:*` then `folder:x#admin viewer folder:*`. Then
  `check(folder:x#admin, admin, folder:x)` = **graph `False`, set + oracle `True`** — the graph
  misses a membership routed through the double-wildcard (`folder:* parent folder:*`) parent.
- **F2 (graph over-permissive — accept/reject divergence).** Schema
  `admin:[user,folder:*#admin,folder#viewer]`; OWC `{(folder,admin)}`; write
  `folder:*#admin admin folder:*` = **graph accepts, set rejects** (the reg9 same-shape
  wildcard self-reference, but with the wildcard *object* — the graph's cycle check doesn't
  catch it when the object is itself `T:*`). Set (rejecting) matches the reg9 semantics.

These are genuinely exotic OWC-on-self-referential-userset-relation corners (OpenFGA does not
support wildcard usersets at all), consistent with the "latent/theoretical, no corpus forces
it" class — **do not chase speculatively**; filed in the HANDOFF backlog for triage. F1 is a
graph *completeness* gap (graph vs oracle), so if either is ever prioritized, F1 first.

## 2026-07-17 — F1/F2 CLOSED by compile-time scope rejection (doubly-bridged shapes)

**What.** The two latent OWC divergences filed 2026-07-16 (F1 graph-incomplete, F2
graph-over-permissive) are **closed** by a new compile-time scope rejection — the THIRD
entry in the decision-15 scope-rejection family (alongside object wildcards on derived
relations and wildcard usersets over derived relations). Both F1 and F2 need a
**doubly-bridged shape**: a shape `(T,p)` that is simultaneously a **literal
wildcard-userset restriction** `T:*#p` in the schema AND an **object-wildcard shape**
(declared or compiler-propagated through a TTU head). When such a shape exists, a wildcard
write materializes a `w_any(T,p) → w_all(T,p)` path in the graph closure; every
present-or-future concrete node of that shape carries both bridges (concrete→`w_any`
in-bridge, `w_all`→concrete out-bridge), so the path is a **latent cycle**.

**New findings recorded en route (not in the original F1/F2 filing).**

- **(a) Detonation — a THIRD divergence.** Both F1 and F2 states lock out *innocent*
  concrete writes. After the wildcard write is graph-accepted, the graph's
  `_ensure_bridges` closes the `w_any → … → w_all` cycle; every later plain concrete
  write of the doubly-bridged shape is then permanently graph-**REJECTED** while the set
  engine and oracle accept it (verified: F1's `folder:* parent folder:*` + `folder:x#admin
  viewer folder:*`, then an innocent `user:v viewer folder:q` is graph-rejected; F2's
  `folder:*#admin admin folder:*`, then `user:v admin folder:y` graph-rejected). This is
  the decisive reason the state must be made **unconstructible**, not papered over at read
  time: the ref-counted closure cannot host the data cycle at all.

- **(b) "all → any" is NOT read semantics (no completeness fix warranted).** We checked
  whether F1's missing membership was a genuine read-path gap ("`p` of ALL `T` ⊆ the
  wildcard userset `T:*#p`", i.e. all→any). It is not: an **acyclic cross-type probe**
  (`user:u member group:*` + `group:*#member viewer folder:z`) answers **False on all four
  backends** (graph, both set ops, oracle) — the oracle does not read all→any either. So
  the F1 "graph False vs set/oracle True" was an artifact of the *cyclic* doubly-bridged
  topology, not a real completeness rule the graph was missing. No read-path change made.

- **(c) Decision rationale — compile rejection over a write-time ghost-hop gate.** Zero
  spec pressure: OpenFGA supports **neither** wildcard usersets (`[group:*#member]`) **nor**
  object-wildcard tuple objects (`folder:*` in a tuple's object field), so this corner is
  doubly out of spec. OpenFGA/Zanzibar tolerate *data* cycles at read time, but that is
  fundamentally incompatible with our ref-counted transitive-closure materialization — our
  write/compile-time acyclicity strictness is the standing documented deviation, and this
  is one more instance of it. A write-time gate (reg9/reg10/reg11-style admission check)
  was considered and rejected as unnecessarily complex given the above.

**Precision of the criterion (empirical correction to the original framing).** The
precondition was first framed as `bridged_in_shapes ∩ bridged_out_shapes ≠ ∅`. That is
**too coarse** and over-rejects the legal reg11 class: `bridged_in_shapes` also carries
**star-tupleset through-shapes** (reg11's `(folder,viewer)`, derived from `[folder:*]` on
the TTU tupleset `parent`), which are NOT writable usersets and cannot mint a persistent
`w_any` node — reg11's dangerous writes self-cycle and are rejected on both backends, so
nothing detonates.

> ⚠ **PARTLY FALSE — corrected 2026-07-26 (ZT-P5-NEW).** The clause "cannot mint a
> persistent `w_any` node … so nothing detonates" is **wrong**. On reg11's OWN schema a
> single `folder:* parent folder:*` write mints exactly such a node: the routed edge is
> `w_any(folder,viewer) → w_all(folder,viewer)`, two DISTINCT `node` rows under the
> position-split encoding, so it is not a self-loop and the cycle check never fires. It
> was graph-ACCEPTED / set-REJECTED, and it **did** detonate — every later innocent
> concrete `viewer` grant was permanently graph-rejected while the oracle said it should
> hold, with I1–I13 green throughout.
>
> What survives is the NARROWER reading, which is the part that actually justifies the
> narrowing: a through-shape cannot make the danger a property of the **schema**, so it
> does not belong in a **compile-time** criterion — nothing more. That distinction is
> load-bearing: the dangerous schema IS reg11's schema (character-identical to
> `REG11_SCHEMA`, same OWC set after expansion), so any compile-time rejection would
> reject the legal reg11 / `owc_star_ttu` class wholesale.
>
> The fix is therefore a **write-time** rejection, not a schema rejection:
> `src/zanzibar/graphindex/wildcard.py::WildcardIndex._reject_star_self_edge` refuses a routed
> `w_any(T,p) → w_all(T,p)` edge when the shape is in `bridged_in ∩ bridged_out` — a
> cycle by construction, since bridges are schematic, so every present and future
> concrete `T:x#p` closes `w_any → w_all → concrete → w_any`. This is the position-split
> restatement of a rule the set engine already had (`_would_cycle`'s raw-level
> `u == v` on the UNSPLIT node key), so the two backends now implement one rule in two
> representations rather than two rules that happened to agree. See the 2026-07-26 ZT-P5
> entry. The implemented left factor is therefore the set of **literal `T:*#p`
restriction shapes** (`wildcard_userset_restriction_shapes(ast)`), a strict subset of
`bridged_in_shapes`. Verified empirically: reg11's coarse intersection is non-empty but its
literal-restriction intersection is empty (legal); the shared `CANON_SCHEMA` used by
`test_wildcard`/`test_integration` (`viewer:[user:*,user,folder:*#viewer] …` **with** an
object-wildcard on `viewer`) IS genuinely doubly-bridged and **did** exhibit the F2
accept/reject divergence (`folder:x#viewer viewer folder:*` graph-accepted, set-rejected) —
those three tests were migrated to drop the superfluous, never-exercised OWC.

**Fix (both backends, symmetric).** `src/zanzibar/schema/`:
- New `DoublyBridgedShapeError(UnsupportedByGraphIndex)` — its OWN type so the set engine
  can single it out (the other scope rejections the set engine *swallows* into an
  oracle-only/ruleset-less mode; this one it must **re-raise**, so both backends reject
  identically — the state is unconstructible everywhere, not merely graph-incomplete).
- `_reject_doubly_bridged_shapes(ast, schema_info)` raises it when
  `wildcard_userset_restriction_shapes(ast) ∩ bridged_out_shapes ≠ ∅`, run in
  `compile_ruleset` **after** `_expand_object_wildcard_shapes` (so it catches the
  propagation-derived intersection — the P3 case, where `viewer` is never *declared* an
  object wildcard but the compiler propagates it onto the OWC set through the `viewer from
  parent` TTU head).
- `src/zanzibar/setengine/engine.py` re-raises `DoublyBridgedShapeError` (instead of swallowing it with
  the other `UnsupportedByGraphIndex` scope rejections). Because the compiler runs
  expansion internally, this also covers the P3 propagation case the set engine's own
  *unexpanded* `schema_info` would miss.

**(d) Safeguard (defense-in-depth, always-on, never fires).** `src/zanzibar/setengine/engine.py`
`_flow_reaches` gains a **ghost hop**: at a `w_all(T,p)` node whose shape is doubly-bridged
(`self.doubly_bridged`, computed once from the literal-restriction ∩ object-wildcard set),
it ALSO steps `w_all(T,p) → w_any(T,p)` — the virtual composition of the out-bridge and the
in-bridge through any present-or-future concrete of the shape — closing the F1/F2 latent
cycle at write time so set/graph admission stay in parity. **Post-rejection this hop is
unreachable** (`self.doubly_bridged` is always empty for any constructible engine); a
`self._ghost_hop_fired` flag (init `False`) flips only if the compile gate is
bypassed/regressed, and `test_reg12_ghost_hop_never_fires_on_legal_star_bridges` asserts it
never fires on the legal reg10/reg11 star-bridge sequences. A mirror-side note (no assert,
since the precise check needs the AST) documents the same in `src/zanzibar/graphindex/wildcard.py`
`WildcardIndex.__init__`.

**Regression pins** (`tests/test_lookup_oracle.py`, the reg12 block): F1 + F2 rejected on
**both** backends at construction; the **propagation-derived** case (constructible —
verified: expansion adds `(folder,viewer)` to the OWC set the user never declared, both
backends reject); negative controls (reg10 no-OWC + reg11 with-OWC still compile, their
literal-restriction ∩ object-wildcard set empty, existing reg10/reg11 parity tests still
green); and the ghost-hop never-fires flag.

**Formal scope:** unaffected. This change only NARROWS the admissible schema space (a new
compile rejection); no modeled algorithm changes (`GraphState.admitEdge` untouched). Logged
under the `GraphAccepts` row in `CORRESPONDENCE.md §3` alongside the other two scope
rejections. `pytest tests/` green (576, +6 reg12) and the hypothesis smoke (14) re-ran
green; the phased `verify.sh` gate is the orchestrator's to run after integration.

## 2026-07-17 — fuzzer blind-spot hardening (generator coverage: booleans × wildcards/
usersets/bridges) + two OPEN divergences filed

**What.** A blind-spot audit found the two schema generators disjoint on the axis where
every historical bug lived: `tests/test_hypothesis.py::schema_asts` fuzzed booleans but only
bare `user`/`user:*` subjects, while `star_bridge_configs` fuzzed wildcards/usersets/bridges
but was provably pure-union — so the PRODUCT (booleans × wildcards/usersets/bridges) was
covered only by handwritten pins. Test-only change (NO backend/Lean change); generators
hardened across six items:

- **G2 — concrete usersets in `schema_asts`** (`schema_asts` `expr`): the leaf strategy now
  optionally emits a CONCRETE userset `[doc#r_k]` over an earlier (possibly derived)
  relation. When `r_k` is tainted this compiles to a `PDerivedUserset` and drives the
  `Residue.upos` / `_find_leaf_node` reconcile paths (2× historical CRITICALs found by
  review, not fuzzing — 2026-07-08 D2, review-2 #1). `_op_pool` already routes the userset
  subject-predicate writes. Deterministic pin: `test_pderived_userset_add_remove_
  deterministic_pin`.
- **D4 — explicit `check` rule** added to `StarBridgeParityMachine` (and the new boolean
  machine): the machines relied on ParityEngine's post-write grid parity, which SAMPLES the
  grid (cap 150); a drawn check asserts cross-backend equality on a query of the harness's
  choosing.
- **G1 — booleans × star-bridge** (`bool_star_bridge_configs` + `BoolStarBridgeParityMachine`
  + `test_bool_star_bridge_deterministic_pin`): crosses the star-bridge template with a
  boolean arm on `B` (`([user] or A from parent) but not blk`). A draw that compiles runs a
  ParityEngine (3-way when a boolean `B` drops the graph via owc-on-derived, else 4-way); a
  draw that rejects is asserted consistent per each backend's contract (reusing ParityEngine's
  own behavior). Also WIDENED `star_bridge_configs`' OWC domain to include `(T, A)` — the
  previously-excluded F1/F2 axis — now asserting configs whose OWC hits the literal-userset
  intersection raise `DoublyBridgedShapeError` on both backends and are skipped, all others
  proceed as before. Ghost-hop never-fires asserted in every machine teardown that reaches a
  SetEngine.
- **G5 — `rebuild` + `remove_node`**: a low-frequency `rebuild_sets` rule (set-engine replay
  from `RelationTuple`, spec §6.5, asserting post-rebuild grid equality) added to both machines. A
  `remove_node` PARITY rule was NOT added — the set engine has no node-level removal, so it
  cannot fan out through ParityEngine without a set-engine API change (declined per the
  no-forced-API-change instruction); remove_node + I13 (the 2026-07-08 refcount CRITICAL) is
  instead pinned on the graph surface that exists by `test_graph_remove_node_invariants_and_
  answers` (invariants I1–I13 + answers vs an oracle over the remaining tuples).
- **Item 4a — OWC propagation through a Computed hop** (`test_owc_propagates_through_computed_
  hop`): an object-wildcard shape on `w` propagates through `v: w` onto `(doc, v)` (the
  type-agnostic wildcard-relation branch of `_expand_object_wildcard_shapes`); an object-star
  write on `w` is accepted unanimously and the grant flows through `v`. Not a doubly-bridged
  landing (`v` is Computed — no writable `doc:*#v`), so it compiles.
- **G4 — lookup-surface gate over GENERATED schemas** (`test_lookup_oracle_gate_generated_
  schemas`): the `_Gate` two-sided lookup/lookup_reverse/expand battery, previously only 5
  handwritten fixtures, now runs over drawn `schema_asts` schemas (low example count — the
  brute-force oracle reference is expensive; deep-aware cap).

**Exclusion scope for the G2 userset leaf (empirically calibrated by the deep hunt).** When
`r_k` is tainted, the userset `[doc#r_k]` makes a schema carry userset-shaped subjects
(`doc:X#r_k`) over a derived relation — which trips TWO pre-existing graph behaviours the deep
hunt surfaced: (i) the answer-benign implicit-flag CANONICAL DRIFT (a derived object node
doubling as a self-referential userset subject) breaks the exact-state-equality property of
`test_cascade_replay_from_zero` / `test_permutation_invariance` / `test_add_then_remove_
restores_row_multiset`; (ii) the userset-subject-through-derived COMPLETENESS GAP breaks the
check/lookup parity of `ParityMachine` / the G4 gate. Because the *valuable* case (userset over
a TAINTED relation) is exactly what trips both, `allow_usersets` is made OPT-IN (default OFF):
- OFF (the default) in every BACKEND-driven consumer: the three state-restoration tests,
  `ParityMachine`, and the G4 gate (which also uses `ttu_in_boolean=False`).
- ON only in `test_parser_round_trip_generated` (pure parse/unparse of userset restrictions —
  no backend, so neither gap can bite).
- The PDerivedUserset reconcile WRITE path (`upos` / `_find_leaf_node`) — G2's real value — is
  covered DETERMINISTICALLY by `test_pderived_userset_add_remove_deterministic_pin` instead.
  Userset LOOKUP surfaces remain pinned by the handwritten fixture gates (wildcards/boolean/
  demorgans, which carry usersets and pass) + the X4 regression pins. Net: G2's achievement is
  finding the three gaps below; live random userset fuzzing over derived schemas is blocked by
  them (can't leave a strict-xfail-per-example on a random generator), so it is excluded and
  the gaps are filed.

**THREE OPEN/latent divergences surfaced by the new generators — FILED not fixed** (per the
fuzzer-hardening failure protocol: file a minimal repro as a strict xfail, exclude the
offending class from the generator with a dated comment, keep the suite GREEN; do NOT change
backend code). All pinned by strict `xfail(strict=True)` tests that xpass-alert when the
underlying gap is closed:

1. **Answer-benign implicit-flag canonical drift (PDerivedUserset path)** —
   `test_hypothesis.py::test_pderived_userset_self_ref_cascade_replay_drift`. Surfaced by G2
   in `test_cascade_replay_from_zero`. Schema: derived `r0` (intersection), `r1` with a
   concrete userset over r0 (`[doc#r0]`), TTU `r4: r0 from parent`; writes `doc:d1 parent
   doc:d1` (self-ref) + `doc:d1#r0 r1 doc:d1`. Node `(r0, doc, d1)` is BOTH r0's derived-public
   node AND the userset subject `doc:d1#r0`; the live cascade gives it a transient r0 edge
   (promoted `implicit=False`, "explicit is sticky"), where bulk replay-from-zero interns it
   fresh at `implicit=True`. States differ by that ONE flag only — **answer-benign** (both
   builds answer every check identically and match the oracle, both pass `audit_fixpoint`).
   Exactly the class the 2026-07-13 self-referential-TTU entry FIXED for the from-chain path,
   here in the PDerivedUserset path (unfixed). Excluded from `test_cascade_replay_from_zero`
   only (via `schema_asts(allow_usersets=False)` — the one test comparing incremental vs bulk
   CANONICAL state); usersets stay ON in every other consumer (they fuzz ANSWER correctness,
   which this drift never touches).

2. **Graph from-chain-identity completeness gap through a Computed alias of a boolean TTU
   arm (X4 family, OPEN)** — `test_lookup_oracle.py::test_graph_from_chain_userset_through_
   boolean_ttu_arm`. Surfaced by G4. After `doc:d1 parent doc:d1`, with `r1: (r0 from parent)
   and (r0 from parent)` and `r2: r1`, `check('r0','doc','d1','r2','doc','d1')` = **graph
   False / set engines + oracle True** — an answer-level completeness gap (the graph denies a
   real grant). The X4a from-chain identity rule (2026-07-13) IS applied for a bare
   derived-TTU, through a Computed alias over a whole-definition TTU, and for the boolean `r1`
   queried directly (all verified graph-True); it fails ONLY on the combination of a Computed
   alias reading a boolean relation whose arm is a DIRECT TTU. A graph *completeness* gap
   (graph vs oracle), same family as X4.

3. **Graph userset-subject-through-derived completeness gap (wildcard variant; X4/D2/upos
   family, OPEN)** — `test_lookup_oracle.py::test_graph_userset_subject_through_derived_
   wildcard_gap`. Surfaced by the deep `ParityMachine` hunt (the G2 userset leaf expanded
   ParityEngine's grid to CHECK userset subjects on derived relations). With `r0` a
   wildcard/exclusion relation, `r1: r0 or ([user] or [doc#r0])` (so `doc:d1#r0` can be STORED
   on r1), and `r3: r1 but not [doc#r1] or [doc#r1]`, after the shown writes
   `check('r0','doc','d1','r3','doc','d2')` = **graph False / set engines + oracle True** — the
   graph does not lift `r1`'s userset-subject membership into the dependent `r3`. The complex
   `r0` (a `user:*` / nested-exclusion arm) is LOAD-BEARING (`r0: [user]` is graph-correct), so
   this is the userset-subject × wildcard × derived interaction — the edge-free `upos` (D2) /
   X4 family (userset memberships on derived relations). State-dependent (the write ORDER
   matters; hypothesis could not shrink it), so pinned as-is with the deterministic
   3-relation / 3-write repro. This is the divergence the usersets-off exclusion above avoids.

**Formal scope:** unaffected — test-only; no modeled algorithm or schema-admission change.
All three OPEN/latent gaps are outside `W4Fragment` (from-chain-through-boolean, userset-
subject-through-derived `upos`, and PDerivedUserset node-GC canonical form are already-
documented proof gaps). `pytest tests/test_hypothesis.py tests/test_lookup_oracle.py` green;
full `pytest tests/` green; a `HYPOTHESIS_PROFILE=deep` hunt on the new generators drove the
exclusion calibration above (the star-bridge/boolean machines + the state-restoration
consumers ran clean at 120 examples; the userset-subject CHECK gap on generated derived
schemas is the excluded-and-filed class).

---

## 2026-07-17 — FIXED: graph silently dropped no-restriction-match writes (accept/reject parity)

**Status: FIXED** (`src/zanzibar/schema/` `RuleSet.apply`; regression `tests/test_lookup_oracle.py`
reg13 block; test update `tests/test_wildcard_schema.py::test_concrete_filter_rejects_wildcard_tuple`).

**Scout report.** On `boolean_wildcards`-shaped schemas the write `group:*#member editor doc:d1`
— tuple subject `group:*#member` (a WILDCARD-userset subject) against a CONCRETE `[group#member]`
restriction — was **accepted by the graph backend and rejected by the set engine** (a reg9-family
accept/reject / unanimity break).

**Reproduced, and found BROADER than reported.** The divergence is a **general** graph-admission
wart, not specific to wildcard usersets. The graph's raw-write routing `RuleSet.apply` had a
pure-union `else: return` branch that **silently dropped** any raw tuple matching no declared type
restriction, so the direct-drive graph harnesses (`GraphBackend`/`_GraphSide`) reported `True`
having written nothing — a **vacuous accept**. The set engine's `_validate` step 2 (`if not
any(f.apply(triple) for f in self.filters): raise ValueError`) rejects the same tuple. Confirmed
divergent for the whole class: wrong subject type (`doc:x#foo editor`), wrong userset predicate
(`group:g#admin editor`), a bare write to a userset-only shape, a nonexistent relation
(`user:alice bogus doc:d1`), and the reported `group:*#member` case. Note the **derived-family**
branch of `RuleSet.apply` already RAISED on no-match; only the pure-union branch dropped silently.

**Which layer.** Graph: `RuleSet.apply` (pure-union no-match → silent `return`). Set engine:
`SetEngine._validate` step 2 → `ValueError`. `validate_write_identifiers` (charset only) is not
involved. In the PRODUCTION composed path the divergence never manifests: `connectedstore.TupleSource`
uses the SET ENGINE as the admission validator, so a no-match tuple is rejected before it ever
reaches `RuleSet.apply` / `advance_index` — the wart lived only in the standalone graph test
harnesses (`GraphBackend`, `_GraphSide`) that drive the graph without that gate.

**Adjudication (evidence, not assumption): set engine's rejection is right; graph should reject.**
(1) OpenFGA rejects a tuple matching no type restriction. (2) The admitted state materializes
NOTHING on the graph — `RuleSet.apply` yields 0 routed triples, 0 stored rows, and every
downstream `check` is False on ALL backends (graph, both set ops, oracle). So this is a pure
accept/reject wart, NOT a completeness gap, and NOT "the graph legitimately materializes state"
(removal/GC unaffected) — squarely the "clean admission-gate change" case, not the file-and-pin case.

**Fix (`RuleSet.apply`, one branch).** The pure-union no-match branch now RAISES `ValueError`
("matches no declared type restriction") instead of silently returning — mirroring the
derived-family branch directly above it and the set engine. **Scoped to schema-derived rulesets**
(`self.schema_info is not None`, always set by `parse_openfga_schema`): a hand-built `RuleSet([...])`
used as a pure filter/rewrite engine (schema_info None — tests only; no production construction, no
set-engine counterpart) keeps the historical silent-drop filtering semantics. The production
`advance_index` already treats any `ruleset.apply` ValueError as a hard corruption signal
(`InvariantViolation`), and production tuples are set-engine-admitted, so the new raise can only
fire there on genuine corruption — exactly the intended behavior.

**Regression pins** (`tests/test_lookup_oracle.py` reg13 block): the reported wildcard-userset case
+ the general no-match variants rejected on both backends; valid writes still accepted; the declared
`[group:*#member]` shape still accepted on both (reg10/reg11 bridged-in family UNCHANGED); plain
`user:*` sentinel behavior unchanged (accepted under `[user:*]`, rejected without). Updated
`test_concrete_filter_rejects_wildcard_tuple` to assert the loud reject (was pinning the silent
drop) — the test's stated intent ("[user] must keep rejecting a user:* tuple") is preserved and
strengthened.

**Formal scope:** unaffected. This only NARROWS admissible raw writes (a stricter admission gate);
no modeled algorithm changes. The graph's acyclicity/admission model (`GraphAccepts` /
`GraphAdmission`) is untouched — matching-no-restriction was never a modeled accept.

---

## 2026-07-17 — FIXED: the three OPEN 2026-07-17 divergences CLOSED (+ a 4th found en route)

**Status: FIXED** (`src/zanzibar/graphindex/processor.py`, `src/zanzibar/graphindex/bulk_backfill.py`, `src/zanzibar/graphindex/invariants.py`).
The three OPEN/latent divergences filed earlier today (the "fuzzer blind-spot hardening" entry
above) were root-caused and fixed — no longer file-and-pin, now closed with the strict xfails
flipped to plain regression pins. A **4th** divergence in the same family surfaced during
root-causing (previously unfiled) and is pinned too. The fixes are two independent processor
changes (Fix A — answer-level; Fix B — answer-benign canonical form), each mirrored into the
bulk backfill so built-vs-live equivalence holds. (The reg13 admission wart found by a scout in
the same session is its own entry directly above — cross-referenced here, not duplicated.)

### Fix A — audit-set `upos` lift for `derived-computed` / `derived-userset` leaves (both answer-level gaps)

**Root cause.** `DeltaProcessor._leaf_concretes` (the reconcile audit-set builder) lifted a
referenced tainted relation's residue `upos` (edge-free userset-shaped memberships, P4/D2) into
the audit set **only** for the `derived-ttu` / `derived-tupleset-ttu` leaf kinds — the X4b lift
landed 2026-07-13. The `derived-computed` and `derived-userset` branches pulled only
edge-justified incoming concretes off the closure, never the referenced relation's `upos`. (The
`neg` side was already lifted for **all** derived kinds via `_derived_leaf_neg_ids`; only the
positive `upos` side was asymmetric.) So a userset-shaped member recorded *only* in a referenced
relation's `upos` was invisible to any dependent whose leaf is a Computed alias or a concrete
userset over that relation; the dependent's residue stayed incomplete and `_check_derived`
answered **False** where the oracle + both set engines answer **True** — a graph *completeness*
gap (denies a real grant), same family as X4.

**Fix (`_leaf_concretes`, `derived-computed` + `derived-userset` branches; `_ttu_target_upos_nodes`
helper).** Both branches now lift the referenced relation's residue `upos` members into the audit
set — the direct analog of the X4b TTU lift. **Safety:** the lift only *widens* the candidate set;
membership is still decided by `plan.check_fn` (evaluation), so it cannot over-grant, and it reads
strictly-lower-stratum residues (no new cascade rounds, no quiescence risk). Mirrored into
`src/zanzibar/graphindex/bulk_backfill.py` (same two branches) so bulk build sees the same members. Closes:
- **xfail #2** `test_lookup_oracle.py::test_graph_from_chain_userset_through_boolean_ttu_arm` —
  flipped to a plain regression pin.
- **xfail #3** `test_lookup_oracle.py::test_graph_userset_subject_through_derived_wildcard_gap` —
  flipped to a plain pin.
- **NEW 4th divergence** (found by a planning probe, previously unfiled): a userset member of a
  granted userset **over a derived relation**. With `r0: [user] and [user]`, `r1: [user] or
  [doc#r0]`, `r3: [user] or [doc#r1]` and the writes `doc:d1#r0 → r1 @ dx`, `doc:dx#r1 → r3 @ dy`,
  `check(doc:d1#r0, r3, dy)` was graph **False** / oracle + both set engines **True** in **both**
  write orders. Pinned: `test_lookup_oracle.py::test_graph_userset_member_through_granted_userset_over_derived`.

### Fix B — state-functional `implicit` flag (the answer-benign canonical drift, divergence #1)

**Root cause (canonical drift, answer-benign).** Reconcile step 2a interned a recorded from-chain /
userset subject node with `implicit=False` **only when the node did not already exist**. A
pre-existing raw-endpoint node (default `implicit=True`) that then got recorded into a residue
`neg`/`upos` stayed `implicit=True` on the live path, while a bulk replay-from-zero interned it
fresh — order-dependent flag → live-vs-bulk canonical-form drift by exactly one node's `implicit`
bit. Answers, `audit_fixpoint`, and every check-parity were unaffected (this is the
2026-07-13 self-referential-TTU drift's analog in the PDerivedUserset path). Convergence direction
is forced *explicit* (core's "explicit is sticky" forbids demotion in the write path;
`_write_derived` / `_store_residue` pin explicit as edges transit).

**Fix — make the flag state-functional** (invariant target: a node is `implicit=False` ⟺ it owns a
residue row **∨** is referenced by any residue's `neg`/`upos` **∨** is an active derived-public node
with an incoming direct edge). Two symmetric halves:
- **promote-on-record** — new reconcile **step 2d** in `_reconcile` (plus the cheap
  `_reconcile_subject` path): every userset-shaped node still `implicit` in `neg | upos` is
  sticky-promoted to explicit. **Bare-entity ids are deliberately excluded** — their canonical
  convergence still relies on the existing implicit-GC + full-reconcile-prune dance (P4 #1), so
  the promote guard is `predicate != '...'` and `wildcard == ''`.
- **demote-on-release** — new `_demote_released_node` (+ helpers `_has_incoming_direct_edge`,
  `_any_residue_reference`) wired into the *survive* paths of `_gc_subject_node` /
  `_gc_public_node`. This is a **DELIBERATE, documented exception to core's "explicit is sticky"
  rule**, and it is *necessary*: promote-only reintroduces the drift one op later (hysteresis — a
  node recorded then un-recorded that survives on an unrelated reference would stay stuck explicit
  where a fresh build interns it implicit). On release, a node is demoted back to `implicit=True`
  unless a canonical explicit-reason still holds (owns a residue row, is referenced by any residue,
  or is a derived-public node holding an incoming direct edge).
- **N3 subtlety (worth recording).** The `_cross_object_recordings_possible` (N3) elision makes
  the fast `_residue_references` scan see only *cross-object* recordings — that is safe for the
  DELETE decision (refcount keeps the node alive regardless) but **wrong for the DEMOTE decision**,
  which must not miss a same-object reference. Hence the separate complete-scan `_any_residue_reference`
  used only on the demote path.
  > **SUPERSEDED 2026-07-26 — and the parenthetical above is exactly the false premise.**
  > "Safe for the DELETE decision (refcount keeps the node alive regardless)" is **wrong**:
  > `closure` leaves resolve candidates through the transitive closure, so they record
  > subjects that hold NO edge on the recording object, and refcount does *not* keep those
  > alive. That is a reproduced authorization escalation (ZT-P0-1) — see the 2026-07-26 entry
  > at the end of this file. `_cross_object_recordings_possible` and
  > `_RESIDUE_LOCAL_LEAF_KINDS` no longer exist; `_keys_referencing` always scans, so it and
  > `_any_residue_reference` are now identical in extension and survive as separate names only
  > because one gates deletion and the other demotion.
- **I6 extended** (`invariants.py`): userset-shaped `neg` subjects (`predicate != '...'`) and **all**
  `upos` subjects must be `implicit == False`. Tamper pin: `tests/test_invariants_derived.py::test_i6_upos_userset_implicit_bites`.
- **Bulk mirror**: `bulk_backfill.py` mirrors promote-on-record (no demote leg — a from-scratch
  build is state-functional by construction; an un-recorded node is simply never promoted). The
  built-vs-live equivalence suites stay green.
- Flipped **xfail #1** `test_hypothesis.py::test_pderived_userset_self_ref_cascade_replay_drift` to
  a plain regression pin. Both halves are covered end-to-end by the new
  `tests/test_self_referential_tuples.py::test_pderived_recording_promote_demote_hysteresis`.
- **Code-health note (scout observation, not a bug).** The `sp != '...'` userset branch of
  `_reconcile_subject` appears effectively unreachable in practice (userset-storage deltas force a
  full `_reconcile` rather than the cheap subject path), so its promote logic is belt-and-braces —
  correct if ever reached, but not exercised by the current write routing.

  *Resolution (2026-07-17, verified — the hedge made precise).* The branch is genuinely
  unreachable from the cascade, its sole caller. `_map_deltas_to_keys` routes every
  userset-subject delta on a `'userset-storage'` leaf to a full reconcile (blind-audit P3),
  and the only other `LeafFamily` kind, `'closure'`, cannot receive a userset-subject flip:
  its stored subjects are bare, and bare (`'...'`) nodes have no incoming edges (objects
  always carry a relation predicate; bridges target relation-predicated nodes), so no
  transitive userset path into a closure leaf exists. Kept correct-if-reached (not converted
  to an assert) as belt-and-braces against future routing changes; the argument is now also
  a comment at the branch itself (`processor.py::DeltaProcessor._reconcile_subject`).

### reg13 — cross-reference (not duplicated)

The graph vacuous-accept admission wart in `src/zanzibar/schema/rules.py::RuleSet.apply` (pure-union no-match
branch silently dropped a raw tuple where the set engine raises) was found by a scout in this same
session and is written up in its own dated entry directly above ("graph silently dropped
no-restriction-match writes"). It is a unanimity wart, not a completeness gap (0 rows materialized),
production-unexposed (`TupleSource` admits via the set engine first), and the fix narrows accepted
writes (raise, scoped to schema-derived rulesets).

### Scout campaign (recorded as evidence — no further findings)

Two read-only scouts swept for MORE gaps after the fixes: **(1) read/enumeration symmetry** —
`lookup` / `lookup_reverse` / `expand` / `_check_derived` / stars-folds / backfill enumeration
audited against oracle-composed references: **no further silent graph≠oracle omission** (it also
confirmed the X4-family fixes live). **(2) delta/fan-out/lifecycle** — ~3,800 randomized
remove-heavy sequences over 9 targeted schemas (cross-object userset fan-out, computed-chain
quiescence, from-chain removal, wildcard-mediated `target_feeders`, GC races, removal-order
permutations on the new lift sources): live ≡ replay-from-zero ≡ oracle throughout, `audit_fixpoint`
+ paranoia green; **zero confirmed findings**. The only code-health observation is the effectively
unreachable `_reconcile_subject` userset branch noted under Fix B.

### Fuzzer exclusions reverted (test-only; no active 2026-07-17 generator exclusions remain)

With the gaps closed, the earlier calibration was undone: `schema_asts`' `allow_usersets` default
was flipped **ON** (the G2 concrete-userset leaf is now fully fuzzed everywhere, not opt-in), and
the `ttu_in_boolean` knob was **removed entirely** (the G4 lookup-oracle gate now fuzzes the full
space — booleans × Computed × whole-definition + boolean-arm TTU × userset leaves over generated
derived schemas). No active 2026-07-17 generator exclusion remains. **Validation — full deep hunt
green** (`HYPOTHESIS_PROFILE=deep`, run in this session): the state-equality trio (3 passed, 87 s),
the stateful machines (3 passed, 310 s), the remaining hypothesis tests (14 passed, 629 s), and the
deep G4 gate (1 passed, 45 s). No falsifying examples.

**Formal scope:** unaffected. Every touched path is **outside `W4Fragment`**: the `upos`
userset-membership machinery and the derived-TTU/derived-userset/derived-computed lift shapes are
already-documented proof gaps (userset subjects on derived relations are edge-free, `computedOnly`),
and node `implicit` flags are **projected out** of the state-level gate by the extractor (P5, the
node-GC representation class). So the promote/demote lifecycle and the audit-set lift add processor
paths gated on tainted userset/`upos` state that in-fragment runs never produce, decided entirely
by projected-out flags or by strictly-lower-stratum residue reads — the state-level conformance gate
(`test_conformance_state.py`) is unaffected. The reg13 admission change only narrows accepted raw
writes (never loosens), toward a `matchDecl` guarantee the model already assumed. See
`formal/CORRESPONDENCE.md` §7 for the model↔code note. **NOTE: the phased `verify.sh` is being run
separately by the orchestrator and is NOT claimed green here** — only the `pytest`/hypothesis runs
above were executed in this session. *(Follow-up: the orchestrator subsequently ran the full gate
green — `verify.sh` lean sorry-free 412/412 / conf-heavy 68 / conf-rest 195 all PASSED plus the
6-seed fuzz sweep — recorded in `HANDOFF.md` 2026-07-17 and landed as commit `d517fb5`.)*

---

## 2026-07-23 — multi-instance set-engine support (HA); connected-store spec §2.4/§2.5

The connected-store spec (§2.4 admission, §2.5 freshness tokens) was written
**single-instance**: one `TupleSource` per store, one online evaluator, tokens
consumed only on `ConnectedStore.check`. The code now adds the multi-instance
discipline — several `TupleSource`/`ConnectedStore` instances (one `Session` each)
sharing a store, each set engine instance-local in-memory and synced from
`TupleLog`. Additive; no single-instance behavior changes.

The new / relocated mechanisms:

1. **`SetEngine.apply_logged`** (`src/zanzibar/setengine/engine.py`) — trusted replay of one
   *committed* log row into in-memory state only (no validation, no DB writes). It
   performs exactly the `_apply_add`/`_apply_remove` sequence `rebuild()` would, so
   the state after tailing a log prefix equals a rebuild at that prefix
   (rebuild-prefix equivalence). Presence mismatches (ADD of a present tuple, REMOVE
   of an absent one) are HARD `RuntimeError`s, never op rejections — the log is
   admission-validated and applied exactly-once, so a mismatch means the caller's
   watermark is corrupt (mirrors the apply step's corruption guard).

2. **`TupleSource.catch_up_evaluator`** — tails committed log rows past
   `evaluator_watermark` (`apply_logged` per row, watermark advanced to each applied
   id) until the read comes back empty. **O(delta)** where `refresh_evaluator` is
   O(store). Two caveats carried in the docstring: (X2) the rows tailed are *this
   session's* read snapshot — a long-lived read session must `rollback()` first to
   advance its snapshot; and after a rollback of the instance's OWN uncommitted write
   the watermark may claim an id that never committed, so callers must
   `refresh_evaluator()` after rolling back their own writes (the pre-existing
   contract, unchanged). **Gap-freedom** rests on the writer lock discipline below.

3. **`_lock_source` + the write critical section** — `add`/`remove` now run
   `_lock_source()` → `catch_up_evaluator()` → validate → `_append`, one transaction.
   `_lock_source` takes a `FOR UPDATE` lock on the store's `SchemaRecord` row
   (transaction-memoed on `Session.get_transaction()` identity, mirroring
   `ReachabilityIndex._lock_store`). Under the lock no new commit can appear, so
   duplicate detection / remove-existence / cycle parity validate against **current
   committed state**, not a stale local cache. **LOCK ORDERING**: source lock
   (`SchemaRecord`) is taken before the graph store lock (`Store`, inside
   `advance_index`) — one global order, deadlock-free.

   **This closes a latent, pre-existing real bug — not merely a new-feature
   invariant.** `_append` flushes the log row's autoincrement id, and that flush used
   to happen *before any lock*, so two concurrent writers on PostgreSQL could
   interleave such that log ids **committed out of id order**. A tailer (or
   `advance_index`'s cursor) advancing on `id > watermark` could then step past the
   lower id before it committed and **permanently skip that row**. With the append
   inside the critical section, ids commit in id order per store and `id > watermark`
   tailing can never skip a row. This hazard existed in the single-instance code path
   too whenever two sessions wrote concurrently on a real ordering-sensitive engine.

4. **`TupleSource.check(at_least=…)`** — the freshness token (§2.5) is now honored on
   the source's own check, not only `ConnectedStore.check`: if
   `evaluator_watermark < at_least` it catches up O(delta), then raises `StaleRead`
   if the token is still not visible in this session's snapshot.

5. **`StaleRead` relocated** from `store.py` to `source.py` (it is raised first by
   `TupleSource.check`); **still re-exported** from `zanzibar.connectedstore.store` for
   backward compatibility.

6. **`ConnectedStore.check` fallback tails instead of rebuilding** — when the index
   lags the token and the fallback set engine also predates it, the fallback now
   `catch_up_evaluator()`s (O(delta)) rather than a full O(store) rebuild.

7. **`SetEngine.result_keys` + `LookupResult` instance-locality warning**
   (`src/zanzibar/setengine/engine.py`) — `LookupResult.node_ids` are recycled instance-local
   interner ids, meaningless to another instance/process over the same store;
   `result_keys` translates them to the stable `(type, name, predicate)` surrogate
   keys — the portable form for any service boundary (`markers` are already
   portable). Made explicit now that multiple instances share a store.

**Consistency model.** Every instance's state is the fold of an exact *prefix* of the
store's log (prefix consistency — instances differ only in recency, never sideways);
un-tokened replica reads are bounded-stale by tail cadence; read-your-writes / causal
via the log-id `at_least` token. **Cost trade (single-writer):** the lock never
contends and catch-up is one empty indexed SELECT, so a degenerate single-writer
deployment pays one `FOR UPDATE` SELECT (no-op-rendered on SQLite) + one empty log
SELECT per write — correctness-over-perf, deliberate.

**Out of scope** (unchanged): snapshot / "at exactly" reads; cross-store tokens (X6);
`at_least` on `lookup`/`expand`; instance gossip (the DB log is the only channel);
schema-version skew (write-once schemas).

**Formal scope:** unaffected — see `formal/CORRESPONDENCE.md` §7 (multi-instance
scheduling is out-of-model; a lagging replica's state is the fold of an
admission-validated log prefix, and every prefix is a valid store, so T1 applies
pointwise per prefix; `apply_logged` replays the exact `rebuild()` sequence, so no
modeled algorithm changed).

---

## 2026-07-26 — ZT-P0-1: the N3 `_keys_referencing` elision WITHDRAWN (it was unsound)

Found by the zero-trust review (`docs/history/handoff-status-2026-07.md` "Zero-trust review 2026-07-26" (archived from `HANDOFF.md` 2026-07-29), item
ZT-P0-1). **This was a real authorization escalation, not a canonicalization wart:**
`check` returned ALLOW where the oracle returned DENY. Reproduced, then fixed, then
pinned by `tests/test_reg14_residue_gc_elision.py`.

**What was wrong.** `DeltaProcessor` used to skip the `Residue` scan in
`_keys_referencing` on any schema whose every leaf kind fell in a whitelist
`_RESIDUE_LOCAL_LEAF_KINDS = {'closure', 'derived-computed'}` (the N3 perf item,
2026-07-14). With the scan elided, `_residue_references` returned False
unconditionally, so `_gc_subject_node`'s guard stopped protecting nodes.

The whitelist's stated justification was that these kinds' recordings are "always
LOCAL … not cross-object". **That is the wrong property.** What GC actually needs is:

> (P) the recorded subject id's node holds a DIRECT-EDGE-justified position on the
> recording object, so that object's `reference_count` accounting keeps the node alive
> independently of the recording.

`closure` violates (P): `_leaf_concretes(kind='closure')` resolves candidates through
`_incoming_concretes` → `idx.lookup_reverse` — the **full transitive closure**, not the
raw stored tuples the old comment claimed. So a userset node reachable only
transitively (`group:g1#member → group:g2#member → doc:y#a.0`) is recorded on `doc:y`
while holding no edge there. `derived-computed` violates (P) too, since the 2026-07-17
Fix A lift added `_ttu_target_upos_nodes` to its branch (edge-free lifted memberships);
`reference_count` happens to still protect those nodes, but only by accident of the
current leaf set, so it cannot carry the safety argument.

**The failure sequence.** Removing the chain edge drops the userset node to
`reference_count == 0`. Both affected keys take the cheap path; the first un-records and
DELETES the node (the elision reports nothing referencing it); the second then finds
`s_node is None` and skipped its whole update block, so the stale id was never pruned.
SQLite then recycles the freed rowid onto an unrelated principal and the surviving
`upos` entry vouches for it at an object it was never granted on.

**Fix: the elision is removed entirely** — `_keys_referencing` now always scans. Option
(b), narrowing the whitelist, was rejected because the safe residual set is **empty**
(every remaining kind records from-chain (X4a) or lifted (X4b) usersets that are
edge-free by construction), and because (P) is a property of *candidate-resolution*
code, which widened twice without the whitelist noticing. The rationale comment is
replaced by an `N3 WITHDRAWN … DO NOT RE-INTRODUCE` block stating (P) formally. If this
scan must ever get cheaper, the answer is a subject-id → residue **index** maintained in
`_store_residue`, never a leaf-kind whitelist.

**Cost.** Negligible, and much less than it looks: `_any_residue_reference` already ran
the identical full scan with per-row JSON decode on every node-release path on every
schema. Measured (interleaved A/B, min-of-3): **+4.3%** on a synthetic all-`closure`
worst case, **below noise** on the real suite.

**Second barrier (ZT-P0-2).** The comment claiming `_reconcile_subject`'s `sp != '...'`
branch is "UNREACHABLE from the cascade today" was **wrong** — closure leaves do store
untainted-userset subjects, so that branch is reached in exactly this sequence. It is
corrected, and the `s_node is None` early-skip now **escalates to the full-object
reconcile** instead of no-opping: the fix above prevents the processor from deleting a
recorded node, but `ReachabilityIndex.remove_node` deletes its subject node
unconditionally and is not owned by the processor, so a missing node remains reachable
from outside. Escalation drops dead ids by construction (the same policy
`_map_deltas_to_keys` already applies when the node is missing at map time).

**`bulk_backfill.py`: no mirror needed.** It has no GC, is add-only from empty, and its
`_Residue.neg/upos` hold `NodeKey` tuples rather than int ids — so the dangling-id /
rowid-recycle class cannot arise there at all. `tests/test_bulk_build.py` (the
byte-identity differential gate) passes unchanged.

**Why no corpus caught it.** The trigger needs all three at once: an all-whitelist
schema, a *transitive* userset chain into a tainted relation's closure leaf on **≥2
objects**, and the chain edge removed in one op so both objects flip in one cascade
round. No corpus or generator built that conjunction; two earlier fuzz sweeps missed it
for specific structural reasons (no userset chain in one, a wildcard bridge keeping
`reference_count > 0` in the other).

**Formal scope: no Lean change owed, and the divergence NARROWED.** There is no Lean
counterpart to `_keys_referencing`, node GC, or residue-reference scanning (grep: zero
hits), so no modeled definition described the elided code. The Lean model never had an
elision, so removing it moves Python *toward* the model. See `formal/CORRESPONDENCE.md`
§8.1. The escalation branch lands inside the already-recorded unmodeled
`_reconcile_subject` cheap-path gap (`formal/ARCHITECTURE.md`), not a new one.

**Gate.** `pytest tests/` 610 passed; `HYPOTHESIS_PROFILE=deep tests/test_hypothesis.py`
20 passed; a 75-seed post-fix sweep (3 boolean schemas × 25 seeds × 45 random
add/remove ops, checking dangling ids + I1–I6/I10 + full-grid `check` == oracle after
every op) clean — and confirmed to be a real net: restoring the elision makes the same
sweep fail at `ttu-mix seed=0 step=14`.

---

## 2026-07-26 — ZT-P1: security + operational-envelope hardening (zero-trust review)

Companion to the ZT-P0-1 entry above. All items found by the zero-trust review recorded
in `docs/history/handoff-status-2026-07.md` "Zero-trust review 2026-07-26" (archived from `HANDOFF.md` 2026-07-29); every one was confirmed by execution
before being fixed. **Scope decisions on the last three were made by the repo owner**
(caps vs no caps, auto-configure vs warn, raise vs log) and are recorded as chosen.

**ZT-P1-1 — identifier validation accepted a trailing newline (and 257 chars).**
`_IDENTIFIER_RE` was anchored `^...$`; Python's `$` also matches immediately BEFORE a
trailing newline, so `alice\n` validated end-to-end through `SetEngine.add_tuple`, and
because the newline is not consumed by the `{1,256}` repeat, so did 257-character names
ending in one — a control character reaching persisted identity strings, and an
off-by-one against the bound documented in the module header. Now `\Z` + `re.fullmatch`.
Pin: `tests/test_reg15_security_hardening.py`.
*En route:* the review's claim that `*` and `...` are "outside the charset" is **wrong** —
`.` IS in the charset, so `...` is charset-valid. Re-probed: relations named `...` or
containing `.` are separately rejected (the `.` reservation for compiled leaf
predicates), and a mere object/subject NAME of `...` cannot collide with a
predicate-position sentinel. No principal confusion — but for a stronger reason than the
one originally given.

**ZT-P1-2 — 16 load-bearing safety checks vanished under `python -O`.**
`src/zanzibar/graphindex/core.py` (plus one in `processor.py`) expressed store invariants as bare
`assert`s. Three were the only guard on their path: the batch/bridge expansion **cycle
detector** (bypassed ⇒ unbounded path counts ⇒ permanent phantom reachability ⇒ **stale
ALLOW**), the two **refcount-underflow** guards (⇒ GC stops, silent divergence from the
set engine), and the `remove_node` **dangling-edge post-condition** (on a table with no
enforced FKs, where SQLite rowid reuse can later repoint the row at an unrelated
principal). All converted to `raise InvariantViolation(...)`, following the existing
`blind-audit C3` precedent that had already converted exactly one such assert and not
generalized it. `InvariantViolation` subclasses `AssertionError`, so this is
backward-compatible with callers/tests catching `AssertionError` — no test was weakened.
**The durable pin is structural**: an AST test asserts these two modules contain NO
`assert` statement at all, so a future invariant written as an assert fails immediately;
plus `-O` subprocess tests, and a control proving `-O` really strips asserts (otherwise a
green result could be a false negative).

**ZT-P1-3 — the I1–I13 invariant layer was never reachable from production.**
`install_paranoia` had exactly two callers, both tests; `ConnectedStore` never called it
and exposed no flag, so every runtime detector for the corruption classes in this review
was dark in production — **including the I6 dead-node-id check that catches ZT-P0-1**.
Now `ConnectedStore(paranoia=...)` + `ZANZIBAR_PARANOIA`, with three tiers: `off`,
`residue` (the I6 residue-hygiene family; O(residue rows), pre-commit only) and `full`
(`check_invariants` + the delta-scoped BFS verifier, what tests get). Clause code is
SHARED with the full checker, not duplicated, so the tiers cannot drift.
**Default is `off`, on measured evidence** — interleaved A/B, min-of-3: `residue` costs
**+4.3%** at 162 writes and **+5.7%** at 478, i.e. it grows with store size (the scan is
O(objects carrying derived state)); `full` is +124%/+303%. Shipping a silent ~5%-and-
rising write regression was judged worse than an accurate docstring, which now carries
these numbers and recommends operators set `ZANZIBAR_PARANOIA=residue`. **I5 was
deliberately kept OUT of the cheap tier** — as written it is a full `Edge` scan, which
would have quietly made "cheap" O(store); that boundary is itself pinned by a test.

**ZT-P1-7 — a caller `begin_nested()` silently disabled BOTH locks.** `_lock_store` /
`_lock_source` memoized on `session.get_transaction()`, which returns the ROOT
transaction even inside a savepoint. Take the lock in a savepoint, roll it back
(PostgreSQL RELEASES locks acquired inside it), and the next call matched the memo and
took no lock. The `Session` is caller-supplied and speculative-write-in-a-savepoint is an
ordinary pattern. Memo keys are now the `(root, nested)` pair. The P12a short-circuit
within one transaction is preserved (pinned).

**ZT-P1-4 — both documented locks were silent no-ops on SQLite. DECISION: auto-configure
+ fail loud.** `with_for_update()` compiles to a plain SELECT on pysqlite (no dialect
branch existed anywhere), and pysqlite's default empty-string `isolation_level` runs
SELECTs in autocommit — so a write's check-then-act admission was not atomic, and two
default-configured writers could both pass admission (duplicate / remove-existence /
cycle parity) against a state their combined result invalidates. The working recipe
existed ONLY in the test harness. Now: off SQLite, `SELECT ... FOR UPDATE` unchanged; on
SQLite, a **no-op UPDATE of the same lock row**, which takes the RESERVED write lock for
the rest of the transaction and promotes the connection into a real transaction
(verified: a second connection's write blocks, and it locks even when it matches zero
rows). `SQLITE_BUSY` is now handled at all (there was no retry anywhere): the
connection's `busy_timeout` is floored to 10 s — SQLite's busy handler IS the correct
backoff — plus a bounded statement-level retry for the residual WAL write-after-read
case.
**Now raises `WriteLockUnsafe` at construction** (SQLite binds only, by empirical probe
rather than config guesswork) for: SQLAlchemy `AUTOCOMMIT`; pysqlite `isolation_level=None`
with no `BEGIN` listener (half the recipe); sqlite3 `autocommit=True`. Explicitly NOT
raising: pysqlite's default (the whole existing suite) and the full recipe.
**Caller-visible:** opening a ConnectedStore on SQLite now performs one write, so a
read-only SQLite file can no longer be opened.

**ZT-P1-5 — watermark advances could skip log rows permanently, and `at_least` then
certified the stale answer. DECISION: contiguity-check and raise.** `advance_index` did
`cursor.applied_log_id = rows[-1].id` and `TupleSource.add/remove` did
`max(watermark, token)`, both assuming the preceding catch-up was complete. Under a
pinned read snapshot it is not — **MySQL/InnoDB defaults to REPEATABLE READ** — so a
concurrent commit stays invisible, the catch-up tails nothing, the watermark jumps past
those rows, and they are never applied again. `check` then returns ALLOW forever
*including under `at_least`*, because `_fresh_enough` compares against the bogus
watermark. (`source.py` already used the correct pattern elsewhere: "Assignment, not
max".) Both advances are now contiguity-checked, raising the new retryable
`WatermarkGap` (distinct from `StaleRead` — nothing is corrupt; a fresh snapshot fixes
it). `log_gap` is free in the contiguous case (an interval of N ids with N applied has no
room for a skipped one) and otherwise uses a LOCKING read, because the row it hunts is
exactly the one a pinned snapshot hides. `assert_read_isolation` at construction rejects
`REPEATABLE READ` / `READ UNCOMMITTED`; skipped on SQLite (pysqlite reports
`SERIALIZABLE` regardless, and SQLite fails a stale-snapshot write loudly rather than
hiding rows). **Caller-visible: MySQL/InnoDB at its default isolation level now refuses
to open** — pass `isolation_level="READ COMMITTED"`.

> ⚠ **EVIDENCE CAVEAT (2026-07-26) — none of this was exercised against a real MySQL or
> PostgreSQL server.** `requirements.txt` is `pytest / sqlmodel / pyroaring /
> hypothesis`; there is no MySQL or PostgreSQL driver in the tree and every test runs on
> in-memory SQLite. Concretely:
> * the **hazard** (an InnoDB REPEATABLE READ read view pinned at the first read, so a
>   concurrently-committed log row stays invisible for the rest of the transaction) is
>   **reasoned from documented InnoDB semantics**, not observed here;
> * `assert_read_isolation` is unit-tested against a **fake session** that merely reports
>   a dialect name and level (`tests/test_zt_p1_hardening.py`'s `_FakeSession('mysql',
>   …)`) — it has never rejected a real server;
> * the **gap detection itself IS genuinely tested**, but by SYNTHESIZING an invisible
>   commit (hiding a row from `log_rows`) on SQLite to imitate what InnoDB would do. That
>   proves `log_gap`/`WatermarkGap` fire on the state; it does not prove real InnoDB
>   produces that state.
>
> This is the SAME class as the standing CS-1 caveat the zero-trust review itself filed
> ("the `FOR UPDATE` semantics that make this hold on PostgreSQL/MySQL are *reasoned
> about, not CI-tested*") — the fix adds a second layer of reasoned-but-untested
> behaviour on top of the first, and the same is true of ZT-P1-4's `FOR UPDATE` arm
> (only the SQLite arm was empirically verified: a second connection's write blocking,
> and the lock being taken on a zero-row UPDATE). **Do not read "now refuses to open" as
> "verified to refuse to open."** Settling it needs a real MySQL and PostgreSQL in CI —
> which would also finally close CS-1 and the Phase-7 concurrency gap, and is the single
> highest-value untested surface in the system.

**ZT-P1-6 — no resource bounds. DECISION: fix the crash only, no admission caps.**
Nothing that is accepted today became rejected. The fixed half: `SetEngine.check`'s
`sat`/`member_via_usersets` recursion was depth-linear, so a ~1,500-long `group#member`
chain — accepted without complaint, because the write path is iterative — made every
subsequent read raise `RecursionError` permanently, `lookup` worst of all (it sweeps
every declared `(type, relation)`). `check`/`expand` are now generator/trampoline-driven
on an explicit heap stack, so evaluation is depth-independent. **The Tarjan-lowlink
memoization and provisional-False cycle guard are preserved exactly** — verified by
differential, not by inspection: 68,400 `check` comparisons against the old code lifted
verbatim (4 schemas × both `SetOps` × 25 mutation states), plus a cycle-focused pass over
object-level `parent` rings where the guard genuinely fires (10/24 states) — **0
divergences vs the old code and 0 vs the oracle**. Not slower on real workloads
(explicit short-circuit loops offset the driver); a synthetic chain-heavy microbenchmark
shows `check` +~55%. Pins in `tests/test_zt_p1_hardening.py`, including a test that
crushes `sys.setrecursionlimit(60)` and shows a control recursion dying while a 300-link
chain still evaluates.
**Left unbounded by decision:** the N² closure amplification (240 tuples → 14,640 closure
rows in 5.1 s), which runs inside `advance_index` holding both locks, and outbox
retention (the outbox is still append-only with no DELETE anywhere).

**Formal scope: no Lean change owed for any ZT-P1 item.** ZT-P1-1/-2/-7 are
admission/guard hardening below the model's abstraction. ZT-P1-6 is below it too:
`formal/CORRESPONDENCE.md` §2 already records that `SetEngineModel.check` is NOT an
algorithm twin of `SetEngine.check` (the model is a pure fuel recursion; the shipped
evaluator is a memoized DFS), and the row that IS a twin claim — the `expand` family —
keeps the same modeled algorithm, only relocating its frames from the C stack to the
heap. ZT-P1-4/-5 are the concurrency/persistence layer, explicitly out-of-model
(`CORRESPONDENCE.md` §7, multi-instance scheduling).

**Gate at time of writing:** `pytest tests/` **685 passed**; `verify.sh lean` PASSED
(455/455 audits, floor 455, 0 holes); conformance 4×89 = 356 across `conf-tile:I/4`.

---

## 2026-07-26 — ZT-P5: stale dismissals re-adjudicated by PROOF or REPRO (+ one NEW divergence)

Re-adjudication of `docs/history/handoff-status-2026-07.md` "Zero-trust review 2026-07-26" (archived from `HANDOFF.md` 2026-07-29) §P5 under the
owner's "ignore the ignore" standing instruction: every past dismissal is an
unproven assumption until re-tested, and a constructed counterexample or a
structural derivation beats prose. INVESTIGATION ONLY — no product code was
changed here; the new pins live in `tests/test_zt_p5_readjudication.py`.

### ★ NEW DIVERGENCE (accept/reject parity) — `folder:* parent folder:*`

**Found while disproving reg11.** On **reg11's own schema**, with **one write**:

```
model
  schema 1.1
type user
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user] or viewer from parent
```
`object_wildcard_shapes = {('folder','parent')}`; write
`folder:*  parent  folder:*` (star SUBJECT **and** star OBJECT).

* **graph index: ACCEPTED.** `RuleSet.apply` routes it to
  `folder:*#viewer @ folder:*#viewer`, which is NOT a self-loop in the graph
  because the wildcard node is position-split (spec §1.2/§1.3): the edge is
  `w_any(folder,viewer) -> w_all(folder,viewer)` between two distinct `node`
  rows (`wildcard='any'` / `'all'`). The cycle check does not fire.
* **set engine: REJECTED** on both `SetOps` ("would create a cycle in the userset
  membership topology"). `ConnectedStore` is therefore NOT exposed — `TupleSource`
  delegates admission to the `SetEngine`. The exposure is `WildcardIndex` used
  directly (a public API, and the validation matrix's `GraphBackend`).
* **DETONATION, verified.** After the graph accepts it, `(folder,viewer)` is in
  BOTH `bridged_in_shapes` and `bridged_out_shapes`, so every present-or-future
  concrete `folder:x#viewer` carries the in-bridge **and** the out-bridge and the
  `w_any -> w_all` edge closes a data cycle. An innocent later
  `user:v viewer folder:q` is then **permanently graph-REJECTED** while set engine
  and oracle accept it. I1–I13 stay **GREEN** on the state, so no invariant
  catches it.
* **Why the 2026-07-17 gate misses it.** `_reject_doubly_bridged_shapes` uses the
  NARROW left factor `wildcard_userset_restriction_shapes(ast)` (literal `T:*#p`
  restrictions) rather than `bridged_in_shapes`. That narrowing (the "Precision of
  the criterion" paragraph of the 2026-07-17 F1/F2 entry) was justified by:
  *"star-tupleset through-shapes … are NOT writable usersets and cannot mint a
  persistent `w_any` node — reg11's dangerous writes self-cycle and are rejected on
  both backends, so nothing detonates."* **That sentence is false.** Here the
  through-shape `(folder,viewer)` (derived from `[folder:*]` on the tupleset
  `parent`) is exactly what mints the persistent `w_any -> w_all` path, and it does
  detonate. Under the COARSE criterion (`bridged_in ∩ bridged_out ≠ ∅`) this schema
  IS doubly bridged and would have been rejected.
* **Pins:** `tests/test_zt_p5_readjudication.py::test_zt_p5_star_subject_star_object_tupleset_write_parity`
  (**strict xfail** — it pins a genuine divergence; flip it when fixed, never relax
  it), `…_current_behaviour_documented` (pins today's asymmetry so a silent change
  in either direction is caught) and `…_connectedstore_is_not_exposed_…`.
* **Preconditions, delimited empirically** (3 schemas × 2 OWC sets × 3 write
  shapes): the divergence needs (i) the star-SUBJECT **and** star-OBJECT tupleset
  write — `folder:x parent folder:*` (reg11's own case) and `folder:* parent
  folder:x` (reg9's) are both rejected by BOTH backends; (ii) a TTU whose head and
  target are the SAME relation (with `admin from parent` the routed edge is
  `w_any(folder,admin) -> w_all(folder,viewer)`, different shapes, no latent cycle
  — all backends accept); (iii) any TTU at all (with no TTU all backends accept).
* **Why the gate missed it — the exact blind spot.** The star-bridge fuzzer DOES
  draw this tuple: `_star_bridge_pool` emits `('...', T, '*', 'parent', T, '*')`
  whenever `(T,'parent')` is in the drawn object-wildcard set. What it cannot draw
  is a **self-referential TTU**: `_star_bridge_schema` is always
  `B: [user] or A from parent` with `A != B` drawn distinct, so precondition (ii)
  never holds and the write is unanimously ACCEPTED there (verified: on the
  fuzzer's own schema with `(T,'parent')` object-wildcarded, all three backends
  accept). Conversely the self-referential TTU DOES appear — it is reg11's schema
  and `owc_star_ttu.fga` — but reg11 is a hand-written pin that only writes
  `folder:a parent folder:*` (concrete subject), and `OWC_STAR_TTU_SHAPES` omits
  `(folder,parent)` so `_owc_star_ttu_pool` never emits a star-OBJECT `parent`
  tuple at all. The two halves of the precondition are each covered; their
  CONJUNCTION is generated by nothing in `tests/` or `formal/conformance/`.
  **Cheapest generator fix:** let `star_bridge_configs` sometimes draw `A == B`
  (a self-referential TTU).
* **NOT FIXED here** (investigation scope). A fix is a compile-gate or cycle-check
  change and needs the full gate + its own review. Candidate directions: restore
  the coarse `bridged_in ∩ bridged_out` criterion (it over-rejects the legal reg11
  class, so it needs a carve-out that is not the current one), or make the graph's
  cycle check see the `w_any -> w_all` edge as the latent cycle it is.

> **FIXED 2026-07-26, later the same day** — correction appended 2026-08-20 (row `HS-2`),
> because for three weeks this bullet was the only thing a reader of this entry saw and it
> says "NOT FIXED". The second candidate direction is what landed:
> `src/zanzibar/graphindex/wildcard.py::WildcardIndex._reject_star_self_edge` refuses the routed
> `w_any(T,p) → w_all(T,p)` edge at WRITE time when the shape is in
> `bridged_in ∩ bridged_out` — see the `## 2026-07-17 — F1/F2 CLOSED` entry, whose
> "Precision of the criterion" paragraph carries the design and the reason it is not a
> compile-time rejection. The strict xfail this bullet left behind, the over-rejection
> worry and the generator blind spot named below are all pinned now; the pin names are
> listed once, in [`latent-gaps.md`](latent-gaps.md)'s "Closed" section, which is also
> this entry's live latent status. They are deliberately NOT copied here — a test rename
> would rot a copy in an append-only file that cannot be edited to fix it.

### Target 1 — reg11's "the multi-hop out-bridge generalization is unreachable": **DISPROVED**

reg11 argued: *"Any derived edge INTO `w_all(T,p)` is minted by a
`T:x <tupleset> T:*` write whose own subject is a same-shape concrete `T:x#p`,
which the out-bridge immediately reaches back — so such a write always self-cycles
at admission and can never persist for a later write to build a longer loop on."*

That is true only of reg11's own schema, where the TTU reads the SAME relation it
defines (`viewer: … or viewer from parent`). With a TTU whose TARGET differs from
its HEAD (`viewer: [user] or admin from parent` — the reg10 shape), the edge into
`w_all(folder,viewer)` is minted from `folder:a#admin`, a **different** shape that
the out-bridge does not reach back. Verified: `folder:a parent folder:*` is
**ACCEPTED and PERSISTS** on both backends; a later `folder:a#viewer admin
folder:a` closes the genuine **multi-hop** loop
`folder:a#admin -> w_all(folder,viewer) ->[out-bridge] folder:a#viewer ->
folder:a#admin` and is rejected by both. Parity holds in this instance — what is
disproved is the reachability argument, which is what licensed leaving the class
unfuzzed. Pinned: `…::test_zt_p5_reg11_multihop_out_bridge_IS_reachable`.

**Bounded negative result** (evidence, NOT a proof — stated bounds):
* Family A — one object type `folder`; relations `{parent:[folder,folder:*], a, b}`;
  restriction subsets of `{user, folder#a, folder#b, folder:*#a, folder:*#b}` of
  size 1–2; optional `{a|b} from parent` arm; `object_wildcard_shapes` any
  non-empty subset of `{(folder,parent),(folder,a),(folder,b)}`; write sequences of
  2–4 tuples from a 33-tuple pool always containing a `folder:*`-OBJECT write.
* Family B — two object types (`folder`, `doc`) with cross-type tuplesets and
  `remove` ops; write sequences of 2–4.
* ≈1,720 admissible randomized trials in total: family A ≈265 (seeds 1, 7) plus a
  344-trial family-A sweep with the star-subject/star-object class excluded from
  the pool; family B ≈1,112 (seeds 3–6, 8). **Every** admission divergence found
  was the single class filed above (7 hits); **zero** answer-level divergences were
  found anywhere, and the 344-trial exclusion sweep found **zero** divergences of
  any kind.
* A deterministic ≈72-state slice is pinned as
  `…::test_zt_p5_bounded_search_object_wildcard_out_bridge_no_further_divergence`
  so the negative result is executable rather than asserted.

### Target 2 — the from-chain TARGET note's *reachability* half (2026-07-13 X4 §1): **DISPROVED**

The note said: *"if a from-chain TARGET were an untainted subject-wildcard-bridged
shape with grants already sitting in its `w_any` … No currently-compilable schema
class reaches this shape."* It is reachable. **Structural route:**
`_from_chain_keys` fires for leaf kind `derived-ttu`, which `_build_plan_tree`
produces when `_is_pure` is false — i.e. when **some** parent type of the tupleset
has a TAINTED `target_rel`. But `_from_chain_keys` enumerates **all** stored
parents, so a parent of a DIFFERENT type whose `target_rel` is UNTAINTED yields
exactly the excluded shape. (A second route: `derived-tupleset-ttu`, where the
TUPLESET is tainted, leaves the target unconstrained outright.)

Minimal repro (`tests/…::test_zt_p5_from_chain_target_shape_IS_reachable`):
`doc.fparent: [folder, team]`, `doc.viewer: member from fparent`, with
`team.member` tainted (`[user] but not tblk`) and `folder.member` UNTAINTED and
bridged-in via `folder.shared: [user, folder:*#member]`. Writing the grant
`folder:*#member shared folder:g` FIRST puts it in the `w_any` before the
from-chain intern; then `folder:f1 fparent doc:d1` makes reconcile step 2a intern
`folder:f1#member` FRESH mid-cascade and `_ensure_bridges` mints
`folder:f1#member -> w_any(folder,member)`, whose closure reaches the pre-existing
grant `folder:g#shared` — the note's "new bridge-fed truth".

**The note's OTHER half is not contradicted.** No misbehaviour was observed: 400
randomized trials over a family varying the grant relation's operators
(`but not` / `and` / `or` / nested), the TTU's operators and the write order —
88 of which reached a FRESH untainted+bridged from-chain intern — produced 0
admission divergences, 0 answer divergences vs the oracle, 0 invariant violations
and 0 `audit_fixpoint` failures (re-run clean on 3 seeds). A plausible structural
reason: the grant that puts edges in the `w_any` is itself a wildcard-userset
grant, which puts the shape in the granting relation's residue `stars`, so a later
concrete of that shape is already covered and needs no new recording. **That is a
hypothesis, not a proof** — it is not established for intersection-rooted grant
relations, and no bounded search was run over `>2` strata.

### Target 3 — the object-wildcard corpus at STATE level: Python side CLEAN, **Lean side STILL UNVERIFIED**

`FINAL_REVIEW.md` §3 / `ARCHITECTURE.md` §6 infer "the fragment exclusions are
proof-scope, not observed divergence" from a 2026-07-12 CHECK-level probe — the
same inference that failed at STATE level on 2026-07-17. The Lean half cannot be
settled from here (`formal/` was out of scope for this session). What was
established Python-side:

* **Live == rebuild.** Exhaustively to K=2 over the formal `object_wildcard`
  corpus's 6-tuple space and an object-wildcard TTU corpus's 7-tuple space, the
  LIVE `ConnectedStore` state equals `build_index(bulk=False)` and
  `build_index(bulk=True)` on all four canonical projections (nodes / edges /
  residues / outbox, natural keys), with I1–I13 green on all three states.
  Exhaustive K=3 was also run clean in-session (42 + 64 stores).
* **Order independence.** The live state is a function of the tuple SET, not the
  write order (the property the 2026-07-17 stale-fanout bug broke) — pinned over
  the K=3 stores of the TTU corpus.
* **The RICH corpus.** 160 randomized trials (4 seeds) over
  `tests/fga_schemas/owc_star_ttu.fga` (object wildcards + star tupleset parents +
  group usersets + a boolean `restricted`), stores of 3–10 tuples, each checked
  for live-vs-rebuild, live-vs-bulk, order independence over 3 shuffles, and
  add-then-remove state restoration: **0 problems**.

**What would settle the remaining half:** a `formal/` state-level conformance run
(the exact edge+residue equality extractor used by `test_conformance_state.py`)
over the `object_wildcard` corpus. It is currently EXCLUDED from `GRAPH_FRAGMENT`
for a stated proof-scope reason (`BareStarStore` requires concrete stored
objects), so the state extractor has never been pointed at it. Until that runs,
the §3/§6 sentence should be read as *"no Python-side state divergence observed
(bounded)"*, not as *"no state divergence"*.

**Disposition → [`latent-gaps.md`](latent-gaps.md) "Target 2" / "Target 3"** (moved there
2026-08-20, row `HS-2`). The `Target 2` / `Target 3` citation keys are carried over
verbatim as section titles there; the rest of each title is re-scoped to the still-open
half, so the two files' headings are NOT byte-identical and only the key travels. The
disposition — whether they are still open, what would close them, and the standing "do not
chase speculatively" instruction — is *rewritable* status, and a dated ledger entry is the
one place it must not live. What stays here is the 2026-07-26 evidence above. Everything
else in this ZT-P5 entry is closed; the closures are listed in `latent-gaps.md`'s "Closed"
section so nothing here has to be re-adjudicated from its tense.

### Target 4 — the `group_userset` enum exclusion: **CONFIRMED CORRECT** (the backends agree)

The review flagged the exclusion as an unadjudicated ADMISSION-DOMAIN difference —
the reg9/reg10/reg13 bug class. It is not one. Enumerating **all 299 stores** of
the shape's 12-tuple declared space at the enum module's own K=3 and feeding each
store to both backends:

* set engine rejects at least one write on **132** stores; graph rejects on
  **132**; **per-write admission disagreements: 0**;
* over **all permutations** of every store: **0** mismatches and **0**
  order-dependent stores (a store admissible in some order but not another);
* on the 167 fully-admitted stores, graph == both `SetOps` == oracle over a
  16-query grid: **0** answer divergences.

So the rejections are a property of the SHAPE (self-referential nested groups are
cyclic, and this repo's write/compile-time acyclicity strictness is the standing
documented deviation), not a backend disagreement. Pinned exhaustively as
`…::test_zt_p5_group_userset_admission_domains_are_identical` (the 132/299 figure
is asserted, so it cannot drift silently).

### Target 5 — orphaned `formal/history/` findings: current Python-side truth

* **`w3cJobValid_enumJob2D` star-freeness hole** ("a WILDCARD restriction on a
  derived Direct arm puts `user:*` in `storedDirectSubjects`"). Python **admits**
  the shape (`viewer: [user, user:*] but not blocked`); it compiles to two closure
  leaves and is exhaustively correct at K=2 over its 10-tuple space (graph == both
  `SetOps` == oracle; 176 stores to K=3 in-session). **Proof-side only** — no
  Python behaviour change implied. Pinned.
* **`PDerivedUserset` never modelled in Lean.** Python: a Direct restriction over a
  DERIVED relation compiles to a `derived-userset` leaf and is exhaustively correct
  at K=2 (also inside an exclusion — the 2026-07-17 extension); its WILDCARD form
  `[group:*#member]` remains a compile-time scope rejection on both backends. The
  gap is Lean-side modelling only. Pinned.
* **Phase-ledger row 0.5 — "verify compiler undefined-reference behavior (A3)"
  (`todo` since Phase 0): ANSWERED.** `compile_ruleset` performs **no**
  undefined-reference validation whatsoever. All seven forms tested compile
  **silently**: undefined computed target, undefined TTU target, undefined tupleset
  relation, undefined restriction type, undefined userset relation, undefined
  boolean arm, and a self-referential `define viewer: viewer`. All three backends
  then build, and every undefined reference reads as the **empty** relation —
  **fail-CLOSED and unanimous** (graph == both `SetOps` == oracle). So this is a
  well-formedness/diagnostics gap, not a soundness one. Pinned (7 parametrised
  cases) so a future "reject undefined references" change is a deliberate, visible
  decision rather than a silent behaviour flip.

  > **2026-09-26 (`ASK-1`): that change was made, by user decision.** Six of the seven
  > forms are now refused at parse time; the undefined bare restriction TYPE is still
  > accepted and reads empty. See `## 2026-09-26` at the top of this file and
  > `tests/test_zt_p5_readjudication.py::test_zt_p5_undefined_references_are_refused`.

### Also re-derived while working (not separately filed)

* The compiler PROPAGATES object-wildcard shapes through TTU heads: declaring only
  `(folder,parent)` puts `(folder,viewer)` in `bridged_out_shapes`. Both the new
  divergence and the reg11 multi-hop repro depend on this, and neither declares
  `(folder,viewer)`.
* `ConnectedStore`'s admission is the **set engine's**, not the graph's
  (`TupleSource.add` -> `SetEngine.add_tuple`). Any accept/reject divergence in the
  graph-accepts direction is therefore invisible to the composed system and visible
  only to direct `WildcardIndex` users and to the validation matrix.

### META-lesson (recurring; state it plainly)

Both Target 1 and Target 2 above were dismissed on the same flawed reasoning:
**absence of a corpus** — reg11's "no currently-compilable schema class reaches
this shape" and the from-chain note's identical phrasing — read as a reachability
claim when each was actually only a claim about what the *existing fuzz pool or
hand-written pins* happened to build. This is the third time this exact reasoning
has failed: reg10's own "Known residual" (2026-07-13, closed 2026-07-16) already
recorded that its "no current corpus" claim was "true only of the existing fuzz
pool, not of reachability." Three strikes is a pattern, not a coincidence. The
norm going forward: **absence of a corpus is evidence about the corpus, not about
reachability.** A dismissal on those grounds needs either a structural argument
(why no schema/write-sequence CAN reach the shape — not why none currently does)
or a bounded search with STATED bounds (corpus, K, trial count — as Target 1's
"Bounded negative result" and Target 2's 400-trial sweep do above), never a bare
"nothing exercises it."

### Gate at time of writing

`pytest tests/` **703 passed, 1 xfailed** in 8m16s -- the 685 baseline plus this
session's 18 new passes and 1 strict xfail. One further pin
(`test_zt_p5_starstar_divergence_generator_blind_spot`) landed after that run;
the module alone is **19 passed, 1 xfailed**, so the expected full-suite figure is
**704 passed, 1 xfailed**. `formal/` was NOT touched and `verify.sh` was NOT run by
this session (other agents held it) -- the new module lives entirely under
`tests/` and imports nothing from `formal/`.

---

## 2026-07-27 — the RDBMS evidence gap CLOSED against a real PostgreSQL (and what it falsified)

Scope note: this entry does **not** revise the 2026-07-26 ZT-P1-5 EVIDENCE CAVEAT above.
That caveat was an accurate statement of what was known on the day it was written, and it
did exactly its job — it named the untested surface precisely enough that testing it was a
one-session task. It stands as written; this entry supersedes it in fact.

**What now exists.** A real server leg: `scripts/pg_local.sh` stands up a throwaway
user-space **PostgreSQL 17.10** cluster (conda-forge binaries, scratch data directory,
127.0.0.1 on a non-default port, `destroy` removes it without a trace), and
`tests/test_postgres_ha.py` runs the HA/concurrency scenarios SQLite provably cannot
express. `tests/dbengine.py` routes `ZANZIBAR_TEST_DSN` to the same server for
`tests/test_concurrency.py` and the connected-store concurrency/multi-instance modules.
`psycopg2-binary` is now in `requirements.txt`, marked as needed only for this leg —
without a DSN everything skips, and `ZANZIBAR_PG_REQUIRED=1` turns a missing DSN into a
hard error rather than a silent green. Also settled by the same decision: **MySQL is not
a supported backend.** Supported = SQLite (dev/test) + PostgreSQL (server). Every
load-bearing InnoDB claim in live code and living docs has been rewritten or deleted;
`docs/history/**`, `benchmarks/results/**`, `formal/history/**`, `legacy/**` and the dated
entries above keep theirs, because they record what was believed at the time.

### VERIFIED (previously reasoned-only)

* **`FOR UPDATE` is real, blocking, and row-granular.** `TupleSource._lock_source` on the
  store's `SchemaRecord` row makes a second writer sit in the lock queue until the server
  cancels it (`QueryCanceled` after the statement timeout, not an instant pass-through),
  while a *different* store's row stays free — so it is a row lock, not a table lock — and
  it releases on commit. This arm had never executed in the repo's history.
* **The documented LOCK ORDERING invariant holds**, observed rather than argued: with the
  graph `Store` row held by a third party, a writer queues on *that* lock while already
  holding the `SchemaRecord` one — source lock before store lock, exactly as the docstring
  claims.
* **Multi-writer admission is sound under real contention.** 4 concurrent `TupleSource`
  instances on one store produce log rows that are contiguous and exactly-once, and the
  resulting index is identical to a single-writer replay of the same tuples. A racing
  observer thread never sees a hole (and the test fails if it never actually raced).
* **`log_gap` / `WatermarkGap` fire on a genuinely out-of-order commit.** PostgreSQL
  assigns a log id at INSERT and publishes visibility at COMMIT, so a lower id really can
  land after a higher one; `advance_index` refuses the advance, commits nothing, and a
  fresh pass applies both rows. Until now this was only ever demonstrated by *synthesizing*
  the invisible commit on SQLite.

### FALSIFIED (the valuable half)

1. **`SERIALIZABLE` was NOT safe, and accepting it reproduced a live authorization
   fail-open.** `SAFE_ISOLATION_LEVELS` admitted it on the stated grounds that
   "PostgreSQL aborts the transaction with a serialization failure rather than letting it
   act on a stale view." Measured: it does not. A plain log read is not a dangerous SSI
   structure on its own, and `SELECT ... FOR UPDATE` against a row another transaction only
   LOCK-modified raises no conflict. So a SERIALIZABLE `TupleSource` pinned its snapshot at
   open, missed a concurrently committed **revocation**, jumped its watermark past it, and
   then answered `check(..., at_least=<revocation token>)` with **True** — the freshness
   mechanism certifying a state that never existed. Fixed: `SAFE_ISOLATION_LEVELS` is now
   `frozenset({'READ COMMITTED'})`. Repro: `test_serializable_bind_is_refused`.
2. **`log_gap`'s `FOR SHARE` was not what made it sound.** The docstring argued "InnoDB
   serves locking reads from the LATEST committed version, so `FOR SHARE` surfaces the
   hidden row." That is an InnoDB property — about a database this project does not
   support — and it is false of PostgreSQL, where a locking read under a pinned snapshot is
   served from the transaction snapshot like any other read. Measured: `FOR SHARE` returned
   `[]` for a row committed after the snapshot and `log_gap` returned `None`, blind to
   exactly the row it exists to find. The real guarantee is upstream — the isolation gate
   admits only READ COMMITTED, under which every statement sees the newest commit. Pinned
   in the direction that matters by `test_log_gap_is_snapshot_served_under_a_pinned_snapshot`,
   which asserts the *blindness*: weaken `SAFE_ISOLATION_LEVELS` and the gap check is
   silently disarmed. **This is the entry's headline lesson: an unsupported-database fact,
   sitting in a comment, was half the justification for a real bug.**
3. **`assert_read_isolation` was not on the public write path.** It ran only in
   `ConnectedStore.__init__`, while `TupleSource` — exported from `src/zanzibar/connectedstore/__init__`
   and a complete write path in its own right — got no check at all. The reproduced
   SERIALIZABLE escalation ran entirely through `TupleSource`, never touching
   `ConnectedStore`. It is now called from `TupleSource.__init__` too (cheap, idempotent, a
   no-op on SQLite).
4. **"A replica reader never sees torn state" is a SQLite-WAL inheritance, not a property
   of the target dialect.** PostgreSQL READ COMMITTED — the level this design *requires* —
   re-snapshots per **statement**, so a multi-statement read straddles concurrent commits
   and two identical `SELECT`s in one transaction return different answers. Demonstrated
   deterministically (`test_read_committed_gives_a_reader_no_stable_snapshot`) rather than
   left to surface as a flake. Nothing here is a wrong *answer* today, but any reasoning
   that assumed a stable read snapshot on the server is void.

Three strict xfails carry live PostgreSQL-only findings forward, each with an explicit
`raises=` (a bare strict xfail also "passes" when the database is unreachable — the exact
silent-green this module exists to eliminate). The sharpest: `TupleSource.__init__` reads
`log_watermark` and *then* rebuilds the set engine — two statements, atomic under a pinned
SQLite-WAL snapshot, not atomic at READ COMMITTED — so a write committed between them lands
in the rebuild but not the watermark, and the next `catch_up_evaluator()` raises
`RuntimeError("log ADD of an already-present tuple")` permanently. Fails loud, so no wrong
answer, but a routine concurrent open bricks the instance. There is no one-line fix:
reading the watermark *after* the rebuild converts the loud failure into a silent skip, so
the pair has to become genuinely atomic.

**META-lesson, matching the 2026-07-26 one in kind:** "reasoned from documented semantics"
is evidence about the documentation, not about the system — and it is worth *less* than
"no corpus", because it carries the confident shape of a proof. Two of the four
falsifications above were confidently-worded comments citing a database the project does
not run. Prose about a dialect is executable-adjacent: it decides what future changes are
considered safe. If a claim about server behaviour is load-bearing, either a test asserts
it against that server or the comment says out loud that it is unverified.

---

## 2026-07-27b — the remaining zero-trust backlog cleared, and what was deliberately NOT closed

Same day, after the PostgreSQL entry above. `ZT-P1-8` (a–e), `ZT-P1-6a`, outbox
retention, `ZT-P4-4/4-5/4-6`, the `check_invariants` docstring, and both orphaned
`formal/history/` findings. The per-fix record is on the HANDOFF board; this entry
exists for the parts a future reader would otherwise have to re-derive — the places
where the fix is deliberately NARROWER than the finding, and the residuals.

### Two fixes are narrower than their findings, on purpose

**`lookup(at_least=)` REFUSES; it does not fall back.** `check`'s third rung answers
from the set engine when the index lags. The enumeration surfaces cannot: graph
`node_ids` are `Node` row ids, set-engine ones are recycled instance-local interner
ids; markers are `(type, predicate, variant)` triples vs `(type, predicate)` pairs; and
`excluded_node_ids` — the derived `neg` channel — has no set-engine counterpart at all.
A fallback would silently change *what the return value means* as a function of worker
lag. And in the case that actually matters, a stale index, the graph node rows for the
un-applied tuples **do not exist**, so even a translation bridge is impossible in
principle rather than merely expensive. So the surfaces now ACCEPT a token and raise
`LookupNotFresh` when they cannot honour it. The distinction being asserted:
*refusing a demand you cannot meet is not the same as not offering one.* Before this,
a revoked principal stayed enumerable with no API to object — and list-objects /
list-users is exactly what a revocation UI reads. `docs/architecture/decision-log.md`'s
"at_least is check-only" entry is revised in place rather than deleted; the
prerequisite it names (a portable lookup key contract for both backends) is unchanged
and still unbuilt.

> **2026-10-13 (TK139), refutes one clause above:** "`excluded_node_ids` ... has no
> set-engine counterpart at all" was wrong. `SetEngine.expand`'s `neg` IS that channel;
> `SetEngine.lookup_reverse` dropped it (a list-users over-grant found by the 0.0.4
> install trial) and now fills `excluded_node_ids` from it. The id-domain argument for
> refusing rather than falling back is unchanged. Map:
> `docs/tk139-lookup-reverse-exclusions-2026-10-13.md`.

**The closure fan-out cap EXEMPTS removals.** `ZANZIBAR_MAX_CLOSURE_FANOUT` bounds what
a single ADD may materialise while holding both per-store locks. Applying it to removes
would be actively harmful twice over: an over-capped region would become permanently
unshrinkable (a worse denial of service than the one being fixed), and in an
authorization system a cap that can refuse a REVOCATION is a fail-open. The cap is
counted before anything is materialised, so a rejection leaves no partial state.

### Residuals — the honest part

1. **The cap does not stop the DoS that motivated it.** The review's scenario was
   re-reproduced (240 tuples → 14,640 closure rows, 2.2 s here) and its peak
   *per-write* fan-out is **120**. It is 240 cheap writes, not one expensive one. The
   cap bounds a single write's lock-hold; the N² accumulation needs a **store-level
   quota**, which was not built. Do not read "resource bounds added" as "the measured
   DoS is closed".
2. **≥3-strata coverage of the LEAN model cannot be closed without widening the
   fragment.** `runCascade2` is two literal nested applications — the round count is
   structural, not a parameter — and `W4Fragment.twoStrata` is a hypothesis of
   `graph_correct`. Widening needs a `runCascadeN` and a re-proof of the whole W3d-2
   layer. What is NOT ungated is Python: `test_multi_stratum_three_way` already drives
   the real cascade at 3 strata. The review's framing ("the ≥3-stratum cascade path is
   tested by NOTHING") was outdated; the correct statement is narrower and about Lean.
3. ~~**Still at zero coverage anywhere:** wildcard usersets `[T:*#p]`, and the
   `derived-tupleset-ttu` plan leaf. Both were left OUT of the new plan-leaf coverage
   floor rather than papered over. The floor exists to make the next gap nameable.~~
   **CLOSED 2026-07-28 — see the 2026-07-28 entry below.** The floor did its job: both
   holes were named, and both turned out to be reachable (the wildcard-userset one only
   over UNTAINTED relations — over derived relations it is a compile-time scope
   rejection, so the surface is narrower than the finding read).
4. **`_any_residue_reference`'s complete `Residue` scan is still unbenchmarked**, and
   it is now unconditional on every node-release path after the `ZT-P0-1` fix.

> **Live status of these four → [`latent-gaps.md`](latent-gaps.md)** (correction appended
> 2026-08-20, row `HS-2`). As of that date only item **2** is still open, and it is
> Lean-only — item 2 already carries its own scope correction in situ above, and
> the adjudications that closed items 1, 3 and 4 are listed once in `latent-gaps.md`'s
> "Closed" section rather than restated here.

### Two findings that only appeared because a fix forced an audit

* `processor_writes` had a **downstream mirror** — `ReachabilityIndex._writing_derived`,
  the bool the row writer actually consults to stamp `Edge.derived`, with the same
  shared-object defect. Fixing one flag without auditing every site would have left the
  half that touches the stored row.
* `prune_outbox` must **keep the head row**. `id` is the SQLite rowid, so emptying the
  table restarts ids at 1 and a consumer holding cursor 500 never sees the next 500
  deltas — silent, permanent delta loss, on the one dialect CI runs. A retention helper
  written without that guard would have been a data-loss bug shipped as housekeeping.
* No corpus anywhere compiled a **`derived-userset` plan leaf** (histogram over all 69
  schemas the harness reads: `closure 211 · derived-computed 42 · derived-ttu 50 ·
  derived-userset 0`) — in the exact area where five real divergences were found. The
  `PDerivedUserset` orphan turned out to name a real hole, not a stale worry.

**META-lesson, matching the one above.** Every item here was filed by a review that
read the code carefully. Three of them were *wrong in detail* — the strata claim was
outdated, the DoS was misattributed to a single write, and the "no node identity in
Lean" premise was false (`GraphState` does have `nodes`). A finding is a hypothesis
with a citation, not a verdict; re-measure before fixing, and report the correction as
loudly as the fix.

---

## 2026-07-28 — the last two ZERO-coverage conformance holes closed (board item C)

Both holes were named by the 2026-07-27 plan-leaf floor rather than papered over,
and both had to be **measured before being believed** — the finding text read
wider than the reachable surface in one case, and narrower in the other.

1. **Wildcard usersets `[T:*#p]` are reachable ONLY over UNTAINTED relations.**
   Over a **derived** relation the shape is a deliberate compile-time scope
   rejection — `src/zanzibar/schema/boolean.py::_build_plan_tree`'s `Direct` arm raises
   `UnsupportedByGraphIndex` ("needs symbolic composition through residues"), and
   it raises out of `parse_openfga_schema` itself, so such a schema cannot be a
   conformance corpus at all (the plan-leaf coverage floor and
   `test_grid_independence` both call `parse_openfga_schema` on every entry of
   every corpus dict). The **set engine** does answer it — verified, oracle ==
   set engine on all 102 grid queries of `[group:*#member]` over
   `member: base but not kicked` — but a corpus entry would crash the harness
   rather than extend it, so this is recorded, not corpus'd.
   Over an **untainted** relation the shape is fully live: new corpus
   `formal/conformance/corpus.py::TTU_USERSET_SCHEMAS['wildcard_userset']`
   (`viewer: [user, group:*#member]`, `can_view: viewer but not banned`), and
   Lean `sem` == oracle == set engine == real graph index over the full 210-query
   grid. Load-bearing witnesses: a user in NO group is not a viewer (the star is
   not "everyone"); a ghost group's `#member` userset IS covered (probe-2
   parity); the `banned` exclusion bites STAR-derived membership.

2. **`derived-tupleset-ttu` is reachable, and the reason it was never covered is
   worth keeping.** The leaf is emitted whenever a TTU's tupleset relation is
   tainted, and `tests/test_boolean_compile.py` has pinned three of them on
   `demorgans_law_1.fga` since P2 — so it is **not** unreachable-by-construction.
   What is hard is *driving* it: per the 2026-07-07 P5 #1 correction, TTU parents
   are the **STORED** tupleset tuples, never computed membership, so a derived
   tupleset with no `Direct` restriction holds no stored tuples and its dependent
   TTU is constantly EMPTY. That is exactly `demorgans_law_1.fga`'s shape
   (`unmatchable_conds`/`matched_roles`/`matched_users` are ∅ by construction), so
   a corpus copied from it would have raised the histogram and tested nothing.
   New corpus `TTU_USERSET_SCHEMAS['derived_tupleset_ttu']` gives the tupleset a
   storage leaf (`parent: [folder] but not detached`), and its load-bearing
   witness is the asymmetry the kind exists for: `parent(f2,d1)` is **False** (the
   exclusion bites on the tupleset relation) while `inherited(bob,d1)` is **True**
   (f2 is still a STORED `parent` tuple). Lean `sem` == oracle == set engine ==
   real graph index over the full 200-query grid.

**Scope discipline (the ZT-P3-3 forcing function).** Neither corpus may enter
`SCHEMAS` or `GRAPH_FRAGMENT`, and both scope assertions are tested:
`wildcard_userset` makes `FullScope.lean::W4Fragment.wsBare`
(`∀ sh ∈ wildcardShapes S, sh.2 = BARE`) FALSE; `derived_tupleset_ttu` is outside
`W4Fragment.computedOnly` **and** outside the ADMISSION bundle's
`GraphAdmission.ttuDirect` (`TtuTuplesetsDirect` forces a declared tupleset def to
be directs-only). Both DO run a **python-only** three-backend differential
(oracle == set engine == real `WildcardIndex`+`DeltaProcessor`, both `SetOps`),
which makes no Lean claim — the same footing as `test_multi_stratum_three_way`.

**Two checks that were designed against a fail-by-passing shape**, per the house
rule, and both were sabotaged red before being believed:
* the harness-wide wildcard floor counts **non-bare** shapes specifically.
  Swapping `[group:*#member]` for the bare `[user:*]` leaves "a wildcard" in the
  corpus and would have kept a naive floor green; the real floor goes to 0.
* `test_derived_tupleset_ttu_corpus_features` asserts the derived tupleset keeps
  a **storage leaf**. Removing it still COMPILES the `derived-tupleset-ttu` leaf,
  so `test_every_plan_leaf_kind_is_reached_by_some_corpus` stays green while the
  TTU is empty and the differential compares nothing.
Also added: `test_required_leaf_kinds_are_exactly_the_compilers_kinds`, which
reads the kind literals out of `zanzibar.schema._plan_leaves`' own source — a
hand-maintained "required kinds" list is itself a check that fails by passing
once the compiler grows a branch.

Conformance count 450 → 464. Full write-up incl. every sabotage and its observed
output: `formal/history/nary-strata-coverage-2026-07-27.md` (2026-07-28 addendum).
