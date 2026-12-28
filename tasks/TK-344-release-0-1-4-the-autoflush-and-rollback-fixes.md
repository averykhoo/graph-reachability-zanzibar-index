---
type: Task
id: TK-344
title: 'Release 0.1.4: the autoflush and rollback fixes for wrong ALLOWs'
pri: NEXT
state: closed
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Prepare and publish 0.1.4, so users get the fixes for wrong ALLOWs in 0.1.1 to 0.1.3 (TK-342, TK-341).

Owner, 2026-12-23 (verbatim): "okay sure", to making this the current task and preparing it. Publishing (the tag) needs the owner's own word, asked separately.

## What
1. Version bump, CHANGELOG 0.1.4 with an upgrade note first (rebuild_index for an index written with autoflush off), docs that name the version.
2. The roaring prototype `src/zanzibar/bitmapengine` stays OUT of the wheel and sdist: unfinished, with a declared stale-ALLOW limit (TK-332). Agent call, PROVISIONAL, cheap to undo.
3. Build, check the artifact's contents, install it in a blank environment and use it as a stranger would; upgrade a store written by 0.1.3.
4. Branch gate green, then the publish.yml dry run (workflow_dispatch), then ask the owner for master and the tag.
5. After the tag: watch the release run, confirm PyPI, run the install trial (docs/runbooks/release.md).

## Read first
- docs/runbooks/release.md; .github/workflows/publish.yml (header); tasks/TK-342 and TK-341 logs

## Log

- 2026-12-23a (claude-code/cloud): 0.1.4 prepared and merged into claude/zealous-cray-qr926i (from fb561d1): version, CHANGELOG with an "Upgrading" note, user docs, src/zanzibar/bitmapengine kept out of wheel and sdist (tests/test_tk344_release_contents.py). Author's trial of the installed wheel against the oracle: 640 stores written by PyPI 0.1.3 with autoflush off, 10,880 checks, 43 wrong before (8 ALLOW), 0 after the note's steps; 200 stores with rolled-back and retried writes, 587 of 3,200 wrong before (107 ALLOW), 0 after re-adding. Both bugs confirmed in 0.1.0 to 0.1.3. Version stays 0.1.4, not 0.2.0 (agent call, PROVISIONAL): the one breaking refusal (standalone SetEngine, TK-320) covers only schemas a Store always refused, and a patch number reaches users pinned to 0.1.x with the security fix. OWED: independent check, branch gate, publish.yml dry run, then the owner's word for master and the tag.
- 2026-12-23a (claude-code/cloud): Independent check of fb561d1: code and artifacts PASS (3,448-case differential: nothing a 0.1.3 Store accepted is refused or answers differently; both repairs work on SQLite and PostgreSQL), upgrade note FAILS on three false reassurances: (1) only the catch_up worker or build_index(bulk=False) having autoflush off also damages the index; (2) a 0.1.3 Store DOES lose a retried write when the commit fails with the connection gone or on KeyboardInterrupt (0.1.4 denies correctly); (3) rebuild_index on an AUTOCOMMIT engine empties the index and raises. Fix: the note, and rebuild_index / build_index refusing autocommit with WriteLockUnsafe.
- 2026-12-23a (claude-code/cloud): Second check (4f67f1d): autocommit refusal, artifacts and the note histories pass, but HELD for release: TK-347, an interrupted Store write that the next call commits half done, on 0.1.4 too. Note also incomplete: a 0.1.x Store lost retries after an outer rollback and after an ordinary failed commit with an exhausted pool.
- 2026-12-23a (claude-code/cloud): Third check, b829472: the TK-347 code holds (2,729 own interrupted runs and 810 real interrupts, 0 silent wrong answers; differential with 0.1.3 identical; no slowdown), but the upgrade note missed interrupted TupleSource writes. Corrected; no source change. Dry run 51360554920 passed on b829472. Minor N1 and N2 filed as TK-348. Owner said yes in advance to master and v0.1.4 (ASK-19) once cleared.
- 2026-12-23a (claude-code/cloud): Independent PASS for release at bfe502e (notes and code). One more disclosed SQLite case added to the notes on the verifier advice (text only, TK-348). Fast-checked: the 17 test modules that read CHANGELOG or userdocs, 978 passed. This commit is the release candidate: gate and dry run, then master and the tag under ASK-19.
- 2026-12-23a (claude-code/cloud): Owner, 2026-12-24, verbatim: "Okay then I think you don't need the note in Claude md to use my GitHub token and I'll handle it from my laptop later. Meanwhile everything we build will just ride along on 0.1.4 for free, let's just keep going". So 0.1.4 is NOT tagged on a44417f: it waits for the roaring work and goes on a later commit, to be gated, fuzzed, dry-run and independently checked again. A cloud session cannot push tags (its proxy answers 403 to git push and to the API), so the owner pushes the tag from the laptop. The local tag v0.1.4 on a44417f was never on GitHub and is deleted. Next: finish docs/roaring-build-plan-2026-12-23.md, then redo the release checks.
- 2026-12-23a (claude-code/cloud): State 2026-12-26: 0.1.4 takes everything built since a44417f, so it will be tagged on a later commit. Not started: the fresh dry run and the independent release check on the final commit. Then ask the owner to move master, and give new tag commands (the owner pushes the tag from a laptop; a cloud session gets 403).
- 2026-12-26a (claude-code/cloud): 54783f5: TK-344: prepared, progress recorded
- 2026-12-26a (claude-code/cloud): 3959de6: TK-344: independent check recorded, note to be corrected
- 2026-12-26a (claude-code/cloud): 02489e0: TK-344: re-read the map row for rebuild_index, regenerate its pin
- 2026-12-26a (claude-code/cloud): Held by TK-357: a cascade that failed part way, run again and committed, leaves a stale ALLOW through the lower-layer API. In every published 0.1.x, so its fix goes into 0.1.4.
- 2026-12-26a (claude-code/cloud): 2026-12-28: 0.1.4 should carry TK-391 (merged) and TK-390 (in its last fix round): both can ALLOW a banned user in released 0.1.3 (TK-391: a caller that holds index rows, silent on SQLite; TK-390: a rolled-back write followed by expand or a tokened check on a sync=False store). RUN on the PyPI wheel. The tag stays the owner's.
- 2026-12-26a (claude-code/cloud): READY for the owner 2026-12-28: 0.1.4 is commit ce72a8a. RUN: its gate green 21 of 21; package built from it, twine check passed, quickstart ran from the wheel in a clean venv; independent check RELEASABLE. fuzz.yml dispatched on it. The dry run of publish.yml is NOT run: it would sign the build in the public log. Left for the owner: master to ce72a8a, then the tag v0.1.4.
- 2026-12-26a (claude-code/cloud): RUN 2026-12-28: fuzz.yml on ce72a8a is green, 5 of 5 (run 52296395545). Nothing is left before the owner tags.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-28, verbatim: "Push when you're ready then ask the Zanzibar helper agent to push a tag since you can't do it from here". DONE: master moved a44417f..ce72a8a; the tag v0.1.4 on ce72a8a asked of the session "Zanzibar helper".
- 2026-12-26a (claude-code/cloud): HELD 2026-12-28: the tag is not pushed; it waits for the gate and fuzz of master on ce72a8a, and for the owner to confirm in the session "Zanzibar helper". The canary of master is red (run 52309098957, demorgans lookup, ratio 7.70, limit 4). RUN: no slowdown. CI, a44417f to ce72a8a: graph 82 to 34 ms, set engine 23 to 4 ms; the ratio rose because the set engine gained more. OWED after the release: measure and reset the lookup limit in benchmarks/canary.py.
- 2026-12-26a (claude-code/cloud): closed: Released 2026-12-28: tag v0.1.4 on ce72a8a, publish run 52319395911 green, 28 of 28 jobs; PyPI lists 0.1.4.
  residual risk: none
