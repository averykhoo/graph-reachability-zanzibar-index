---
type: Task
id: TK-410
title: '0.1.4 install trial: an upgrade needs a rebuild and nothing outside the release notes says so'
brief: PyPI page and TablesNotCreated must mention the rebuild; two bitmap doc gaps
pri: LATER
state: open
deps: []
source: session 2026-12-28a
created: 2026-12-28
moved: 2026-12-28a
updated: 2026-12-28a
---

The 0.1.4 install trial found nothing BROKEN and three doc gaps. Details and repros: docs/pypi-trial-0.1.4-2026-12-28.md.

1. C1 (most important: 0.1.4 is a security fix that needs an index rebuild). PYPI_README.md never says so; its only upgrade link is for 0.0.x. The `TablesNotCreated` message tells an upgrading user only to run `create_all`, after which `Store` opens on the old index with no rebuild and no warning.
2. C2. `BitmapStore.lookup_reverse` markers are pairs, `Store`'s are triples; undocumented, and a `Store`-shaped test silently gives False.
3. C3. `TablesNotCreated` for the `zanzibar_bm_*` tables says to import `zanzibar.store`; it takes `zanzibar.store.bitmap`.

Done when: the PyPI page and the message mention the rebuild, C2 is documented or the shapes agree, and C3 names the right import, each with a test.

## Traps

- none yet

## Read first

- docs/pypi-trial-0.1.4-2026-12-28.md; src/zanzibar/store/schema_io.py::TablesNotCreated; PYPI_README.md

## Log
