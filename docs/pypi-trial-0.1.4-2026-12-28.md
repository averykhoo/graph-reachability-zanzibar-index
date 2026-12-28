# Fresh-user PyPI install trial of zanzibar-index 0.1.4 -- 2026-12-28

> **ACTIVE-PLAN** (`docs/README.md` sec 3). The post-release install check of 0.1.4 (tag `v0.1.4` on
> `ce72a8a`; publish run 52319395911 green). FROZEN once the row filed from it (`TK-410`) closes.
> Corrections go at the top, dated. The repros cited as `probes/` are in
> [`evidence/pypi-trial-0.1.4-2026-12-28/`](evidence/pypi-trial-0.1.4-2026-12-28/) (`build.py`,
> `skip_rebuild.py`, `c2.py`, `c3.py`, `bad.py`); the other probes were not kept.
> C1 (page text) and C3 (message text) were also READ in the source by the coordinator; C2 was not re-run.

**Verdict: 0 BROKEN, 3 new CONFUSING / DOC GAP (plus 1 repeat from the 0.1.2 trial).** No crash and
no wrong permission answer seen. The smoke script passed and the upgrade note worked as written.

## Setup

- Blank conda env `zanzibar-index-pypi-trial`, Python 3.13.18; `pip install zanzibar-index==0.1.4` only.
- pip pulled: SQLAlchemy 2.1.10, annotated-types 0.9.0, pydantic 2.14.4, pydantic-core 2.50.5,
  pyroaring 1.2.0, sqlmodel 0.0.53, typing-extensions 4.16.0, typing-inspection 0.4.5.
- `zanzibar.__file__` in the env's site-packages; `__version__` 0.1.4. Run with `python -I` from a
  temp dir, `PYTHONPATH` unset. Nothing was read from the repo's `src/`.
- `installed_smoke.py` (as of tag `v0.1.4`) `--version 0.1.4`: exit 0, 116 passed, 0 failed, 66.2 s.

## CONFUSING / DOC GAP

**C1. Nothing outside the release notes says an upgrade needs an index rebuild.** This release is
announced as a security fix that requires one.
- The PyPI page text never mentions it. Its only upgrade link is "upgrade from 0.0.x".
- A user who just upgrades gets `TablesNotCreated`, whose whole advice is "run
  SQLModel.metadata.create_all(engine) once ... before opening a Store". Doing only that opens the
  `Store` on the old 0.1.3 index, with no rebuild and no warning.
- Repro: `probes/skip_rebuild.py` on a store written by 0.1.3 (made by `probes/build.py`). Output:
  `opened without rebuild_index; check -> False`.
- The fixture was not one of the damaged ones, so no wrong answer was shown; only that nothing
  stops or reminds the user.

**C2. `BitmapStore.lookup_reverse` markers have a different shape from `Store`'s.**
- `Store`: `{('user', '...', 'any')}`. `BitmapStore`: `{('user', '...')}`.
- The `BitmapStore` docs say it "writes, checks and looks up with `Store`'s calls". Code written for
  `Store` that tests `('user','...','any') in r.markers` silently gets `False` (reads as "not granted
  to every user"). `ExpandResult`'s docstring documents the two shapes for `Store`;
  `BitmapStore.lookup_reverse`'s does not.
- Repro: `probes/c2.py`.

**C3. The missing-tables message gives the wrong import for `BitmapStore`'s tables.**
- It names the four `zanzibar_bm_*` tables, then says to run `create_all` "after importing
  zanzibar.store". The tables register only on `import zanzibar.store.bitmap`, so a script that
  follows the message gets the same error again.
- Repro: `probes/c3.py`. The module docstring and the CHANGELOG give the right import.

**Repeat (0.1.2 C1, already triaged):** `add_tuple("user:a", None, "doc:1")` raises
`AdmissionRejected`, while `check` with the same arguments raises `TypeError` (`probes/bad.py`).

## The upgrade note: it works

Store built with 0.1.3 in one SQLite file: `my-app` (200 operations), `other` (80), and `lagging`
(`sync=False`, 54 log rows not applied). Upgraded in the same env and ran the note's snippet verbatim
(`DATABASE_URL` defined above it), then `rebuild_index` for the other two store ids.
- The `source_store_id` column of `zanzibar_index_cursor` holds the ids, as the note says.
- The error before `create_all` lists exactly the eight tables the note names.
- `my-app` and `other`: 174 recorded answers each, identical before and after.
- `lagging`: 11 differences, expected (the "before" index had applied nothing). All 144 check cells
  of every store then agreed with the set engine.
- A `Store` held open across a rebuild, then `refresh()`, read and wrote normally.
- The note was clear. Its weakness is reaching it (C1).

## WORKS

- Clean install; correct version and location.
- Quickstart verbatim: True, False, False, True, on two runs; the warning it emits is explained on
  the page.
- First hour: direct, userset, TTU chain, `but not`, `and`, `user:*`, six-part form, `check_many`,
  `lookup` with filters, `lookup_reverse`, `expand`, duplicate add, remove with `at_least`, reopen.
- `SchemaMismatch`, `StoreNotFound`, `StaleLookupIds`, `TablesNotCreated` say what to do.
- Bad input: malformed strings, typos ("did you mean"), wrong types, bad tokens, tuple cycles and six
  bad schemas are refused clearly; a refused write changes nothing.
- A result key fed back to `check` as is now raises and shows the right call (0.1.2 C5 fixed).
  `object_wildcard_shapes` as a list of lists is now accepted (0.1.2 C4).
- Options: `sync=False` with `at_least`, `catch_up`, `lag`; `ops=PySets`; `paranoia` argument and env
  var; `ZANZIBAR_STRICT_SCOPE`; `ZANZIBAR_MAX_CLOSURE_FANOUT` (refusal leaves the store usable);
  object wildcards; autocommit refused with a remedy.
- Bitmaps: `lookup_bitmap` with `join_allowed`, own ids with `BitmapIds`, and the wrong-clause
  refusal; `BitmapStore` check, lookups, expand, paging, `verify`, `rebuild`, reopen, a `Store` beside.
- Random agreement run (`probes/agree.py`, 9 seeds of 45 operations): `Store`, `BitmapStore` and set
  engine agreed on checks; both stores' lookups, reverse lookups and `expand` agreed with check.
  0 differences (after correcting the probe for C2's marker shape).
- Every `averykhoo.github.io` link on the PyPI page returned 200.

## Not tested

PostgreSQL; Python other than 3.13.18; concurrency beyond the smoke script; OpenFGA JSON models;
`build_index` / `adopt`; the change outbox and `SnapshotRequired`; upgrading with
`index_store_id != source_store_id`; repair of an index actually damaged by a 0.1.0-0.1.3 bug (none
reproduced); performance; docs-site pages other than release notes and two-backends.
