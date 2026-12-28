# The set engine on full Jira and full Confluence (2026-12-28)

**FROZEN** 2026-12-28 (session 2026-12-26a). RUN at `164a6da`, SQLite, one process at a time, on a machine shared with other agents (load 2 to 4): times are upper bounds. Script `setfull.py`, output `output.txt`; every asked answer compared with `tests/oracle.py` over the stored tuples, and a planted false answer was caught.

| | Confluence, 600,800 pages | Jira, 1,000,000 issues |
|---|---|---|
| open (loads every tuple) | 78 and 98 s | 75 and 76 s |
| peak memory of the process | 10.1 GB | 9.5 GB |
| check, median / max | 0.23 / 0.4 ms | 0.09 / 0.3 ms |
| "what can X see", `can_view` only, as numbers (`lookup_bitmap`) | 0.1 s for 20,700 to 25,700 pages | 4.7 to 6.7 s for 901,000 to 917,000 issues |
| the same through `lookup` with names (no filter: every type and relation) | 4.4 to 10.7 s | 8.7 to 14.7 s |
| "who can see Y", with names, median / max | 19 / 36 ms | 5 / 120 ms |
| answers checked, allowed / refused, wrong | 268 / 2,133, 0 | 1,974 / 347, 0 |

5 people and 40 pages; 4 people and 40 issues. Not done: writes, group subjects, memory per action, PostgreSQL, an idle machine. The questions were not compared with the other two engines, only with the oracle.
