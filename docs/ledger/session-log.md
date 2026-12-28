# Session ledger

Append-only, newest first, one entry per session (FRAMEWORK §7.1).

---

## 2026-12-28a · kind: close

- **rows:** TK-340 (open; repro saved, looks fixed on SQLite, unconfirmed by a test); TK-43 (open;
  draft now tracked); TK-410 (filed LATER); TK-411 (filed LATER)
- **receipts:**
  - guards: gate run 52318647746 green on db84db8f; the full gate was not run locally; lint and
    handoff_lint clean at close
  - read: orient, CLAUDE.md, docs/runbooks/procedures.md, docs/runbooks/release.md
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-23a
- **summary** (the owner digest):
  - Swept .scratch: findings saved to docs/evidence/ and docs/latent-gaps.md (index:
    docs/evidence/scratch-sweep-2026-12-28.md), the rest moved to the Recycle Bin.
  - Removed three merged worktrees with their local branches, and three merged remote branches;
    claude/* branches kept.
  - Tag v0.1.4 pushed on ce72a8a on the owner word after rechecks; publish run 52319395911 green,
    live on PyPI.
  - Fresh-user install trial of 0.1.4: nothing broken, three doc gaps (TK-410).
- **Still owed:**
  - the gate run of the close commit, then master moves to it
  - the owner picks a README wording from docs/tk43-readme-todo-drafts-2026-11-25.md (TK-43)
  - canary red on demorgans/lookup: a ratio limit, not a slowdown (both engines got faster)
- **start head:** a44417f368da620e5a517ea2f038991be4f074e8

---

## 2026-12-26a · kind: open

- **opened:** 2026-12-26T02:59:04+00:00 by claude-code/cloud
- **start head:** 85e5688d74273090b525ce24acbc6b741c209e64
- **tasks:** TK-349, TK-343, TK-331, TK-357

---

## 2026-12-23a · kind: pause

- **tasks:** TK-330, TK-337, TK-338, TK-339, TK-341, TK-325, TK-332, TK-333, TK-342, TK-343, TK-344,
  TK-347
- **rows:** TK-349 step 3, lookups and savepoint repair merged; TK-28, TK-237, TK-273 closed;
  TK-353, TK-318 built, not closed; TK-350 planned and prototyped; TK-334 tool built; TK-344 waits
  for the owner; TK-354, TK-355, TK-356 filed
- **deferred:** the clean close; the review of PROVISIONAL calls; the order of work in
  docs/handoff-cloud-session-2026-12-26.md
- **start head:** 6f98ca9d04aaf9c20c2061da5c8d0285ffd8dc46

---

## 2026-12-22a · kind: pause

- **tasks:** TK-330, TK-233, TK-234, TK-238, TK-331, TK-333, TK-332, TK-339, TK-337, TK-338, TK-325
- **rows:** TK-330, TK-339, TK-337, TK-338 built, gate owed; TK-332, TK-333, TK-325 part built on
  branches; TK-331 planned; TK-233, TK-234, TK-238 planned, not built; TK-340, TK-341 filed LATER
- **deferred:** full gate, fuzz and PostgreSQL leg; closing the built tasks; merging the two work
  branches; all measurements
- **start head:** ab3fea90dadf476130c038bccf2a47e7fc6c5573

---

## 2026-12-14b · kind: close

- **follows:** 2026-12-14a
- **rows:** TK-336 closed (CI green on ef03b0d); TK-330 NOW->LATER->NOW (made room, restored);
  TK-337 filed LATER (read-scope-guard tile-shift failure); TK-338 filed LATER (misleading gate-lock
  refusal message)
- **receipts:**
  - guards: full verify.sh gate COVERED on ef03b0d per gate_status.py (lean, records, conf-tile
    1-5/5, tests-tile 1-4/4 PASSED; tests-tile 3/4 red once on spawn failures 3221225794 under load,
    lone re-run PASSED); tests/test_gate_lock.py 47 passed (Windows); CI gate 49318849148, docs
    49318849193, fuzz 49318849260, canary 49318849540 success
  - read: docs/runbooks/procedures.md (clean close)
  - asked: none raised
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner: "get the ci green again, what happened to make it go red?" Cause: 844afee (first pushed
    at a7b4542) added tests/test_gate_lock.py tests that only failed on Linux: a fake ZANZIBAR_PY
    written without the exec bit (23 failures, misreported by verify.sh as "another gate run holds
    the lock", tree=unknown) and MSYS-only /proc/<pid>/winpid + taskkill in two heartbeat tests (2
    failures). Fixes 81aa562 (chmod) + ef03b0d (portable owner kill); a verifier caught the 2
    heartbeat failures the first round missed. Pushed a7b4542..ef03b0d on the owner request; CI
    gate/docs/fuzz/canary all success. Linux pytest never ran locally (WSL has no pip; installs
    refused); Linux evidence was pytest-free probes, then CI. Filed TK-337 (latent read-scope-guard
    failure when the tile partition shifts) and TK-338 (verify.sh misreports any lock-acquire
    failure) at LATER.
- **Still owed:**
  - TK-337, TK-338 at LATER; session close commit not pushed
- **start head:** 452f9f9b67565744334668bcdaae4e40af2fc747

---

## 2026-12-14a · kind: close

- **rows:** TK-336 (filed LATER: CI gate red at a7b4542)
- **receipts:**
  - guards: code gate not run this session (records only after it); records phase PASSED
    (readers=4); gate_status COVERED on a7b4542; lint clean; CI gate.yml RED (tests (1): 5 failed,
    1204 passed)
  - read: orient; procedures.md Push and CI, Clean close
  - asked: none raised
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner said push: records phase re-run green, gate covered on a7b4542, pushed c0d5555..a7b4542
    (33 commits).
  - CI RED: gate.yml run 49191420303 failed on all four tests tiles in tests/test_gate_lock.py (lock
    tests refused by a held tests lock, tree=unknown); fuzz, canary, docs green.
  - Red since 844afee (TK-319/TK-329 class locks), first pushed now; c0d5555 was green. Filed TK-336
    at LATER (NEXT full); owner to say whether it jumps to NOW.
- **Still owed:**
  - Fix CI red on master (TK-336); pick its tier
- **start head:** abf7b3084104e8866d24ea198fad5f9a262c60fa

---

## 2026-12-13a · kind: close

- **follows:** 2026-12-12e
- **rows:** DEC-43 (amended: owner choice); TK-333 (filed, NEXT, owner pick); TK-332 (deps TK-333);
  TK-334 (filed LATER); TK-335 (filed LATER); TK-325 (NEXT->LATER, owner pick)
- **receipts:**
  - guards: not run (records only); lint: clean
  - read: DEC-43; TK-332 design doc
  - asked: none (board slot asked through AskUserQuestion)
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner: probe first, then try the graph-engine roaring cache; build and benchmark the bitmap
    engine regardless (DEC-43 amendment).
  - Board: TK-333 probe in NEXT (TK-325 to LATER, owner pick); TK-332 build after it, TK-334
    benchmark after the build, TK-335 graph cache after the probe.
  - Records only; lint clean.
- **Still owed:**
  - Push: local commits ahead of origin, on the owner word (records re-run owed first)
- **start head:** d0a5f23920a80b36c02740aa278c6b3eee14d682

---

## 2026-12-12e · kind: close

- **follows:** 2026-12-12d
- **rows:** DEC-43 (amended: owner alternative, graph + cached filter); TK-332 (comment)
- **receipts:**
  - guards: not run (records only); lint: clean
  - read: DEC-43; graphindex/outbox.py; tk314 scale results
  - asked: none
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner proposed graph index as is plus a cached per-subject filter invalidated on update;
    assessed in chat (cheap logic via the outbox, roaring over XOR, but the graph's tenant-scale
    build wall remains).
  - Records only; lint clean.
- **Still owed:**
  - Owner: graph+cache stepping stone vs TK-332 probe first; TK-332 tier; push on the owner word
- **start head:** 05427ba092d436d8e65d96c0492ee7653eea16fe

---

## 2026-12-12d · kind: close

- **follows:** 2026-12-12c
- **rows:** DEC-43 (amended, owner words: bitmap output required); TK-332 (comment)
- **receipts:**
  - guards: not run (records only); lint: clean
  - read: DEC-43; TK-332 design doc
  - asked: none
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner: a roaring bitmap per entity is a required output (search filtering, SQL); recorded on
    DEC-43, TK-332 delivers lookup_bitmap. Bloom/xor filters answered in chat: not recommended.
  - Records only; lint clean.
- **Still owed:**
  - TK-332 tier (NEXT is full); push of local commits on the owner word
- **start head:** 5e9249ae44038e567037c05f224b2a936edc1cec

---

## 2026-12-12c · kind: close

- **follows:** 2026-12-12b
- **rows:** DEC-42 (amended, owner words); DEC-43 (owner words: build a bitmap engine); TK-332
  (filed LATER, fable design landed e6a748e)
- **receipts:**
  - guards: not run (records only); lint: clean
  - read: DEC-42; docs/tk314-scale-results-2026-12-06.md; TK-318; fable design report
  - asked: none
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner tightened the lookup bar (DEC-42 amendment): under 0.5 s at every size, 1 s tolerable only
    for 1,000+ results with paging.
  - Owner asked for a third backend, a materialized roaring-bitmap engine (DEC-43); filed TK-332 at
    LATER (NEXT full).
  - Fable design (docs/tk332-bitmap-engine-design-2026-12-12.md, unmeasured): a transposed set
    engine on disk, tuples as roaring adjacency, set-at-a-time lookup, optional pins; stage 0 probe
    has a kill bar.
  - Records only; lint clean.
- **Still owed:**
  - Owner: is a constant-time per-user bitmap a requirement or a means (TK-332 open call); TK-332
    tier
  - Push: local commits ahead of origin, on the owner word (records re-run owed first)
- **start head:** 5499c149197514812283553408d8a1481ad6b817

---

## 2026-12-12b · kind: close

- **follows:** 2026-12-12a
- **rows:** DEC-42 (owner words: lookup speed bar); TK-325 (comment: measure against DEC-42); TK-228
  (comment: DEC-37 bar now set)
- **receipts:**
  - guards: not run (records only); lint: clean
  - read: TK-228 row; docs/tk228-lookup-measurement-2026-12-09.md Q2; DEC-37
  - asked: none
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner asked what TK-228 is; then set the lookup bar (DEC-42): 0.5 s target per lookup, over 1 s
    slow, about 1 s fine for 100-1,000 results.
  - PROVISIONAL reading on DEC-42: wall-clock per lookup replaces the <=1 PK-SELECT per id proposal;
    tenant-size answers (24k-243k ids) need paging, an owner API call once TK-325 has numbers.
  - Charter milestone and TK-325 now cite DEC-42. Records only; lint clean.
- **Still owed:**
  - Push: local commits ahead of origin, on the owner word (records re-run owed first)
  - Owner: confirm the DEC-42 reading; paging question when TK-325 reports
- **start head:** eaf41cf250549769eeec3819b185074bb4f3422e

---

## 2026-12-12a · kind: close

- **follows:** 2026-12-11a
- **rows:** TK-325 (NEXT); TK-331 (filed, NEXT); TK-233, TK-234, TK-238 (SOMEDAY->NEXT, owner);
  TK-318, TK-326 (NEXT then LATER, PROVISIONAL); TK-39 (retired, owner); TK-35 (kept SOMEDAY, fable
  feasible); DEC-41 (owner words)
- **receipts:**
  - guards: not run (records only); lint: clean
  - read: orient; task list; procedures.md § Rerank; rerank proposal + verify reports in
    .scratch/2026-12-12a
  - asked: none (owner questions asked through AskUserQuestion, answers recorded as DEC-41)
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner asked: list open items and rerank. Ranking agent proposed, a second agent verified
    (PASS-WITH-FIXES, fixes taken).
  - DEC-41 (owner): retire TK-39; fable on TK-35 (FEASIBLE, size L with Lean re-proof, no measured
    benefit: kept SOMEDAY with a trigger); promote TK-233/234/238; milestone = scale + iteration
    speed.
  - Charter milestone written with exit criteria (TK-325, TK-331, R6 triple). New TK-331: profile
    the gate, then gate tiers and cadence.
  - NEXT = TK-325, TK-331, TK-233, TK-234, TK-238. PROVISIONAL: TK-318 and TK-326 back to LATER to
    fit the 5-slot cap.
  - Records only; lint clean; code gate not run (no code changed).
- **Still owed:**
  - Push: local commits ahead of origin (gate COVERED on f62023e; records re-run owed for the
    records-only commits since), on the owner word
  - TK-228 DEC-37 bar for owner review; review PROVISIONAL TK-318/TK-326 demotion
- **start head:** 31ec3aeab9cf7063f88394d72845496e32b54b3b

---

## 2026-12-11a · kind: close

- **follows:** 2026-12-10a
- **tasks:** TK-327, TK-328, TK-319
- **rows:** TK-327 (closed, 027188b); TK-328 (closed, 3219e5d, plan merged into TK-319); TK-319
  (closed, 844afee, RISK-20); TK-329 (closed, 844afee); TK-330 (filed, NOW by owner pick)
- **receipts:**
  - guards: lean PASSED (381 s); conf-tile 1-5/5 PASSED (259+258x4); tests-tile 1-4/4 PASSED
    (1209+1208x3 = 4833 passed); records PASSED (4 passed, engine_lint=ran); gate_status: COVERED on
    f62023e; context-engine lint: clean
  - read: orient, TK-327/328/319/329 rows, verify.sh, gate_lock.py, gate_status.py, docs/tk328 +
    tk319 docs
  - asked: none raised in chat
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
  - pushed: c0d5555: session 2026-12-10a work, pushed on the owner word after lean re-run; full gate
    ran first; CI green on all four runs
- **summary** (the owner digest):
  - Owner asked: close the minor gaps (TK-327), deconflict engine records from lean + feedback note
    (TK-328), then do TK-319; TK-329 rode along (same files). All verified by a separate agent
    before commit.
  - TK-319 built: records phase (t2a) so a record write stales ~2 min not lean; lean keyed on proof
    scope t2p; three class locks with heartbeat so tests tiles run beside lean/conf; read-scope
    guard on tests.
  - Gate COVERED on f62023e: lean, both tile sets (4833 tests), records re-run PASSED; lint clean.
    Two-lane gate measured 7247 s total.
  - PROVISIONAL: engine-lint absent counts as NOT covered; three exclusive locks not reader-writer;
    benchmarks/ back in t2c; tk301 test as a records reader; TK-328 merged into TK-319.
  - Filed TK-330 (nested pytest.ini could bypass root conftest), NOW by owner pick. NEXT is empty:
    rerank due.
- **Still owed:**
  - Push: 9 local commits (+ this close), on the owner word
  - TK-228 DEC-37 bar (<=1 PK-SELECT per returned id) for owner review
  - Owner: whether to file a gate-profiling row; rerank NEXT
- **start head:** c0d55558500cb572e6aba1ee15e07c5cadea8f0e

---

## 2026-12-10a · kind: close

- **rows:** TK-228 (closed, 60a8472); TK-315 (closed, 017027d); TK-160 (closed, 43b3cff); TK-317
  (closed, 43b3cff); TK-322 (closed, 5b6c777); TK-103 (closed, ff18f19); TK-54 (closed, 10136c7);
  TK-149 (closed, dffda8c); TK-319 (LATER -> NOW, owner pick); TK-31 (comment)
- **receipts:**
  - guards: verify.sh 10/10 PASSED on fb4732d: lean (holes=0, audits=765, pinned=765); conf-tiles
    1291 passed (259+258x4); tests-tiles 4784 passed (1196x4; tests-tile:4/4 first run 10 failed on
    child-process 0xC0000142 under load, solo re-run 1196 passed); gate_status: COVERED;
    context-engine lint: clean
  - read: orient; board NOW/NEXT rows; .scratch/2026-12-10a/tk149-spike/SPIKE.md; agent reports
    under .scratch/2026-12-10a/
  - asked: none raised as ASK; NOW pick asked in chat, answered TK-319
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner asked: ultracode TK-228, 315, 160, 317, 322, 103, 54; investigate TK-149 and fix if
    doable. All eight closed, each verified by a separate agent before commit.
  - TK-149 fixed: fable spiked it (GO, M), opus built it: TtuDriver.lean T-driver, proved equal to
    the old driver on the fragment; ttu-inside-and/but-not is conformance-tested (27 tests), not
    proved. 7 Lean mutants red.
  - Full gate green on fb4732d (gate_status COVERED); six-seed fuzz green at 29c9922. Nothing
    pushed: HEAD is ~45 commits ahead of origin.
  - PROVISIONAL: TK-54 renamed (ShadowBattery.lean) not deleted; TK-103 split pinned at verify.sh
    step 4a2; TK-149 capstones statement-pinned but not in HEADLINE_AUDITS.
  - Advisories: TK-228 no test pins the shared memo is actually consulted; TK-315 check_many
    docstring overstates up-front shape-checking.
  - Owner asked to run python tiles concurrent with lean: not possible under the single gate.lock;
    folded into TK-319, now NOW.
- **Still owed:**
  - Push: ~45 local commits, on the owner's word
  - TK-228 DEC-37 bar (<=1 PK-SELECT per returned id) for owner review
  - Owner: whether to file a gate-profiling row (where tile time goes, paranoia share) beside TK-319
- **start head:** 1d0af31ca7e82ac368a90c3744fa5ccfbe1d5a9e

---

## 2026-12-09b · kind: close

- **rows:** TK-320 (closed, bfba9aa); TK-321 (closed, c144dbf); TK-309 (closed, 1e9f813; AC-1..AC-6
  tested); TK-228 (measured b20489a, open, promoted NOW); TK-315 (LATER -> NEXT)
- **receipts:**
  - guards: gate 2026-12-10 on 1cac1d2+TK-309 tree (=1e9f813): lean + conf-tile 1-5/5 + tests-tile
    1-4/4 all PASSED rc=0, gate_status VERDICT COVERED; fuzz 30 passed (seeds 7 19 31 53 71 97 x 5
    modules, rc=0); context-engine lint: clean
  - read: orient; task show TK-320/TK-321/TK-228/TK-309; workflow results wf_3e51f129-8b5 and
    wf_4c4f6288-6dc
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner asked: "Coordinate ultracode or subagents to get all the now and next tasks done". Two
    workflows (33 agents), every task verified by a separate agent before commit.
  - Closed: TK-320 (both backends now accept/refuse the same schema texts; D3-D8 both-refuse "no
    known use yet"), TK-321 (OpenFGA sample-stores conformance test, vendored at 6802b4d), TK-309
    (AC-3 claimed; AC-1..AC-6 all tested).
  - TK-228 measured, not fixed: 77-95% of check work inside lookup is repeated; ~0.2 ms per returned
    id, linear (41 s at 243k ids). Fix design (per-lookup shared memo) in
    docs/tk228-lookup-measurement-2026-12-09.md 6c; row kept open.
  - PROVISIONAL for owner review: TK-228 promoted to NOW and TK-315 to NEXT (engine asks the owner
    to pick NOW); TK-228 kept as the implementation row rather than a new TK-228a; TK-320 D1 keeps
    enable_boolean=False as a compile option.
  - Full ten-phase gate + 6-seed fuzz green on HEAD 1cac1d2 + TK-309 files (committed as 1e9f813);
    MIN_TESTS_ALL raised to the collected count. No processes or gate.lock left. Not pushed.
- **Still owed:**
  - Owner: confirm NOW=TK-228 / NEXT=TK-315 (or pick others), and the DEC-37 multiple TK-228
    proposes (<=1 PK-SELECT per returned id)
  - Push: 15+ local commits unpushed, only on the owner word
- **start head:** b5daaf990db7ddb7497198e3a20f1dd0dfb88491

---

## 2026-12-09a · kind: close

- **follows:** 2026-12-08b
- **rows:** DEC-40 (new, owner words); DEC-39 (accepted); TK-320 (NOW confirmed); TK-258 (owner note
  on Lean)
- **receipts:**
  - guards: not run: owner stopped the pre-push gate (no code change since f039484, whose ten-phase
    gate and fuzz sweep passed 2026-12-09)
  - read: orient context from 2026-12-08b; git status; scripts/gate_status.py; docs/gate-runbook.md
    (stale lock)
  - asked: none raised
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner (verbatim): "Okay to push / Okay to 320 now, what else is next? / Okay to dec39 / Not sure
    about the lean, we'll leave that unwritten and look into it when the next opus or fable release
    ..." -> DEC-40; DEC-39 accepted under it; TK-320 NOW confirmed; Lean model for the SCC fixpoint
    left unwritten (RISK-19 stays open), noted on TK-258.
  - Owner then (verbatim): "Okay wait if there are no code changes then stop the gate and nvm the
    push". Gate run stopped mid-lean; its verify.sh/lake/lean processes stopped and the stale
    gate.lock removed; nothing from this repo left running.
  - Not pushed: HEAD carries only record commits since f039484, which passed the full gate and fuzz
    sweep on 2026-12-09.
- **Still owed:**
  - nothing
- **start head:** 19b38c10c7fd857e8cfaecf679828ecc38182c00

---

## 2026-12-08b · kind: close

- **rows:** TK-324 (closed); TK-312 (closed, RISK-19 filed); TK-263 (closed, merged into TK-320);
  TK-320 (NEXT -> NOW); TK-321, TK-228, TK-309 (LATER -> NEXT); TK-266 (LATER -> SOMEDAY); TK-325
  (new, LATER); TK-326 (new, LATER); TK-258 (correction comment)
- **receipts:**
  - guards: gate: ten-phase gate COVERED on f039484 (lean PASSED; conf tiles 1-5 passed 253 253 253
    253 252; tests tiles passed 1162 1162 1161 1161); fuzz 6 seeds x 5 modules rc=0; context-engine
    lint clean
  - read: orient; task list; task show TK-324, TK-312, TK-311, ASK-15, ASK-16, TK-323;
    docs/tk314-scale-results-2026-12-06.md; benchmarks/results/fanout_cost_2026-10-14.jsonl
  - asked: none raised (ASK-15, ASK-16 were answered in 2026-12-08a)
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - TK-324 and TK-312 built, independently verified and closed; full ten-phase gate COVERED on
    f039484 plus fuzz seeds 7 19 31 53 71 97 green on all five modules. Not pushed.
  - TK-312 review caught and fixed a weakened assurance probe in its own first commit 63be586
    (positive-cycle probe swapped out so a LOUD scope row passed); restored in 0b361e2, strat row
    now MIXED; every admitted positive cycle shown out of the Lean fragment (0 counterexamples).
  - Rerank (owner verbatim: "okay to the prioritization", "okay to 321 before 315"): NEXT = TK-321,
    TK-228, TK-309; TK-263 merged into TK-320; TK-266 to SOMEDAY. TK-320 promoted to NOW by me after
    TK-312 closed (PROVISIONAL, easy to undo).
  - New: TK-325 realistic team-scoped Jira benchmark on SQLite + PostgreSQL (owner sizing verbatim,
    research doc docs/jira-workload-distributions-2026-12-08.md); TK-326 layered evaluation /
    stacked-oracle test (owner: "if the proof fails I would be quite suspicious").
  - Owner: record commits will be pushed by the engine in a later version; local record commits are
    not an owner rule.
  - PROVISIONAL calls to review: recursive schemas kept out of the Lean leaf-rule corpus (no SCC
    model); DEC-39 (ASK-15, space archiving only) from 2026-12-08a.
- **Still owed:**
  - push: 12 local commits since 75009f8 await the owner's word; the record commits after f039484
    touch tasks/ and docs, so re-run lean and gate_status before pushing
  - owner review: TK-320 promoted to NOW; the Lean-corpus exclusion call; DEC-39
- **start head:** 49f28aca138561062c968620f9b235e0e33224c3

---

## 2026-12-08a · kind: close

- **rows:** ASK-15 (answered, DEC-39, ruled by claude-code/claude-opus-5-5 on owner delegation);
  ASK-16 (answered, DEC-38)
- **receipts:**
  - guards: not run
  - read: orient; task list; task show ASK-15, ASK-16, TK-323; engine lint: clean
  - asked: ASK-15, ASK-16 raised in chat
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
  - pushed: 75009f8: the 2026-12-07d close, pushed on the owner's instruction so origin matches
    master; lean ran first per the 2026-12-07d close digest (not re-checked here)
- **summary** (the owner digest):
  - ASK-16 owner (verbatim): "similarly unsure, but you can just follow the docs" -> DEC-38:
    confluence-administrators gets no edit right on existing pages, as built in TK-323.
  - ASK-15 delegated (owner unsure; saw a label + plugin "archived" stamp, not native) -> DEC-39
    PROVISIONAL, my call: space archiving only; the plugin stamp changes no permissions, so nothing
    to model. Review and accept when you can.
  - Owner on the 75009f8 flag (verbatim): "i told a session to push the close so we're up to date
    with master, i don't really like having a hanging local commit since that means another session
    on another machine might think something is still ongoing"
  - Owner chose not to push this session's commits (asked in chat); they stay local.
- **Still owed:**
  - push: this session's record commits are local (owner chose not to push now); the next push
    carries them after lean
  - DEC-39 is PROVISIONAL: owner review, then decision accept
- **start head:** 75009f8c31558cc7729e76b6a922a297f4d114f1

---

## 2026-12-07d · kind: close

- **continues:** 2026-12-07c
- **rows:** none (feedback entry, push)
- **receipts:**
  - guards: not run at close: lean runs next on the closed tree (records first, then gate, then
    push); tiles still covered from b76f5e1 (1124/1124/1124/1123 passed); context-engine lint clean
  - read: chat context
  - asked: none raised this session
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner (verbatim): "Also record in context engine feedback that tests on docs probably shouldn't
    cover the record commits otherwise that breaks the sequencing, and include this specific case as
    a study". Filed with the 2026-12-07 case study; finding: gate_status keys docs/ledger as
    lean-only, but test_tasktool reads it.
  - Owner (verbatim): "Okay do that and push and we should be level with master". Records written
    first; lean runs next on this closed tree, then the push.
- **Still owed:**
  - TK-324 (NOW): fast citation lint + engine-based ask receipts
- **start head:** fc9bb3b4bad5b9d43e0628d26d86f4d0dacec58f

---

## 2026-12-07c · kind: close

- **continues:** 2026-12-07b
- **rows:** none (gate and push only)
- **receipts:**
  - guards: gate on b76f5e1: lean PASSED; conf tiles 251/250/250/250/250 passed; tests tiles
    1124/1124/1124/1123 passed; gate_status.py VERDICT: the ten-phase gate is COVERED on this tree;
    context-engine lint: clean; CI: gate, fuzz, canary, docs success
  - read: chat context
  - asked: none raised this session
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner (verbatim): "if the push gate is green then push, if not then commit and lmk and we'll
    just build more stuff". Gate COVERED on b76f5e1, pushed 4aadbb5..b76f5e1; CI green on gate,
    fuzz, canary, docs.
  - Owner (verbatim): "laptop was sleeping for a while earlier, you can keep going". The first gate
    run hung in tests-tile:2/4 across the sleep; the stray pytest was stopped and the last three
    phases re-run green.
- **Still owed:**
  - TK-324 (NOW): fast citation lint + engine-based ask receipts
  - TK-228: propose and measure the absolute ms bar; TK-309: AC-3 compile-time claim
- **start head:** 3650b5303eb0cd672840ab50c4a6f5d80c120a70

---

## 2026-12-07b · kind: close

- **continues:** 2026-12-07a
- **rows:** TK-301 (closed, CI half proven on a deleted scratch branch); TK-228 (commented: DEC-37
  absolute-ms bar); TK-305, TK-309, TK-313 (commented: rulings accepted); TK-324 (promoted NOW)
- **receipts:**
  - guards: not run: records and docs only since the COVERED gate on 4aadbb5; fast checks:
    test_tasktool + test_tk123_no_internal_refs + test_tk301_engine_ref_pin 111 passed, handoff_lint
    clean, context-engine lint: clean
  - read: chat context; TK-228, TK-301, TK-305 rows; docs/tk34-canary-2026-12-07.md; batch4
    rulings.md
  - asked: none raised this session
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner (verbatim): "okay to all, and we can consider \"not much slower\" in absolute terms, e.g.,
    some number of milliseconds? scaled to a db query latency?" Recorded as DEC-37: PROVISIONAL
    rulings accepted; DEC-22 speed bar read in absolute ms vs a DB query.
  - Owner (verbatim): "yes you can push the broken branch, record the outcome somehow then remove
    the branch and keep only the record". Done: engine-lint red on G-D10 in CI run 47763867995;
    branch deleted; TK-301 closed.
  - TK-324 promoted to NOW (agent call, PROVISIONAL): NEXT held only TK-324 and TK-312, which waits
    on TK-311.
- **Still owed:**
  - TK-228: propose the absolute bar (reference query, multiple), measure on SQLite and PostgreSQL,
    confirm with the owner
  - TK-309: claim a compile-time refusal test for AC-3, sabotage it red, verify, set tested, close
  - push: master is 8 commits ahead of origin (records and docs only); gate before pushing
- **start head:** 7ba6af58a6cae2658d753ea90ce0d0de773e9d68

---

## 2026-12-07a · kind: close

- **follows:** 2026-12-05c
- **rows:** ASK-17 (answered DEC-35, closed); DEC-36 (owner, recorded; bracketed correction); TK-309
  (open: AC-3 reworded, compile-time claim owed); TK-324 (filed NEXT)
- **receipts:**
  - guards: gate_status.py on 4aadbb5: VERDICT: the ten-phase gate is COVERED on this tree (10
    phases PASSED, gate_status rc=0); after it, records only: test_tasktool +
    test_tk123_no_internal_refs 109 passed, handoff_lint clean, context-engine lint: clean
  - read: orient (compact hook), TK-309 show, docs/criteria.md, docs/context-engine-feedback.md
  - asked: ASK-17 raised in chat (answered this session)
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner (verbatim): "cpu is free, gate and push if we're not halfway through something". Batch 4
    gated COVERED on 4aadbb5 and pushed; CI green on gate, fuzz, canary, docs.
  - Two gate reds on the way: lean (frozen-ledger asked lint vs ASK-17 at NEXT; ASK-17 demoted) and
    tests-tile:2/4 (run-together task id in the 2026-12-05c ledger entry; fixed 4aadbb5).
  - ASK-17 answered (DEC-35): AC-3 reworded to "refused when the graph index is built from it". AC-3
    stays planned until a compile-time refusal test claims it.
  - DEC-36 (owner): catch citation-format slips with a fast lint, filed as TK-324; the same slip got
    into DEC-36 itself and was repaired by record correct.
  - Engine feedback filed: id-shape check before stamping, a repair path for stamped slips,
    frozen-ledger lint recurrence.
- **Still owed:**
  - TK-309: claim a compile-time refusal test for AC-3, sabotage it red, verify, set tested, close
  - TK-324: fast citation lint + engine-based ask receipts in handoff_lint
  - owner review of PROVISIONAL rulings (ASK-17 demotion, TK-305/313/309 fable rulings); TK-301,
    TK-228 owner questions as before; d6d25ba and this close unpushed (records only)
- **start head:** f879f6347edd38be4332c08ea1891a66bc833099

---

## 2026-12-05c · kind: close

- **rows:** TK-146 (closed); TK-306 (closed); TK-307 (closed); TK-288 (closed); TK-145 (closed,
  RISK-15); TK-148 (closed); TK-305 (closed); TK-308 (closed, RISK-16, CI proven c03c0f2); TK-301
  (open NOW: CI lint green, corrupted-record CI half owed); TK-34 (closed, RISK-18, CI proven);
  TK-313 (closed, RISK-17); TK-309 (open: AC-1,2,4,5,6 tested; AC-3 waits ASK-17); TK-228
  (commented: DEC-22 speed bar reads red at small scale); ASK-17 (filed, raised)
- **receipts:**
  - guards: gate not run on HEAD 556e13e (gate_status: NOT covered; last COVERED c03c0f2, all 10
    phases PASSED); lint: clean
  - read: orient; docs/batch-plan-after-tk323-2026-12-06.md; batch lead plans in
    .scratch/2026-12-05c/
  - asked: ASK-17 raised in chat
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner DEC-34 (verbatim): skip the gate when no push is needed; gate and push after large
    integrations. CLAUDE.md DEC-33 line updated.
  - Batches 1-4 of docs/batch-plan-after-tk323-2026-12-06.md built: 10 rows closed, TK-301 and
    TK-309 open. Pushed bf0c050, 7493fa7, c03c0f2, each after a COVERED full gate; CI green on
    7493fa7 and c03c0f2 (gate, fuzz, canary, docs, engine-lint).
  - CI red on bf0c050 fixed (5df67af, dea6ee0): hypothesis auto-loaded its derandomized CI profile,
    so repo profiles lost the example DB and every past fuzz.yml multi-seed sweep repeated one
    seed's examples; profiles now parent on default.
  - Fast checks missed two citation slips the gate caught (TK107 docstring, TK-305 cites);
    test_tasktool + no_internal_refs now run on every commit.
  - Owner stop (verbatim): Don't start any new tasks, token quota has reset, just finish up what you
    were doing and we can stop at a good junctire. Batch 4 (817f69d..556e13e) is committed locally,
    not gated, not pushed.
  - Fable used: TK-145/TK-305 arbiter (5 calls), TK-313/TK-309 arbiter (6 calls); rulings
    PROVISIONAL on the rows for owner review.
- **Still owed:**
  - full phased gate on 556e13e (batch 4: TK-313 +96 tests, floors 4495), then push with a CI
    watcher on gate, fuzz, canary, docs
  - ASK-17 (AC-3 wording); TK-301 corrupted-record CI proof needs owner word on a scratch-branch
    push; TK-228 DEC-22 speed bar at small scale
  - owner review of PROVISIONAL fable rulings (TK-305 items 1,5; TK-313/309 rulings.md); ASK-15,
    ASK-16, Q-O8, TK-266, TK-302, TK-321 still open
  - scripted generator gen_worlds.py exists only in .scratch; batches 5-9 not started
- **start head:** 2422351595ab352c1de9414a35c8340f5dd79f85

---

## 2026-12-05b · kind: close

- **continues:** 2026-12-05a
- **rows:** TK-311 (commented: DEC-28 rename toy to shape name, DEC-29/30 links); TK-320 (filed
  LATER: backend acceptance parity, deps TK-312); TK-321 (filed LATER: OpenFGA sample-store
  assertions as conformance test); TK-322 (filed LATER: generators draw mixed D+C+T unions); TK-314
  (commented: measure lookups on deep restricted tree)
- **receipts:**
  - guards: full gate 10/10 PASSED on t2a:d0a0a6548826 (lean holes=0 audits=745; conf
    250/249/249/249/249; tests 1001/1001/1001/1000); gate_status COVERED; lint clean
  - read: docs/runbooks/procedures.md § Clean close
  - asked: none (ASK-14 already raised 2026-12-05a)
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner decisions DEC-28 (keep toy confluence.fga under a shape name), DEC-29 (both backends
    accept the same schemas: graph catches up, or both refuse no-known-use shapes), DEC-30
    (conditions refused by both). Census docs/tk311-acceptance-census-2026-12-05.md:
    graph-refuses/set-accepts D1-D10; no prior acceptance-parity rule existed. OpenFGA sample-stores
    survey: 36/50 models accepted by all four paths; 1417 check + 220 list_objects assertions, 0
    mismatches; 14 blocked by conditions; one generator shape gap. Filed TK-320/321/322 at LATER
    (NOW/NEXT full); suggested TK-321 to NEXT over TK-308 (owner's pick). Full gate COVERED on
    t2a:d0a0a6548826; committed e3b2822.
- **Still owed:**
  - ASK-14 (Cloud vs DC); owner pick on TK-321 -> NEXT; push of 228888f..HEAD needs owner word +
    gate
- **start head:** ec9f7fe10a7f3d8547ea0ce397696feb3dc6b0fc

---

## 2026-12-05a · kind: close

- **continues:** 2026-12-03a
- **rows:** TK-311 (commented: owner words, research+verify landed in 3dd5fbc, provisional calls);
  ASK-14 (filed LATER, raised)
- **receipts:**
  - guards: full gate 10/10 PASSED on t2c:4d215252bb4b (lean holes=0 audits=745; conf
    250/249/249/249/249; tests 1001/1001/1001/1000); gate_status COVERED; lint clean
  - read: docs/runbooks/procedures.md § Clean close
  - asked: ASK-14 raised in chat
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Owner asked how we know the real Confluence schema and to get as close as possible: researched
    Atlassian's public docs into docs/tk311-atlassian-semantics-2026-12-05.md (44 cited rules, 83
    doc-derived scenario rows, draft confluence.fga/jira.fga). Independent verify
    (docs/tk311-atlassian-semantics-verify-2026-12-05.md): SOUND-WITH-FIXES, D1-D8 applied (J27
    encodes documented bug JRACLOUD-71397, excluded; scen.py now exits 1 on mismatch). PROVISIONAL
    calls on TK-311: replace confluence.fga in place with graph refusal pinned until TK-312;
    marker/and restriction form; REASONED rows ship flagged; Cloud-shaped pending ASK-14. Fixed
    red-at-HEAD lean: CLAUDE.md 33740 -> 33309 bytes (fb4d2e6 had exceeded MAX_BYTES). Full gate
    green, gate_status COVERED; committed 3dd5fbc.
- **Still owed:**
  - ASK-14 answer (Cloud vs DC); push of 228888f..HEAD needs owner word + gate; TK-311 next action:
    build fixtures + doc-derived tests
- **start head:** 195bcdbd16d643e25915f1dde4712b8a4aa5ebc8

---

## 2026-12-03b · kind: close

- **rows:** none
- **receipts:**
  - guards: not run: docs-only; lint clean
  - read: CLAUDE.md
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
- **summary** (the owner digest):
  - Set up docs/context-engine-feedback.md and its CLAUDE.md paragraph (context-engine US-28)
- **Still owed:**
  - nothing
- **start head:** 1306b3afc2e2c1d885de4c58402b0cb9f999f623

---

## 2026-12-03a · kind: close

- **rows:** TK-311 (filed NOW); TK-312, TK-313, TK-314 (filed NEXT); TK-315, TK-316, TK-317, TK-318,
  TK-319 (filed LATER); TK-146 (NOW->NEXT); TK-148, TK-305, TK-309 (NEXT->LATER); TK-266
  (SOMEDAY->LATER); TK-288, TK-262 (commented)
- **receipts:**
  - guards: verify.sh 2026-12-03 on 10ae3af tree: lean PASSED; conf-tile 1-5: 250+249+249+249+249
    passed; tests-tile 1-4: 1001+1001+1001+1000 passed; gate_status COVERED; lint clean; CI 10ae3af
    gate+docs success
  - read: orient; CLAUDE.md; contract; procedures.md Clean close; triage/verify/plan docs (via
    agents)
  - asked: none raised (no open asks)
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-12-02a
  - pushed: 13667c4: pushed 2026-11-30 while no session was open; found by orient 2026-12-03a, now
    superseded by the gated push of 10ae3af
- **summary** (the owner digest):
  - Triaged a downstream Atlassian-app agent list: audit + independent verify + fable plan in
    docs/atlassian-integration-{triage,verify,plan}-2026-12-03.md.
  - Finding: Confluence per-ancestor intersection (positive recursion through and) is served by
    SetEngine/oracle but refused by the graph index (CyclicDerivedDependency); TK-312 fixes it,
    design DEC-25 (accepted via DEC-26).
  - Owner scope DEC-24: library owns arbitrary-schema support, correctness, scalability;
    migration/Data Center differential/HTTP service are the app repo (DEC-17 stands).
  - Filed TK-311..TK-319 and re-ranked; CLAUDE.md goal line refined per DEC-24/26; TK-319 (DEC-27)
    makes records/docs-only changes gate cheaply.
  - Pushed 13667c4..10ae3af after a full green gate; CI gate + docs runs green.
- **Still owed:**
  - push of this close and DEC-27/TK-319 commits (records only; next push gate covers them)
- **start head:** 30e76c6fb06373b91359f95a2505b108ea7b1a9a

---

## 2026-12-02a · kind: close

- **rows:** none (engine upgrade only)
- **receipts:**
  - guards: 10 passed (verify.sh phases lean, 5 conf-tile, 4 tests-tile; rc=0 each); lint clean
  - read: CLAUDE.md, orient, kit README § 4, RELEASE-NOTES stamps
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: set
- **summary** (the owner digest):
  - Upgraded the engine pin 39edf65 to 8e253bb (7798d0f): OKF v0.3, superseded_by path in decision
    and story types, DEC-10/11/12 migrated, index.md in 4 bundles, manual-mode runbook, CLAUDE.md
    pin.
  - Gate: all 10 verify.sh phases PASSED on this tree; lint clean.
- **Still owed:**
  - push (owner's word)
- **start head:** 1199baa7b46578dba168c6f2149d8452361d8f71

---

## 2026-12-01a · kind: close

- **rows:** none (engine upgrade only)
- **receipts:**
  - guards: gate covered: lean PASSED, conf 5/5 and tests 4/4 tiles PASSED (4003 tests collected);
    lint clean; 10 passed phases
  - read: CLAUDE.md, kit README section 4
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: set
- **summary** (the owner digest):
  - Upgraded the engine pin f0469ad to 39edf65 (365cb79): 3 runbooks, fan-out route caps, CLAUDE.md
    pin.
- **Still owed:**
  - nothing
- **start head:** 13667c48b062d0a87ce2b5916e3dead90190e570

---

## 2026-11-27a · kind: close

- **rows:** none (context-engine CE-263 step 2: engine re-pin and plugin; no board item here)
- **receipts:**
  - guards: verify.sh ten phases on t2c:05f4d9ae6432 (2026-11-27): 10 passed (each rc=0, PASSED
    read): lean holes=0 audits=745 pinned=745; conf K=5 1246 passed; tests K=4 4003 passed;
    gate_status COVERED on this tree; context-engine lint clean
  - read: orient; CLAUDE.md (full); HANDOFF.md; the CE-263 worker brief (kit README § 4 Upgrade, §
    Claude Code plugin); procedures § Session start, § Clean close
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: set
- **summary** (the owner digest):
  - Engine re-pinned 989982a -> f0469ad per kit README § 4 (context_engine.hook, for the
    context-engine plugin; context-engine CE-263, DEC-360 there): env rebuilt, old env kept at
    .context-engine/env-989982a (gitignored) (b12659a).
  - Contract, kit block and context.toml template unchanged; runbooks manual-mode, procedures,
    sabotage replaced by the new kit copies (none was edited here); lint clean; no G-D3 waiver; no
    agent decision-accept instruction to amend.
  - The plugin (local scope) now prints orient and serves the MCP tools; this clone's own orient
    hook removed from .claude/settings.local.json (permissions untouched, 17 allow entries before
    and after); no local MCP server was registered.
  - Probe (claude -p, haiku): exit 0, one orient from the plugin ce-engine, MCP
    plugin:context-engine:engine only, subagent type context-engine:worker.
  - Banner cut: the pin line and a plugin line (71a3617), set before the gate so this close does not
    stale the tiles.
  - Gate: the ten verify.sh phases PASSED on this tree and gate_status says COVERED; nothing pushed.
- **Still owed:**
  - Push master (5b72f2f, 6867df6, 71a3617, b12659a and this close) on the owner word, with a CI
    watcher
  - Owner: pick a TK-43 draft in .scratch/s25a/tk43-drafts.md (gitignored, only copy)
  - Delete .context-engine/env-989982a (the 989982a engine env) once nothing names it
  - Reinstall the plugin here once context-engine CE-264 agent files are committed: this install
    copied its uncommitted plugin/agents work in progress
- **start head:** 6867df6531a653483c24c5d6b720f1d86d0fdff4

---

## 2026-11-25a · kind: close

- **follows:** 2026-11-24b
- **rows:** ASK-13 (granted); TK-239 (closed, dup of TK-229); TK-252 (closed); TK-303 (closed, 0.1.3
  released); TK-305 (NEXT); TK-288 (LATER); TK-34 (LATER, rescoped on-push); TK-302 (LATER); TK-132,
  TK-144, TK-153, TK-155..157, TK-185, TK-308 (salvage comments)
- **receipts:**
  - guards: verify.sh ten phases at 6560444: 10 passed (each rc=0, PASSED read); gate_status
    COVERED; lint clean; later commit 5b72f2f is records only, gate not re-run
  - read: orient; .scratch/s24b/prioritize/proposal.md; docs/runbooks/release.md
  - granted: ASK-13
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: set
- **summary** (the owner digest):
  - Owner: "yes to all and clean up scratch too" (ASK-13, grant).
  - Board re-rank applied: NOW TK-146; NEXT TK-309, TK-148, TK-305, TK-308; TK-239 and TK-252 closed
    (TK-252 verified first-hand); TK-34 rescoped to an on-push perf check; TK-302 stories queued
    LATER.
  - Scratch: audited, 7 SALVAGE findings moved into task rows and a dated CORRESPONDENCE.md
    correction (verified by a second agent), 1274 paths to the Recycle Bin (~91 MB); 5 UNCLEAR kept.
  - Gate COVERED, pushed 6560444, CI gate+docs green; publish dry run on 6560444 green; v0.1.3
    tagged and live on PyPI; install trial + installed_smoke.py 108 passed, 0 failed.
  - TK-43 README notes in the owner voice drafted for approval at .scratch/s25a/tk43-drafts.md (not
    written into README).
- **Still owed:**
  - Owner: pick a TK-43 draft in .scratch/s25a/tk43-drafts.md (gitignored, only copy)
  - Push the records-only commits 5b72f2f and this close on the owner word
- **start head:** 0f5507cfdabf58651e02a319aaaab19b833fb20d

---

## 2026-11-24b · kind: close

- **follows:** 2026-11-24a
- **rows:** DEC-23 (new, owner); TK-308 (comment: DEC-23 relaxes to local and/or CI on push); TK-310
  (new, SOMEDAY)
- **receipts:**
  - guards: verify.sh ten phases at 8ea2950: 10 passed (each rc=0, PASSED line read); gate_status
    COVERED; context-engine lint clean
  - read: orient; DEC-22; DEC-23; docs/charter.md; docs/criteria.md
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-11-16a
- **summary** (the owner digest):
  - Owner words recorded verbatim as DEC-23 (ORM backend abstraction, psycopg locks/pubsub optional,
    fuzz local and/or CI on push, why G-1 is an attempt).
  - Charter and CLAUDE.md fuzz clause updated from DEC-23 by a writer, checked by a separate
    verifier (2 overstatements fixed), gate COVERED, committed 8ea2950; not pushed.
  - Board prioritization proposed read-only in .scratch/s24b/prioritize/proposal.md: NOW TK-146;
    NEXT TK-309, TK-148, TK-305, TK-308, TK-303; close TK-239, TK-252 (verify first). Nothing
    applied.
- **Still owed:**
  - Owner: apply the proposed re-rank and the two closes (TK-252 verified first)?
  - Owner: push the 5 local commits (41b24c0..8ea2950 + close) and tag v0.1.3 (TK-303), then install
    trial
  - Owner: write user stories (TK-302)? on-push perf-vs-brute-force check (TK-34)? TK-43 README
    notes in owner voice?
- **start head:** 4f919c3a1551e1104c9888cc1b32d4d56b0e795a

---

## 2026-11-24a · kind: close

- **follows:** 2026-11-23a
- **rows:** ASK-12 (granted); DEC-16 (accepted); DEC-22 (new, owner); TK-308 (new, NEXT); TK-309
  (new, NEXT)
- **receipts:**
  - guards: 10 passed (lean, conf-tile 1-5, tests-tile 1-4) at 7f46197 + lint clean
  - read: docs/charter.md; docs/criteria.md
  - asked: none
  - granted: ASK-12
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-11-16a
- **summary** (the owner digest):
  - Owner: "Okay to all recommendations" (ASK-12, grant): DEC-16 accepted; TK-304 D1, TK-275 calls,
    2026-11-20a rerank, TK-146 in NOW accepted. 0.1.3 prep 4937211 pushed (CI green), publish dry
    run green, tag waits on the owner. decision_index removed. Charter and criteria filled from the
    owner words DEC-22 (7f46197, verified by a second agent, gate COVERED); AC-6 is the headline
    (engine refuses AC-0). TK-308 fuzz-on-push, TK-309 criterion markers.
- **Still owed:**
  - v0.1.3 tag on the owner word, then the install trial + installed_smoke.py (TK-303)
  - Push 7f46197 and the close commit on the owner go
- **start head:** 83f17df5dbb4cba68d36497b7d6994143793c92a

---

## 2026-11-23a · kind: close

- **follows:** 2026-11-22a
- **rows:** ASK-11 (granted)
- **receipts:**
  - guards: 10 passed (lean, conf-tile 1-5, tests-tile 1-4) + lint clean + fuzz 30/30 passed
  - read: none
  - asked: none
  - granted: ASK-11
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-11-16a
  - pushed: 0602841: owner go, ASK-11
- **summary** (the owner digest):
  - Owner: "Gate and push" (ASK-11, grant). Ten-phase gate COVERED on 0602841, lint clean; fuzz
    seeds 7,19,31,53,71,97 x 5 fuzz.yml modules all green (TK-304 read change). Pushed
    705407e..0602841; CI gate run 45079305281 and docs run 45079305298 green.
- **Still owed:**
  - Review TK-304 D1, the TK-275 design calls and the provisional NOW pick (TK-146)
  - CHANGELOG ### Fixed line for TK-304 at the next release
  - Publish dry run, v0.1.3 tag on the owner word, install trial (TK-303); review DEC-16 and the
    2026-11-20a rerank; delete .context-engine/env-309641b
- **start head:** 7df03fc5083cb032ecc5cecb7a7d8ba84dedc7d3

---

## 2026-11-22a · kind: close

- **continues:** 2026-11-21b
- **rows:** TK-275 (closed); TK-304 (closed); RISK-1 (retired); TK-146 (promoted to NOW,
  provisional); TK-307 (commented)
- **receipts:**
  - guards: 10 passed (phases: lean, conf-tile 1-5, tests-tile 1-4) on 4b313ad, lint clean,
    gate_status COVERED; no fuzz sweep
  - read: orient, TK-275, TK-304, agent reports
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-11-16a
- **summary** (the owner digest):
  - Owner: "build stuff until then" (until the 4am token reset). Two rows done, all local, nothing
    pushed.
  - TK-275 closed (a727173, 235e9b2): 21 closed-row ACTIVE-PLAN docs frozen; handoff_lint now reds a
    plan doc whose named rows are all closed (17 sabotages seen red). TK-146 promoted to NOW as a
    provisional placeholder.
  - TK-304 closed (019c3c3, 84daa15, 4b313ad): lookup_reverse/expand no longer list a userset key
    check() refuses, same predicate both backends (D1, PROVISIONAL); RISK-1 retired; MIN_TESTS_ALL
    3995->4003.
- **Still owed:**
  - Fuzz sweep (read algorithm changed, TK-304) before pushing master 705407e..HEAD; push on the
    owner go
  - Review TK-304 D1, the TK-275 design calls and the provisional NOW pick (TK-146)
  - CHANGELOG ### Fixed line for TK-304 at the next release
  - Publish dry run, v0.1.3 tag on the owner word, install trial (TK-303); review DEC-16 and the
    2026-11-20a rerank; delete .context-engine/env-309641b
- **start head:** 8a5051f65b9d00ad97e02a5ad83789044cf0834f

---

## 2026-11-21b · kind: close

- **rows:** ASK-10 (granted, closed)
- **receipts:**
  - guards: 10 passed (phases: lean, conf-tile 1-5, tests-tile 1-4) on 705407e, lint clean,
    gate_status COVERED
  - read: orient, ASK-10, subagent report
  - granted: ASK-10
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-11-16a
- **summary** (the owner digest):
  - Owner granted the push (ASK-10): "Okay to push, token budget is almost up so use minimal tokens
    for this".
  - Gate re-run green on 705407e (all ten phases, lint clean); pushed 84743f4..705407e; CI green
    (gate run 44908478041, docs run 44908478098).
  - One tests-tile:1/4 run went red (47 failed, DLL init error 0xC0000142) after a haiku helper
    backgrounded it and lost the console; re-run in the foreground, all four tiles passed. A haiku
    helper cannot be trusted with a long phase here.
- **Still owed:**
  - Publish dry run (workflow_dispatch of publish.yml), then the v0.1.3 tag on the owner word, then
    install trial + installed_smoke.py (TK-303)
  - Review DEC-16 and the 2026-11-20a rerank moves
  - Delete .context-engine/env-309641b
- **start head:** 63579c2918db40ab87aff8b159fa2ae7ae5a2ba1

---

## 2026-11-21a · kind: close

- **continues:** 2026-11-20a
- **rows:** ASK-9 (granted, closed); ASK-4..8 (answered as DEC-17..21, closed); TK-264, TK-36,
  TK-243 (closed, retired); TK-67 (closed, merged into TK-277); TK-277 (Traps updated); TK-255
  (closed, retired); TK-303 (push + CI done; dry run and tag still owed)
- **receipts:**
  - guards: ten-phase gate at 8768dc6 (2026-11-21): lean PASSED; conformance 1246 passed
    (250+249+249+249+249); tests 3962 passed (991+991+990+990); gate_status COVERED there; the
    TK-255 close and this close are records-only and stale the tiles; lint: clean
  - read: orient (resumed context); tasks/ASK-4..8; .scratch fable second opinion
  - granted: ASK-9
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-11-16a
- **summary** (the owner digest):
  - Owner granted the push ("Okay push", ASK-9): gate re-run green at 84743f4, pushed
    fae13a2..84743f4, CI green (gate run 44883322220: all 10 jobs; docs run 44883322223).
  - Owner: "Okay to all of fables calls" -> DEC-17..21: TK-264, TK-36, TK-243 retired; TK-67 merged
    into TK-277 with the FoldAdmits stay-sites re-cited by symbol (checked first-hand); TK-255
    retired with the test comment rewritten (8768dc6, comment-only).
  - New standing rule (owner): babysitting gate phases and CI goes to a haiku agent the worker
    blocks on.
- **Still owed:**
  - Push master 84743f4..HEAD (records + the test comment) on the owner's go, after a gate re-run on
    that tree
  - Publish dry run (workflow_dispatch of publish.yml), then the v0.1.3 tag on the owner's word,
    then install trial + installed_smoke.py (TK-303)
  - Review DEC-16 and the 2026-11-20a rerank moves (accept or overturn)
  - Delete .context-engine/env-309641b (the 0.5 engine env) once nothing names it
- **start head:** 3a144e45aad6a24265fe298b897a434eb0147064

---

## 2026-11-20a · kind: close

- **tasks:** TK-185
- **rows:** TK-185 (closed, cd48245); TK-303 (new, NEXT); TK-304 (new, NEXT); TK-305 (new, LATER);
  TK-306 (new, LATER); TK-307 (new, LATER); TK-275 (promoted NOW); TK-146, TK-148, TK-288 (promoted
  NEXT); 13 perf/parked rows to SOMEDAY (0c76fd7); ASK-4..8 (new, raised); DEC-16 (PROVISIONAL)
- **receipts:**
  - guards: ten-phase gate at d2effc4 (2026-11-20): lean PASSED; conformance 1246 passed
    (250+249+249+249+249); tests 3962 passed (991+991+990+990); gate_status COVERED there; fuzz 5
    modules x 6 seeds green. After the records-only commits cd48245/0c76fd7 gate_status says NOT
    covered on the current tree (records stale the tiles). lint: clean
  - read: orient; task show TK-185; docs/runbooks/procedures.md (session start, intake, clean close,
    rerank, housekeeping); docs/charter.md
  - asked: ASK-4, ASK-5, ASK-6, ASK-7, ASK-8
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: kept 2026-11-16a
  - pushed: fae13a2: the 2026-11-16a close and banner records (with ebf71d8, f3e1037) pushed while
    no session was open; whether the gate ran first is not recorded
- **summary** (the owner digest):
  - TK-185 done: reads refuse an undeclared type/relation identically on Store and SetEngine
    (DEC-16, PROVISIONAL), C3/C4/C6 fixes, docs C1/C2/C8, docstrings, lint_gate prints type-check
    versions; 0.1.3 bumped (3b5ea66, 0d5bf34, d2effc4).
  - Independent verifier: SHIP WITH NOTES; equivalence probe 0 answer differences over 4 read paths;
    sabotages re-run red then green; residuals RISK-1..3 (D03 list-vs-check gap is TK-304).
  - Push of efc8de3..d2effc4 was refused by the harness permission classifier; nothing pushed, no
    tag. Release steps are TK-303 (NEXT).
  - Sprint rerank (verified by a second agent): NOW TK-275; NEXT TK-303, TK-304, TK-288, TK-146,
    TK-148; 10 perf rows + TK-277/243/255 to SOMEDAY (TK-277 owed piece split as TK-306). Agent
    calls, PROVISIONAL.
  - Owner questions raised: ASK-4 retire TK-264, ASK-5 retire TK-36, ASK-6 merge TK-67 into TK-277,
    ASK-7 retire TK-243, ASK-8 retire TK-255.
- **Still owed:**
  - Push master (efc8de3..HEAD) on the owner's go, after re-running the gate on the current tree,
    with a CI watcher (TK-303)
  - Publish dry run, then the v0.1.3 tag on the owner's word, then the install trial +
    installed_smoke.py (TK-303)
  - Answers to ASK-4..8; review DEC-16 and the rerank moves (accept or overturn)
  - Delete .context-engine/env-309641b (the 0.5 engine env) once nothing names it
- **start head:** fae13a2656170ad8b1936edea0256f49f0117409

---

## 2026-11-16a · kind: close

- **rows:** DEC-13..15 (ACCEPTED by decision accept --owners, the 0.6 upgrade step); no board item
  (the work is context-engine CE-235)
- **receipts:**
  - guards: lean PASSED (holes=0, audits=745, pinned=745) on this tree; conf-tile 1-5/5 (249 passed
    each) and tests-tile 1-4/4 (961, 960, 960, 960 passed) cover it (gate_status.py: the ten-phase
    gate is COVERED); lint clean
  - read: orient; CLAUDE.md (Start here, Gate, record engine, Running things); HANDOFF.md; kit
    README § Upgrade
  - housekeeping: hk run close: 0 writes, 0 op log lines
  - banner: set
  - pushed: ebfe7d2: the 2026-11-04a record commits, pushed 2026-11-05 with no session open; whether
    the gate ran first is not recorded (gate_status shows the tiles green on 2026-11-04)
- **summary** (the owner digest):
  - Engine upgraded 309641b -> 989982a (framework 0.5 -> 0.6) per kit README § Upgrade: contract,
    kit block, runbooks, ACCEPTED enum, Unverified hazards route; the owner's DEC-13..15 marked
    ACCEPTED (ebf71d8).
  - README cites no record id and is listed under [guards] reader_docs, so G-D13 guards it
    (f3e1037), for context-engine CE-235.
  - Sabotage: TK-120 put back in README.md prose -> G-D13 red, restored -> clean.
  - Banner cut to its durable lines, as the 0.6 engine requires (board and push lines are orient's
    now); this stales the t2c tiles, re-run after the close.
  - Old engine env kept at .context-engine/env-309641b (gitignored) for the owner to delete.
- **Still owed:**
  - Push master (ebf71d8, f3e1037 and records), on the owner's go, with a CI watcher
  - Delete .context-engine/env-309641b (the 0.5 engine env) once nothing names it
- **start head:** ebfe7d2b23aacd95841c9d27678a4ef35a46fad4

---

## 2026-11-04a · kind: close

- **rows:** TK-301 (filed LATER); TK-302 (filed SOMEDAY)
- **receipts:**
  - guards: gate_status.py: VERDICT: the ten-phase gate is COVERED on this tree (lean PASSED holes=0
    audits=745; conf-tile 1-5/5 PASSED 1246 collected; tests-tile 1-4/4 PASSED 3841 collected,
    961+960+960+960 passed); context-engine lint: clean
  - read: orient; CLAUDE.md; docs/runbooks/procedures.md (Session start, Intake, Clean close,
    Housekeeping); context.toml
- **summary** (the owner digest):
  - ce-cutover is merged and on origin/master (3e63fd7, pushed 2026-11-04 18:55 by the
    context-engine CE-167 session with no zanzibar session open; gate_status COVERED on 3e63fd7
    first, CI green, no tag); worktree zanzibar-ce-cutover and branch ce-cutover removed, backup
    kept.
  - Owner answers recorded verbatim from context-engine 2026-11-04a: DEC-13 coordinator rule
    (ASK-32), DEC-14 CI engine lint job (ASK-30), DEC-15 charter goals and stories eventually
    (ASK-31).
  - CLAUDE.md § Delegation now points at the contract coordinator rule (0fd366a).
  - New: TK-301 (LATER) engine-install-and-lint job in gate.yml; TK-302 (SOMEDAY) charter in owner
    words, survey goals G-1..G-4 as labelled agent drafts.
  - DEC-10..12 superseded by DEC-13..15: record new stamped and committed bodies citing
    context-engine ids bare, which lint G-D3 fails (engine finding: record new does not lint before
    its commit).
  - Commits stay local (not pushed). NEXT is empty: a rerank is due.
- **Still owed:**
  - push of the 2026-11-04a record commits: owner word needed
  - rerank: NEXT is empty
- **start head:** 3e63fd73e6d0e52f4f780b5899d3f18e469ced9a

---

## 2026-11-03a · kind: close

- **rows:** TK-1..TK-300, ASK-1..ASK-3 (imported from task.py); DEC-1..DEC-9 (imported)
- **receipts:**
  - guards: verify.sh not run at close: it runs on the closed tree next (CLAUDE.md: records first,
    then the gate); context-engine lint clean; the touched test modules 314 passed
  - read: zanzibar CLAUDE.md, HANDOFF.md, docs/README.md, docs/architecture/decision-log.md;
    context-engine CE-167 surveys
- **summary** (the owner digest):
  - context-engine adopted on branch ce-cutover (engine 309641b): kit, CLAUDE.md, context.toml;
    nothing pushed, merged or tagged
  - the task.py board is engine records in tasks/ (TK185 is TK-185; other series TK-186..TK-300;
    ASK-1..3 kept); old ids are aliases; conservation PASS
  - scripts/task.py retired from the gate (verify.sh 4g); it refuses an engine tree; handoff_lint
    reads the engine's records
  - docs/architecture/decision-log.md imported as DEC-1..DEC-9, one per section (conservation PASS),
    FROZEN in place; the old session ledger FROZEN
  - HANDOFF archived to docs/archive/HANDOFF.md; the new note is the engine's shape
  - scripts/gate_status.py: context.toml and docs/ledger/ are prose to the tiles' code scope
- **Still owed:**
  - the owner's call on merging ce-cutover into master
  - the owner's go to push (the full gate first, then a CI watcher); no tag
  - the charter and criteria with the owner (both still the kit's templates)
- **start head:** e0b7a1b2e6e5c76d5b6fab5ac4e0ea87d173120f
