# Residual-risk register

LIVING. Residual risks (FRAMEWORK P17, §7.4): each is a risk that was not reasonably practicable to
eliminate, with whom it affects, why it stays, the control that holds it and where it came from.
`task close` appends the residuals of a task's `## Design review`; edit an entry only when the
code changes. Ids are `RISK-n`, never reused.

## RISK-1: (retired 2026-11-22a: eliminated by TK-304 D1, commit 019c3c3: readcheck.py::lists_subject_shape prunes it from Store and SetEngine listings) lookup_reverse and expand list a userset key reached through a TTU target whose type does not declare the relation, which check() refuses (D03 half closed); both backends identical, so equivalence holds

- **affects:** a 0.1.3 user who feeds a lookup_reverse or expand result back into check
- **why not eliminated:** pruning it changes both backends read algorithms and the Lean-modelled expand shape, out of the 0.1.3 batch scope
- **control:** individual: the 0.1.3 CHANGELOG Changed section discloses it; tracked as TK-304
- **from:** TK-185, session 2026-11-20a
- **retired:** session 2026-11-22a (claude-code/claude-opus-5-5): eliminated by TK-304 D1, commit 019c3c3: readcheck.py::lists_subject_shape prunes it from Store and SetEngine listings; kept so its id is never reused

## RISK-2: ensure_schema skips require_shapes when the schema row exists, so a bad object_wildcard_shapes entry there raises SchemaMismatch, not TypeError (wrong class, never a wrong answer)

- **affects:** a caller of the internal schema_io.ensure_schema
- **why not eliminated:** internal path, not in zanzibar.store __all__; every public caller (Store, Store.adopt) runs require_shapes first
- **control:** reduce: the public callers require_shapes call; tracked in TK-305
- **from:** TK-185, session 2026-11-20a

## RISK-3: a malformed hashable object_wildcard_shapes entry such as (doc, 5) is ShapeNoLongerAccepted while an unhashable one such as [doc, 5] is TypeError

- **affects:** a user who catches one class for every malformed shape entry
- **why not eliminated:** the TK147 ShapeNoLongerAccepted class was kept by decision (TK-185 plan step 2)
- **control:** individual: the 0.1.3 CHANGELOG wording that any entry that cannot be a set member is a TypeError
- **from:** TK-185, session 2026-11-20a

## RISK-4: Jira lookup divergence outside the 13-tuple slice goes unseen

- **affects:** maintainers of lookup surfaces
- **why not eliminated:** the full Jira world takes over 115 s per lookup run
- **control:** reduce: whole Jira world runs 4-way on check(); slice runs lookup 3-way
- **from:** TK-311, session 2026-12-05c

## RISK-5: Set-engine lookups take ~320 s at f=1.0 (600k pages), even for a zero-visibility user; no remedy chosen

- **affects:** any caller of lookup on a large Confluence space
- **why not eliminated:** lookup recomputes per candidate (TK-228 lead) and the closure cannot be built at that scale
- **control:** reduce: measured and written up in docs/tk314-scale-results-2026-12-06.md; TK-228 and TK-318 carry the remedies
- **from:** TK-314, session 2026-12-05c

## RISK-6: The heavy f=1.0 user (wide visibility) was not measured; only typical and zero-visibility users

- **affects:** readers of the scale numbers
- **why not eliminated:** run time at that scale
- **control:** individual: noted as unmeasured in the results doc
- **from:** TK-314, session 2026-12-05c

## RISK-7: Nested-group cost (3.2-6.8x at depth 3, 14x at depth 6) measured only at small scale

- **affects:** Confluence check latency estimates
- **why not eliminated:** owner's AD uses nested groups; large-scale nesting not run
- **control:** individual: stated in the results doc; TK-323/TK-316 re-measure
- **from:** TK-314, session 2026-12-05c

## RISK-8: C45 (space anonymous grant opens the space to all logged-in users) is built from current DC docs, but CONFSERVER-28946 was closed as fixed in 7.4.10+

- **affects:** Confluence anonymous/logged-in expectations
- **why not eliminated:** docs and bug tracker disagree; only the owner's instance settles it
- **control:** individual: labelled uncertain in the fixture; owner question Q-O8 in the build doc
- **from:** TK-323, session 2026-12-05c

## RISK-9: Fixtures follow defaults for open owner questions ASK-15 (space archiving only) and ASK-16 (no super-user edit)

- **affects:** Confluence archiving and super-user rows
- **why not eliminated:** owner unanswered at close
- **control:** collective: asks stay open; a different answer files a follow-up row
- **from:** TK-323, session 2026-12-05c

## RISK-10: Several rows rest on reasoning, not a source (C48 Admin not View, J44, sysadmin restriction removal, child/ancestor restriction intersection) and some DC shapes are deferred (J7, project archiving, CONFANCESTORS fail-closed, page archiving)

- **affects:** fidelity of the Atlassian fixtures
- **why not eliminated:** no first-hand source / DSL cannot express
- **control:** individual: listed in the build doc with reasons
- **from:** TK-323, session 2026-12-05c

## RISK-11: Whether the DB half of the per-module check catches a hard-coded ci profile depends on import order (register_profile inherits settings.default), and deleting load_env_profile() in test_irrelevant_alternatives alone stays green

- **affects:** sabotage runs of the hypothesis modules
- **why not eliminated:** hypothesis profile registration is process-global; the NO_REUSE half still catches it
- **control:** individual: individual: subprocess case per module, verifier note in commit a28a396
- **from:** TK-146, session 2026-12-05c

## RISK-12: Graph/set agreement on star-tupleset TTU stores rests on tests, not proof

- **affects:** proof claims about the graph index
- **why not eliminated:** widening W4Fragment.ttuStarFree is the parked 4-prime plan
- **control:** individual: individual: CORRESPONDENCE.md section 7.6 names the gap and the resume point
- **from:** TK-306, session 2026-12-05c

## RISK-13: handoff_lint does not read the **Status:** ACTIVE-PLAN form, and the SEMANTICS/ARCHITECTURE cites and boolean.py docstrings have no mechanical check

- **affects:** doc liveness and cited call paths
- **why not eliminated:** prose claims; a parser for every banner form was out of scope
- **control:** individual: individual: verifier read each cite; known miss written in docs/README.md section 2
- **from:** TK-307, session 2026-12-05c

## RISK-14: A mirror that is too loose but agrees on the corpus is not caught; a constant-True mirror is caught only by test_the_notleafname_mirror_is_not_constantly_true

- **affects:** noLeafSubjects admission mirror
- **why not eliminated:** differential is only as wide as the corpus
- **control:** individual: individual: floors n>=50, n_true>=1 with provenance in the test docstring
- **from:** TK-288, session 2026-12-05c

## RISK-15: the random machine still catches an exclusion drop only ~44% of ci runs; the replay covers the demorgans_reverse shape only

- **affects:** lookup surface assurance
- **why not eliminated:** replay is one fixed shape, boolean-corpus exclusions rely on the random walk
- **control:** individual: individual: the replay tripwire plus the 7/16 rate recorded in the machine docstring
- **from:** TK-145, session 2026-12-05c

## RISK-16: fuzz run on push unseen in CI

- **affects:** next push
- **why not eliminated:** push not yet allowed
- **control:** reduce: watcher on pushed SHA must report gate AND fuzz runs
- **from:** TK-308, session 2026-12-05c

## RISK-17: Strict mode is per process via env var only, no kwarg, and quickstart users now see the warning

- **affects:** library users who want per-store strictness
- **why not eliminated:** a kwarg touches about eight public signatures and is additive later
- **control:** reduce: documented in configuration reference and PYPI_README sentence
- **from:** TK-313, session 2026-12-05c

## RISK-18: canary R catches only about 3x on one surface; build and gdrive reverse effectively uncovered; set-side timing bimodal

- **affects:** maintainers relying on the canary for perf regressions
- **why not eliminated:** generous R chosen to avoid noisy reds on shared CI runners
- **control:** individual: individual: limits stated in docs/tk34-canary-2026-12-07.md; recalibrate from CI ratios when they drift
- **from:** TK-34, session 2026-12-05c

## RISK-19: The SCC least-fixpoint cascade has no Lean model; correctness of recursive schemas rests on oracle parity, the 4-way matrix, hypothesis fuzzing and audit_fixpoint's from-scratch compare

- **affects:** users of recursive schemas (Confluence view-from-parent)
- **why not eliminated:** modelling the SCC fixpoint in Lean is the XL leg noted on TK-258
- **control:** reduce: formal/CORRESPONDENCE.md 7.1 TK-312 entry, GRAPHADMISSION_SCOPE strat row MIXED (shadowed by computedOrDirect|directArmsBare), tests/test_tk312_* modules
- **from:** TK-312, session 2026-12-08b

## RISK-20: Read-scope guard misses reads by child processes, shutil.copy2 on Windows and stat/exists, and a nested pytest.ini would skip it

- **affects:** gate users trusting tile freshness
- **why not eliminated:** an audit hook sees only in-process open/listdir events
- **control:** reduce: guard docstring NOT SEEN list, TK-330, review of new test files
- **from:** TK-319, session 2026-12-11a

## RISK-21: a caller of the lower layer who commits after a cycle refusal keeps the edges already written

- **affects:** direct callers of the graph index
- **why not eliminated:** the index cannot tell two edges of one tuple from two tuples
- **control:** individual: test_the_limit_a_cycle_refusal_is_the_callers_to_undo pins it and userdocs say to roll back; Store and TupleSource refuse the tuple at admission
- **from:** TK-357, session 2026-12-26a

## RISK-22: A single flipped bit inside a stored set can still decode as a valid set (20 of 312 tried)

- **affects:** graph index pair tables once wired in
- **why not eliminated:** only a checksum would catch it, and the database guards its own pages
- **control:** individual: the decoder refuses every cut or lengthened body tried
- **from:** TK-364, session 2026-12-26a

## RISK-23: The guard that keeps audits on the one reader does not see getattr(models, "Edge")

- **affects:** audits of the graph index
- **why not eliminated:** nobody writes it by accident and the plainer forms are caught
- **control:** individual: test_tk365_pairstore guard test, sabotaged form by form
- **from:** TK-365, session 2026-12-26a

## RISK-24: A stored tuple the schema no longer admits is left out of the cycle check, so a loop that closes only through it is accepted

- **affects:** SetEngine opened under a changed schema
- **why not eliminated:** possible only when a store is reopened by hand under a narrower schema; schemas are static in the supported path
- **control:** individual: CHANGELOG entry and tests/test_tk359_loop_flow_graph.py undeclared cases
- **from:** TK-359, session 2026-12-26a

## RISK-25: The gate slows again as tests are added, and a busy GitHub queue adds up to 9 minutes

- **affects:** iteration speed only
- **why not eliminated:** tile counts are fixed numbers and the queue is not ours
- **control:** individual: the watcher reports the wall time of every push; raise the tile count when a tile passes 15 minutes
- **from:** TK-331, session 2026-12-26a

## RISK-26: At the bound of 2^31-1 paths on one pair, moving a person between two groups in one write can be refused where it was accepted before

- **affects:** only stores with billions of paths on one pair
- **why not eliminated:** additions of a block are written before its removals
- **control:** individual: loud PathCountExceeded, no wrong answer; test_a_move_at_the_path_bound_is_refused_when_one_piece_holds_both and docs/spec-deviations.md 2026-12-26b
- **from:** TK-349, session 2026-12-26a

## RISK-27: A store where a million subjects each reach 50 families could need about 10 GB of memory to build

- **affects:** bulk_build(pair_sets=True) on such stores
- **why not eliminated:** two open blocks of the writer are not capped
- **control:** individual: named in docs/tk367-pair-builder-2026-12-26.md; Jira and Confluence shapes have thousands of people and stay near 1.2 GB
- **from:** TK-367, session 2026-12-26a

## RISK-28: A store built with pair_sets=True and then opened and written can answer a false ALLOW without an error

- **affects:** nobody until the flag gets a public path; must be gone before that
- **why not eliminated:** reads and writes of the new tables are TK-369 and TK-370, not built yet
- **control:** individual: the flag is reachable only by calling bulk_build directly, and its docstring says do not open such a store
- **from:** TK-367, session 2026-12-26a

## RISK-29: On PostgreSQL the driver holds the whole result of one statement, up to 500 parent rows, before the union takes them

- **affects:** memory of one roaring lookup on PostgreSQL
- **why not eliminated:** psycopg2 default cursor
- **control:** individual: same as the path it replaces, at most 500 rows a statement
- **from:** TK-360, session 2026-12-26a

## RISK-30: A change of the set engine that skips its view leaves a lookup wrong until the next rebuild, while check stays right

- **affects:** set engine lookups
- **why not eliminated:** both change paths go through the two functions that keep the view, and an exception half way discards the state
- **control:** reduce: tests/test_tk361_object_view.py compares lookup with the old walk, check and the oracle after every kind of change
- **from:** TK-361, session 2026-12-26a

## RISK-31: a later bypass of the module written with getattr or a tuple alias is not seen by the censuses

- **affects:** a write that reads pairs past the changes still in memory
- **why not eliminated:** the censuses read names in the source, and both spellings are unusual
- **control:** reduce: tests/test_tk366_pair_path.py censuses and its statement census at run time
- **from:** TK-366, session 2026-12-26a

## RISK-32: PairSets.has, counts and objects_of take ids without asking which store they are of

- **affects:** a caller that hands them ids of another store
- **why not eliminated:** no read path calls them today; TK-370 decides what a write needs
- **control:** reduce: tests/test_tk369_pair_reads.py::test_another_stores_ids_answer_nothing covers the read paths
- **from:** TK-369, session 2026-12-26a

## RISK-33: (retired 2026-12-26a: the table with that index is gone, TK-372 S10) a SQLite database made before keeps the narrow index and the slow lookup, also after a rebuild

- **affects:** who can see Y on an old SQLite database, speed only
- **why not eliminated:** create_all changes no existing table; TK-372 brings new tables
- **control:** reduce: CHANGELOG names it
- **from:** TK-378, session 2026-12-26a
- **retired:** session 2026-12-26a (claude-code/cloud): the table with that index is gone, TK-372 S10; kept so its id is never reused

## RISK-34: Removing a node with very many pairs reads all its direct neighbours at once, about 2.2 KB of memory a pair, in both forms

- **affects:** operators who delete such a user
- **why not eliminated:** the largest user of full-size Jira has 5.6 million pairs
- **control:** individual: TK-383
- **from:** TK-370, session 2026-12-26a

## RISK-35: The pre-commit check of a commit that wrote nothing can report a healthy store while another writer commits, on PostgreSQL, both forms

- **affects:** users of full paranoia on PostgreSQL
- **why not eliminated:** fails loudly and only at full level, a testing level
- **control:** individual: rerun; residue is the production level
- **from:** TK-371, session 2026-12-26a

## RISK-36: A corrupt or missing chunk of a stored set is skipped by a filtered lookup without a word, so an answer can leave objects out

- **affects:** lookups on a damaged database
- **why not eliminated:** the read cannot tell a missing chunk from an empty one
- **control:** reduce: the audit of the stored sets compares both directions (graphindex/pairaudit.py)
- **from:** TK-386, session 2026-12-26a

## RISK-37: A stored group answer that is wrong but consistent with its references is served without a word

- **affects:** a store damaged from outside or by a cascade bug
- **why not eliminated:** paranoia residue checks that the stored rows agree with each other, not that the answer is right, for groups as for people; full sees an invented grant of a person by its count but not of a group
- **control:** individual: the cascade tests and random histories against tests/oracle.py; paranoia fixpoint recomputes the key
- **from:** TK-356, session 2026-12-26a

## RISK-38: A moved recursive relation still raises RecursionError some 400 to 1,000 levels deep

- **affects:** group checks and listings on very deep chains of such shapes
- **why not eliminated:** the live evaluation of a shape that moves follows the data
- **control:** reduce: it is an error, never an answer; TK-384 stores these answers
- **from:** TK-356, session 2026-12-26a

## RISK-39: Lines deleted from a stage that a time limit killed cannot be told from lines never written, and someone who edits the closing counts too can still pass

- **affects:** readers of the benchmark figures
- **why not eliminated:** the record is a plain file written by the cell itself
- **control:** individual: such a run exits 3, never 0, and wrong answers still exit 1; the final figures are published with the exit code
- **from:** TK-362, session 2026-12-26a

## RISK-40: a set store written before the dead-id fix may keep rows of gone node ids after rebuild_index

- **affects:** set-form stores made before 2026-12-28
- **why not eliminated:** only tests and benchmarks make set stores
- **control:** individual: PairSets.clear_orphans removes them
- **from:** TK-382, session 2026-12-26a

## RISK-41: the regular gate does not run the whole suite in the set form, so a fault only the wider suite sees can pass

- **affects:** set-form stores
- **why not eliminated:** the set form is not the default before TK-372
- **control:** individual: the census of TK-372 step S5, repeated at S9
- **from:** TK-382, session 2026-12-26a

## RISK-42: a read of index or tuple rows added later without populate_existing gives a caller that holds rows an old answer

- **affects:** code that keeps library rows on the store session
- **why not eliminated:** nothing refuses such a select
- **control:** individual: tests/test_tk391_held_rows_read_current.py for the six known sites, a census of the rest on 2026-12-28
- **from:** TK-391, session 2026-12-26a

## RISK-43: two sessions on one shared SQLite connection can read a write of the other that is then rolled back, until their own transaction ends

- **affects:** StaticPool and in-memory SQLite with several sessions
- **why not eliminated:** the connection has one database state for both
- **control:** individual: the documented setups open one session per connection; listed in docs/tk390-sync-freshness-2026-12-27.md
- **from:** TK-390, session 2026-12-26a

## RISK-44: a library fault that damages rows the write never names, or misreads a stored record, passes the residue tier

- **affects:** stores that run paranoia residue alone
- **why not eliminated:** seeing it needs the whole store read at every commit
- **control:** reduce: check_residue_hygiene, full or fixpoint on a copy; the injector table in docs/tk389-scoped-residue-check-2026-12-27.md
- **from:** TK-389, session 2026-12-26a

## RISK-45: A long lookup for a group can hold the writers of its store off (PostgreSQL, FOR SHARE after three discarded tries)

- **affects:** graphindex/core.py::one_state
- **why not eliminated:** DEC-47 accepts it as the default without a bound
- **control:** reduce: lock_timeout and statement_timeout on the reader, in the user docs; TK-393 looks at a snapshot instead
- **from:** TK-380, session 2026-12-26a

## RISK-46: A bare ReachabilityIndex on a session where no WildcardIndex or Store was ever opened still commits such an edge on a set store

- **affects:** graphindex/core.py::ReachabilityIndex._derived_of_store
- **why not eliminated:** that session has never been told which relations are derived
- **control:** reduce: documented and pinned by a test; Store, WildcardIndex and the processor all refuse
- **from:** TK-388, session 2026-12-26a

## RISK-47: at paranoia full or fixpoint, beside a pool listener that leaves a transaction open, the check waits for another writer without end unless lock_timeout is set

- **affects:** consumers on PostgreSQL
- **why not eliminated:** an optional debug level and an unusual listener
- **control:** individual: CHANGELOG 0.1.4 names it and lock_timeout
- **from:** TK-394, session 2026-12-26a

## RISK-48: A cache added later and invalidated from the in-memory changes would serve a stale ALLOW on schemas without and / but not, which feed no changes

- **affects:** graph index lookups
- **why not eliminated:** the changes are kept only for stores with derived relations (cascade_hears)
- **control:** collective: no such cache exists; read this before adding one
- **from:** TK-335, session 2026-12-26a

## RISK-49: A guard raised from residue to full in the middle of a transaction does not check the changes made before the raise

- **affects:** the full self-check, a test and debugging tier
- **why not eliminated:** reports are recorded only at the full tier
- **control:** individual: set the tier when the session is opened, before any write
- **from:** TK-340, session 2026-12-26a

## RISK-50: A change that no code path reports to the cascade leaves a permission allowed that was revoked, and there is no stored log to find it from later

- **affects:** graph index, and / but not relations
- **why not eliminated:** changes live in memory only
- **control:** reduce: check_changes_reported in paranoia mode, tests/test_tk79_subject_gc_strip_arm.py, test_cascade_quiesce_gc.py, test_i14_crossing_middles.py, the oracle comparisons
- **from:** TK-404, session 2026-12-26a

## RISK-51: A deleted function named by an open task record, or by a living doc outside the engine lint links list, is not noticed

- **affects:** docs and task records
- **why not eliminated:** engine lint reads only the docs named in context.toml guards links, and the frozen-board check that caught some by accident is gone
- **control:** reduce: grep the name before deleting a symbol; docs/context-engine-feedback.md asks for wider lint
- **from:** TK-409, session 2026-12-26a

## RISK-52: A grant or removal for a big group on full Jira still takes tens of minutes (estimated about 40 at full size, to be measured in the final run) and holds the store lock meanwhile

- **affects:** graph index writes that touch tens of thousands of objects
- **why not eliminated:** the set write is about twice as fast on a Jira grant but costs about 2 GB more memory and a second write path where a mistake is a stale ALLOW
- **control:** reduce: the final benchmark records its time and memory; prototype.patch in docs/evidence/tk404-step-5-2026-12-31 is ready to pick up
- **from:** TK-403, session 2026-12-26a

## RISK-53: The comparison with the released versions used small stores, and never both versions running at once

- **affects:** anyone who runs an old and a new version on one database at the same time
- **why not eliminated:** full-size stores are compared by the final benchmark referee, not with an old release
- **control:** individual: the refusal of an index behind the log (TK-390) and the final run referee
- **from:** TK-372, session 2026-12-26a
