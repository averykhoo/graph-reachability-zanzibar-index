FROZEN 2026-12-28. Evidence: the set engine on all four full-size datasets, a trial on a shared machine.

RUN at 2f5de5c, SQLite, `benchmarks.full_scale_run` with `--busy-cores 4 --busy-wait 60 --need-free-mb 12500 --
--idle-wait 0`, one cell at a time: `confluence-50 set`, `jira set`, `team set`, `confluence-5 set`. All ended with
exit 0. Other work ran beside it, so the times are rough: this is not the final benchmark.

- Referee, exit 0: 66,726 answers right, 0 wrong ALLOW, 0 wrong DENY, 400 not refereed (`expand`: only a digest is kept).
- `set-table.txt` is the whole report, `set.jsonl.gz` every record.

| p50 | Jira, 1,000,000 issues | Jira team, 240,397 | Confluence, 5% restricted | Confluence, 50% restricted |
|---|---|---|---|---|
| check (allowed / refused) | 0.13 / 0.24 ms | 0.15 / 0.13 ms | 0.27 / 0.30 ms | 0.15 / 0.30 ms |
| who can see Y | 5 to 7 ms | 3.5 to 6 ms | 11 to 24 ms | 6.5 to 8 ms |
| what can X see, bitmap | 4.8 to 5.1 s (once each) | 11 to 50 ms | 0.49 to 0.96 s | 0.10 to 0.20 s |
| what can X see, names, `lookup` | 7.7 to 11.1 s (once each) | 30 to 186 ms | 8.4 to 8.7 s (once each) | 4.7 to 5.8 s (once each) |
| add / remove a person in a small group | 10 / 10 ms | 5 / 6 ms | 14 / 15 ms | 11 / 11 ms |
| add / remove a big group on a project or space | 10 / 10 ms | 6 / 6 ms | 15 / 20 ms | 12 / 13 ms |
| add / remove a new issue or page | 30 / 31 ms | 15 / 16 ms | 87 / 87 ms | 66 / 67 ms |
| memory held once open | 4.8 GB | 1.2 GB | 4.4 GB | 4.4 GB |
| peak while opening | 9.7 GB | 2.3 GB | 10.4 GB | 10.3 GB |
| opening | 100 to 118 s | 26 to 30 s | 129 to 138 s | 92 to 107 s |

One write needs under 1 MB above what is held; a names lookup needs up to about 450 MB. The first lookup after opening
builds a view, once per process: 12 s (Jira), 1.3 s (team), 10 s and 7 s (Confluence).
