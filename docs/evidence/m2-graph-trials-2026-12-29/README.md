# Second full-size trials of the graph index: Jira and Confluence 5%, 2026-12-29

> FROZEN as of 2026-12-29. Trial runs on a shared machine (other agents built PostgreSQL stores beside them): times are
> rough. The final, idle-machine numbers are TK-375's. Commit 6d7be7f (TK-400, TK-401, TK-402 in), sets, SQLite, seed
> 20261206, `--wide-call-cap 7200`. Follows `docs/evidence/m2-graph-trials-2026-12-28/`, where the wide writes were cut.

Files: `records.jsonl.gz`, `verdict.jsonl.gz` (the referee's answers), `tables.txt` (`--mode report-full`).

**Referee** (`benchmarks/oracle_referee.py`, both cells together): 27,699 right, 0 wrong ALLOW, 0 wrong DENY, 614 not
refereed. Exit 2 for one gap: Jira's file size after VACUUM was not measured, because the free disk was under the
10,000 MB floor. The answers after the single slow writes were not read back, so those writes are timed, not refereed.

| p50 | Jira, 1,000,000 issues | Confluence, 600,800 pages, 5% restricted |
|---|---|---|
| check, allowed / refused | 0.38 / 0.38 ms (7.7 before TK-400) | 0.36 / 0.33 ms (9.2 before) |
| who can see one thing, ids | 1.2 to 5.3 ms | 1.1 to 5.0 ms |
| what one person can see, bitmap | 3.3 to 3.5 s | 0.66 to 1.43 s |
| what one person can see, names | 4.3 to 4.7 s | 0.38 to 0.75 s |
| what one group can see | 13 to 40 ms | 21 to 37 ms |
| one new issue or page, in / out | 340 / 456 ms | 141 / 125 ms |
| a person into a 16-member group, in / out (once) | 33.1 / 33.6 s | 26.0 / 30.4 s |
| a group of 278 gets a project (85,344 tickets) or a space, in / out (once) | 4,190 / 6,160 s | 1,157 / 1,272 s |
| the same, extra memory | 677 / at most 694 MB | 77 / 111 MB |
| a page with many pages under it is restricted, in / out (once) | - | 200 / 268 s |
| store open: time, held, peak | 68 to 73 s, 4.49 GB, 4.77 GB | 60 s, 4.08 GB, 4.42 GB |

**Disk.** The database grew from 4.8 to 15.8 GB on Jira and from 1.9 to 4.3 GB on Confluence. The change log
(`zanzibar_delta_outbox_v2`, one row a pair) is 11.0 GB and 2.4 GB of that, so it is nearly all of the growth.
Nothing removes it but `prune_outbox`.

**Not explained.** Taking the project away sends 917,988 statements against 361,671 for giving it; undoing the page
restriction 207,209 against 24,393.
