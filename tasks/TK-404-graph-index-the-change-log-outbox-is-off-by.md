---
type: Task
id: TK-404
title: 'Graph index: the change log (outbox) is off by default, the cascade hears from memory'
brief: Only after TK-403, which is checked against the log rows
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-29
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Graph index: the change log (outbox) becomes a setting, off by default (owner, 2026-12-29, see the decision record of that day).

After TK-403, which is built and checked with the log on. The cascade of derived relations then gets its changes from memory instead of from the table, and no row is written unless the store asks for it.

## Traps

- A change the cascade does not hear is a stale ALLOW on a `but not` operand, and nothing heals it later.
- The invariant checkers and the paranoia guard read the outbox: with it off they must check another way or say they did not, never pass empty.
- A reader that follows the log of a store that had it off must be refused (take a new copy), never be given an empty list.
- A pair can flip more than once in one write; a deleted node's id can be used again inside the write.

## Read first

- docs/tk403-outbox-format-opinion-2026-12-29.md; docs/r6-triple-plan-2026-12-22.md (TK-238 overlaps)

## Log

- 2026-12-26a (claude-code/cloud): Measured: the outbox took 11.0 GB on full Jira (one wide grant in and out) and 2.4 GB on Confluence 5%.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-29 (verbatim): "How would a caller follow the log if there's no log? Won't it just get a 404? I don't think we need to keep an endpoint just to return an error". This replaces the trap "a reader that follows the log of a store that had it off must be refused": build NO new check, error or function for it. Agent design call (PROVISIONAL): an installation that never turns the log on does not get the table, so reading it fails by itself with a missing table. Only a log that was on and is switched off (or on again) needs care, since the old rows still sit there and a follower would see "no changes": write the snapshot marker row that already exists (graphindex/outbox.py::write_snapshot_marker), which the readers already refuse with SnapshotRequired.
- 2026-12-26a (claude-code/cloud): Plan: docs/tk404-change-log-off-plan-2026-12-30.md. Its provisional calls are accepted (coordinator). Found by the plan (READ): WildcardIndex._position uses the newest outbox id to notice a commit between the statements of a lookup, so with the log off a bare WildcardIndex could give a torn, stale answer; step 2 replaces it before the default changes. After on then off, a follower is told once to take a fresh copy and then reads empty lists: accepted and to be documented, per the owner ruling that no new check is built. Step 1 (cascade hears from memory, log still written) replaces step 4 of the TK-403 design. Next action: builder for step 1 on top of wt/tk403s12.
- 2026-12-26a (claude-code/cloud): Step 1 LANDED (2026-12-30): the cascade hears its changes from memory (graphindex/unheard.py), the log is still written. Two builder rounds, two independent verifier rounds; evidence docs/evidence/tk404-step-1-2026-12-30/. A change from another transaction, another session or a raw connection savepoint is no longer heard (CHANGELOG). TK-407 filed for an older gap. Next: step 2 of docs/tk404-change-log-off-plan-2026-12-30.md, change_seq in place of the newest log id in WildcardIndex._position.
- 2026-12-26a (claude-code/cloud): Step 2 landed (d7dbb7a, a223ec9): the store row has change_seq, stepped by the statement that takes the store lock; lookups compare it and no longer read the log. Verified by a second agent; evidence docs/evidence/tk404-step-2-2026-12-30/. NEXT: step 3, the setting, default off (plan section 3 and 3.5).
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-30: the log is removed entirely, not a setting (DEC-50 replaces DEC-49). Step 3 is now the removal, on wt/tk404s3; its on/off build (e6d46cf, verified: no wrong answer, one weaker self-check) is not merged. NEXT: removal, second agent verifies, then step 5 (time the wide writes).
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-30: "if you've already built the optional log, make a commit and write that it's here before you remove it completely so we have a commit to go to if we want to put it back in the future, and write the commit Sha into the task comment". It is commit 5afef35aa1289632f3912c15a8f9e8d162a190bd (off by default, switched per store with set_change_log; its message says what was tested). It is in this branch's history through a merge that did not take its code. To put the log back, start from that commit: git show 5afef35aa1.
- 2026-12-26a (claude-code/cloud): Step 3 LANDED (2026-12-31): the change log is gone (DEC-50). The cascade works from the changes held in memory (graphindex/unheard.py), the full self-check is check_changes_reported. Two builder rounds, two rounds by an independent verifier: no wrong answer, one shape of a missed fault found and closed. Evidence docs/evidence/tk404-step-3-2026-12-31/. TK-408 filed for an older false refusal. NEXT: step 5, time the wide writes on an idle machine with the TK-403 prototype on this code (Jira 0.05 and 0.2, Confluence), then decide the set write.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-31: tests and tasks that depend on the log go too, after a check with fable. Tasks done (TK-233, TK-234, TK-335, TK-340 closed). NEXT, after the timings of step 5: the test part (test_tk79_changes_replica cut to its fourth test, test_changes_stream and TestReportedChanges trimmed), docs/perf-next-round.md and bulk-merge-design.md, freeze the four log plans.
- 2026-12-26a (claude-code/cloud): Step 5 done: the wide writes measured without the log, evidence docs/evidence/tk404-step-5-2026-12-31/README.md (first-hand at scale 0.05 and 0.2; full size is REASONED from two points, uncertain by up to 2 times). Jira 0.2 grant 792 to 535 s, removal 904 to 656 s; file growth is megabytes instead of gigabytes. NEXT: remove the tests that only served a follower of the log (list in this log below), then close.
  Tests to go: test_tk79_changes_replica.py except the subject-GC case (rewrite it, it is the only fixture of the third late-GC site), 4 of 5 in test_graphindex.py::TestReportedChanges, the order test of test_tk370_pair_writes.py; test_changes_stream.py::test_the_changes_of_a_write_are_its_flips compares as a set.
- 2026-12-26a (claude-code/cloud): Test cleanup is being built on branch wt/tk404end.
- 2026-12-26a (claude-code/cloud): Last part LANDED: 13 tests and the docs that only served a follower of the log are gone (194cc52), one of them rewritten as tests/test_tk79_subject_gc_strip_arm.py because no other test covers that site. overlay.PAIRS_IN_MEMORY is 200,000 (7cdb460): measured in docs/evidence/tk404-step-5-2026-12-31/README.md section 3, 8 to 31 percent faster on wide writes for up to 0.3 GB more; not measured at full size. An independent verifier broke the reporting of changes in 20 ways, each still turns a test red; states equal at bounds 5,000, 50,000 and 200,000. It also found that the 0.1.4 release notes had been changed; restored in 8d2e4f7. The order of the changes of one history is no longer pinned.
- 2026-12-26a (claude-code/cloud): closed: The change log is removed (DEC-50), its tests and docs too; the cascade works from changes in memory.
  residual risk: RISK-50
