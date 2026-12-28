FROZEN 2026-12-28. Evidence: the roaring engine (`BitmapStore`) on full Confluence and full Jira, a trial on a shared machine.

RUN at 2f5de5c, SQLite: `python -m benchmarks.full_scale_run --only 'confluence-50 bitmap'`, then `'jira bitmap'`, with
`--busy-cores 4 --busy-wait 60 -- --idle-wait 0`. Both cells ended with exit 0. Other programs ran beside them: rough times.

- Referee (`benchmarks.oracle_referee`), exit 0: 32,065 answers right, 0 wrong ALLOW, 0 wrong DENY, 217 not refereed.
- Every action in `table.txt`, every record in `bitmap.jsonl.gz`.
- One person into a group, and a big group onto a space or project: about 10 ms (the graph index: TK-383).
- "What can X see" with every name, on Jira: 7 to 12 s, asked once each; as a bitmap 0.03 s.
