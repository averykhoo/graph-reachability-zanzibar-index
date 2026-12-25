# Third round, for section 15 of docs/tk350-full-size-plan-2026-12-25.md

FROZEN 2026-12-25 (session 2026-12-23a): raw output of the corrections after the recheck, on branch `wt/scale`. Same names as the folders above; `PG` stands for the server's address.

- `upgrade.log`: `closure_sets_check upgrade` on databases made by the published wheels 0.1.3, 0.1.0 and 0.1.2 (PyPI, `pip install --no-deps --target old...`), SQLite and PostgreSQL; `-` is the same with this checkout's own tables.
- `sab.log`: all 19 breaks and the store lock; the four new ones are about the residue index. `regress.log`: the other checks after the change.
- `cost.py`, `cost.log`: how long the index statement takes on 3,000,000 made-up residues, nobody else on the server.
- `group.log`: what the members of a group can see, 1,000 and 2,000 issues: the 8,026 and 16,026 checks of section 14, run again because no raw log had been kept.
- `fpw.sh`, `fpw.log`: Jira at f=0.1 on PostgreSQL, 200 new issues and a group join, with full page writes on and off. The OFF run came second, on the store the ON run had written to. The size of `out` grows only there, as pages fill.
- `recheck-star.py`, `recheck-star-*.log`: written and run by the agent that rechecked: lookups with and without the residue index at f=0.1 (`c1` Confluence, `j1` Jira, both SQLite; `j1pg` Jira on PostgreSQL).
