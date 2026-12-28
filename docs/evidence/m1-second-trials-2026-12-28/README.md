FROZEN 2026-12-28. Evidence: three lighter full-size cells, a trial on a shared machine.

RUN at 2f5de5c, SQLite, `benchmarks.full_scale_run` with `--busy-cores 4 --busy-wait 60 -- --idle-wait 0`, one cell at a
time: `team bitmap` (the team-shaped Jira tenant), `confluence-5 bitmap`, `team graph`. All ended with exit 0. Rough times.

- Referee, exit 0: 49,589 answers right, 0 wrong ALLOW, 0 wrong DENY, 360 not refereed.
- Every action in `second-table.txt`, every record in `second.jsonl.gz`.
- The graph index on the team tenant: one person into a small group about 1 s; a big group onto a project 100 s, asked
  once (TK-383, before its fix); the writes process peaked at 2.1 GB, the reads at 2.3 GB.
