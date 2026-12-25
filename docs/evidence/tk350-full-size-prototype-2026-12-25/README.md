# Evidence for section 13 of docs/tk350-full-size-plan-2026-12-25.md

FROZEN 2026-12-25 (session 2026-12-23a), the FIRST version; the figures now in section 13 are from `second/`. Raw output of the prototype `benchmarks/closure_*.py` on branch `wt/scale`. One JSON object per line unless said.
Names: `J`, `C`, `T` = Jira open, Confluence open, Jira team tenant at full size; `j1`, `c1` = Jira and Confluence at f=0.1; `pg` = PostgreSQL 16, otherwise SQLite.

- `*-facts.log`, `*-build.log`, `*-ask.log`: generate the facts, build, ask. Most progress lines were cut from the build logs. `ask01b.log`: f=0.1 on SQLite, Jira then Confluence.
- `*-issue.log`: new issues added and removed, compared with the roaring engine. **`apply_log` in `j1-pg-issue.log` and `log` in `j1-pg-growth.log` are too low**: they were read from a
  position that lags inside a transaction. This was fixed before the `J-pg-*` runs. `real.log` reads it after the commit and was right all along.
- `J-pg-growth.log`, `j1-pg-growth.log`: 200 new issues with autovacuum off. `J-pg-join.log`: one person gains all a group reaches.
- `real.log`: shipped writes through the Store, their net change replayed on today's rows and on the sets. `real-small-open-tx.log`: a smaller one, with an unrelated transaction held open on the server.
- `rebuild.log`: two builds one fact apart; the difference applied to the first must equal the second.
- `camp.log`, `camp2.log` (SQLite), `camp-pg.log` (PostgreSQL): the comparisons with the shipped index and the oracle, one line per family. In `camp.log` "ERROR DoublyBridgedShapeError" is a schema the compiler refuses.
- `sabotage.log`: the deliberate breaks. **Its lines "nothing broken" and "neighbouring chunk" are not results**: that check crashed for want of a table. Both were run again after the fix, in `edge.log`.
- `race.log`: two writers, with and without the store lock.
- `checks.log`: the cost of a check on today's rows and on the sets, same shipped code.
- `digest.py`, `full.sh`, `q7.sh`, `pg.sh`, `py.sh`: how the runs were chained; they carry scratch paths of the machine.
- Two builds of the same facts can differ by a few rows (5,965,379 and 5,965,372 here): small groups of nodes are numbered in hash order. The pairs are equal.
