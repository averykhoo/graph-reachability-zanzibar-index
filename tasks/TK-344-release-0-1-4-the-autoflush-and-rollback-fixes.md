---
type: Task
id: TK-344
title: 'Release 0.1.4: the autoflush and rollback fixes for wrong ALLOWs'
pri: NOW
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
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
