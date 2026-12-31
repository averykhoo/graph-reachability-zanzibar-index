# Published 0.1.3 and 0.1.4 against the current graph index (TK-372, step S11)

FROZEN 2026-12-31. A record of one run; the plan is
`docs/tk372-cut-over-plan-2026-12-27.md`, step S11. The raw logs are `logs/`.

> **Added 2026-12-31, after an independent check (`verifier/report.md`):** all results held on its own re-runs.
>
> - When these logs were made, the script did not compare the stored tuples with the ones it had written, so a tuple
>   lost during a write went unseen until step 4. The checker compared the counts in all four logs by hand: none
>   was lost. `worker.py::write` now compares them and stops (seen to stop on two planted losses); both releases were
>   run again on SQLite with it (`logs/rerun-*.out`).
> - The checker also ran `sync=False` stores with `catch_up`, `expand` and `check_many` through upgrade and way back
>   (`verifier/xw.py`): all equal to the oracle.
> - Some relations of the Jira and Confluence schemas never answer ALLOW on this data, so only their DENY is
>   compared: 10 in Jira (`project.role_users`, `project.browse_to_assignee` and `ticket.assignee_browse` among
>   them), 3 in Confluence (`page.owner`, `blogpost.restricted_editor`, `space.perm_delete_restrictions`).
>   `folder:*` is never asked about as an object.

## What ran

- Old side: `zanzibar-index==0.1.3` and `==0.1.4`, installed from PyPI, one virtual environment
  each. New side: this branch's `src/`. Every worker process prints the version and file it
  imported and stops if it is the wrong one. **The current code still calls itself `0.1.4`**:
  only the path tells it from the release.
- Python 3.13, SQLite, PostgreSQL 16 on the same machine.

Re-run, from anywhere (databases whose names start with `s11_` are made and dropped):

```bash
python3 -m venv /tmp/v013 && /tmp/v013/bin/pip install zanzibar-index==0.1.3 psycopg2-binary pyroaring
python3 -m venv /tmp/v014 && /tmp/v014/bin/pip install zanzibar-index==0.1.4 psycopg2-binary pyroaring
bash run_all.sh REPO /tmp/v013/bin/python /tmp/v014/bin/python REPO_PYTHON WORKDIR LOGDIR \
    postgresql+psycopg2://postgres@127.0.0.1:5432
```

One release on one database: `run.py` (its docstring). Exit status 0 only when every line that
starts `ok` or `FAIL` is `ok`.

## The stores

`worlds.py`: a plain one, nested groups with `from`, one with `and` / `but not` and `user:*`, one
with `user:*`, `employee:*`, `group:*#member` and an object wildcard, the Jira schema of
`tests/fga_schemas/jira.fga`, a small Confluence-shaped one, and (0.1.4 only) the real
`confluence.fga`. **0.1.3 refuses `confluence.fga`** (`CyclicDerivedDependency`, shown in its
logs), so for 0.1.3 Confluence is the shaped one only. Writes are seeded random adds and removes.
There is a second index of the plain store under its own id (`plain-alt`), a store first made
after the upgrade (`late-new`) and one first made after going back (`late-old`).

## What is compared

For every subject and every declared relation on every name (plus one unknown name of each
type): `check`, `lookup` and `lookup_reverse`, each against `tests/oracle.py` over the tuples
stored at that moment. Twice: from the graph index itself (`WildcardIndex`, no fallback) and from
`Store`. Old and new right after the upgrade are also compared string for string.

The upgrade is the Unreleased "Upgrading" of `CHANGELOG.md` (`create_all`, `build_index` per
store, `index_store_id` for the second index); going back is its "Going back" (`rebuild_index`
with the old release, `build_index` for `late-new`); upgrading again is `rebuild_index`
(`build_index` for `late-old`). The tables are dropped with SQLAlchemy's `drop_all` over the
`_v2` tables: the documentation has no statement for that.

## Results (measured)

Every expectation held in all the four runs (`logs/`). By step of the log:

- `G0`, `G1`: no answer differs from the oracle, old release and current code after the upgrade,
  and their grids are identical. No published bug showed, so there was none to set apart.
- `4`: nodes, pairs with both counts, residues and mapped names of the upgraded index equal those
  of a new database with the same tuples, written one by one and built in bulk; the library's
  audit is clean. Not compared: node ids, ordinals, residue `version`.
- `G2` to `G7`: each side agrees with the oracle after its own writes and after the documented
  catch-up, also after the new tables are dropped.
- Rows: the tuple, log and schema tables are unchanged row for row by the upgrade, the current
  code's reads and rebuild, and the drop. Writes only append to the log and leave surviving tuple
  rows as they were. The old release's index tables are unchanged by everything the current code
  did.

## Sabotage (measured)

The literal output is in the logs under `5a`, `5b` and `2`. From `logs/0.1.3-sqlite.out`:

- The old release without its catch-up (`5a`): the graph index differs from the oracle, some of
  it ALLOW. **0.1.3's `Store` serves those answers. 0.1.4's `Store` does not**: it sees its cursor
  behind the log, answers `check` from the set engine and refuses lookups (`LookupNotFresh`);
  only its index is stale.
- The second index not rebuilt under its own id (`2`): it stays stale. The documentation did not
  say this; a sentence was added to "Going back".
- One pair taken out of all four pair tables, and one `reach_in` row deleted: the grid, the audit
  and the state comparison see it.
- One log row altered: the row comparison names `zanzibar_tuple_log`.

## Not covered

`BitmapStore` and its tables (so also "rebuild a bitmap view"); `sync=False` stores and
`catch_up`; both versions running at once; `expand`, `check_many`, filtered and bitmap lookups;
paranoia levels other than the default; 0.0.x; MySQL; a large store; Alembic.
