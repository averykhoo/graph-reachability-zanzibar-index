# Second round, for sections 13 and 14 of docs/tk350-full-size-plan-2026-12-25.md

FROZEN 2026-12-25 (session 2026-12-23a): raw output after the independent check's findings were fixed, on branch `wt/scale`. Same names as the folder above.

- `J-*`, `C-*`: full size with ids from the sequence and `zanzibar_reach_where`. `J2-*`, `C2-*`: built and asked again after the rule for dense answers was fixed (section 14, "Found while fixing"):
  **read lookup costs from J2 and C2**; C shows the defect (408 ms where C2 has 68). `J2-ask.log` ran on a busier machine than `J-ask.log`.
- `j02`, `j1`, `c1`: Jira at f=0.02 and 0.1, Confluence at f=0.1.
- `campaigns-sqlite.log`, `campaigns-pg.log`: the comparisons with the shipped index and the oracle, one line per family; `runs cut` counts only stores whose small types' run was split as well.
- `sab.log`: the breaks. **Its line "numbers from 1" says green: the check put the unbroken function back first.** `sab-numbers.log` is that break after the repair, on both databases; `n-sab.log` is the whole list again, all red.
- `pg-numbers.log`, `n-numbers.log`: a second store, a rebuild, two builders beside a writer. `pg-race.log`: the store lock.
- `real.log`: real writes with one statement per cleared bit; `real2.log`: with them batched, the figures of section 13.
- `checks-j2.log`, `checks-c2.log`: a check on today's rows and on the sets in one PostgreSQL store. A first run of these two was lost to a clash with another run on the same database.
- `q*.sh`: how the runs were chained; they carry scratch paths of the machine.

> Added 2026-12-25: `real.log` and `real2.log` hold every write in BOTH settings, `"full_page_writes": "on"` and `"off"`. Section 13 first gave only OFF. ON (PostgreSQL's default) has 6 writes of 10
> over 3 times today's log bytes, OFF has 2. The third round, with the group lookup's raw log and the upgrade from published stores, is in `../third/`.
