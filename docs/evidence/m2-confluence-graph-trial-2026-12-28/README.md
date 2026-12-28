FROZEN 2026-12-28. Evidence: the first full-size graph cell on Confluence, a trial on a shared machine.

RUN at 0d6e78d: `python -m benchmarks.full_scale_run --out rehearsal.jsonl --only 'confluence-50 graph' --keep-db
--busy-cores 4 --busy-wait 60` (600,800 pages, half restricted, 1,000 people, SQLite, set form). Records up to
11:54 UTC in `rehearsal.jsonl.gz`. Agents ran tests beside it: times are rough, not results.

- Open the store: 86.9 s, 10.3 GB peak, 4.4 GB after.
- One new page (6 tuples), 200 times: in 0.20 s, out 0.18 s (median).
- One person into group g56 (16 members), once: in 798 s, out 910 s.
- A big group gets a space: killed by the kernel for memory, the process at 11.7 GB. Not finished.

What follows: TK-383, `docs/tk383-group-joins-2026-12-28.md`.
