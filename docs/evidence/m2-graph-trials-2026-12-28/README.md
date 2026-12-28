# Full-size trials of the graph index, 2026-12-28

> FROZEN as of 2026-12-28. Trial runs on a shared machine: times are upper bounds. The final, idle-machine numbers are
> TK-375's. Commit 8c0d97a (reachability stored as sets, with TK-383's group changes in blocks), SQLite, seed 20261206.

> **Corrected 2026-12-28 (TK-402).** Jira and Confluence 5% were NOT stopped by the memory of the write. The write was
> still running at the 900 s cap of one call and was cut; the tool then opened a second store while the first was held,
> and the two passed 13,000 MB. Reproduced at a small scale. What is true: that write takes over 900 s in both.
> See `docs/tk402-tk403-wide-write-memory-and-time-2026-12-28.md`.

## Confluence, 50% restricted

**Confluence, 600,800 pages, 1,000 people, 50% of pages restricted** (`confluence-50.jsonl.gz`,
`confluence-50-table.txt`). Exit 0 after 4,466 s.

- **Referee** (`benchmarks/oracle_referee.py`, run apart on the first 431 records): 14,719 right, 0 wrong, 307 not
  refereed. The writes below that took over 2 s were made once, and their answers were not read back in this run.
- Reads, p50: check 9.3 ms; who can see a page 10 to 18 ms; what a person can see 129 to 253 ms as names.
- Writes, p50: a new page 207 ms in, 191 ms out.
- Made once: a person into a 16-member group 15.1 s, out 21.5 s (55 MB extra); a page with 31,997 pages under it
  restricted 22.1 s, undone 22.9 s (40 MB); a group of 278 given a space of 91,687 pages 398 s, taken away 359 s
  (3,569,381 pairs, 149,491 / 135,565 statements, 77 / 79 MB).
- Build 569 s at a peak of 633 MB. A store open: 4.4 GB held, 10.3 GB peak, about 109 to 125 s.
- **TK-383's kill rules hold:** the join is under 30 s of CPU, and the space write is under 1 GB extra (before, it ran
  out of memory).
- The 9.3 ms of a check is not the index: `docs/tk400-tk401-read-and-wide-write-cost-2026-12-28.md` (TK-400).

## Jira, 1,000,000 issues (open), 1,000 people: NOT whole

`jira.jsonl.gz`, `jira-table.txt`. Exit 3 after 4,139 s: the writes stage was stopped by its memory limit of 13,000 MB
in "a big group gets a project", so that write has no figure.

- **Referee**: 12,488 right, 0 wrong, 304 not refereed; verdict 2, for the missing write.
- Reads, p50: check 7.7 ms; who can see an issue 10 to 15 ms; what a person can see 2.9 to 3.0 s as a bitmap, 3.5 to
  4.2 s as names; what a group can see 19 to 44 ms.
- Writes, p50: a new issue 317 ms in, 433 ms out. Made once: a person into a 16-member group 28.4 s, out 29.0 s
  (65,170 pairs, 4,156 / 4,498 statements, 225 / 227 MB extra).
- Build 1,429 s at a peak of 1,187 MB. A store open: 4.8 GB held, 9.7 GB peak, 93 s.

## Confluence, 600,800 pages, 5% restricted: NOT whole

`confluence-5.jsonl.gz`, `confluence-5-table.txt`. Exit 3 after 4,066 s: stopped by the same limit in "a big group gets
a space", so that write and "a page is restricted" have no time.

- **Referee**: total: 15025 right, 0 WRONG ALLOW, 0 WRONG DENY, 313 not refereed; INCOMPLETE, 16 gaps.
- Reads, p50: check 9.2 ms; who can see a page 11 to 18 ms; what a person can see 0.62 to 0.74 s as a bitmap (3.5 s for
  one heavy sample), 0.34 to 0.56 s as names; what a group can see 29 to 46 ms.
- Writes, p50: a new page 277 ms in, 207 ms out. Made once: a person into a 16-member group 36.8 s, out 27.3 s
  (21,814 pairs, 13,410 / 17,742 statements, 52 / 49 MB extra).
- Build 393 s at a peak of 677 MB. A store open: 4.4 GB held, 10.4 GB peak, 98 s.
