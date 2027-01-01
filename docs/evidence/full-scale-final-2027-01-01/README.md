# Full-scale run of the three engines (TK-376), SQLite

ACTIVE-PLAN for TK-376: the run is complete and refereed; still to come are the two Confluence graph cells again after
TK-384.

Code under test: commit `da656ab`. 2027-01-01T01:08Z to 07:56Z on the cloud machine (4 cores, 16 GB), nothing heavy
beside it. All 12 cells ended with exit 0. `check.sh`: all eight lines ok (`check.txt`). Referee against
`tests/oracle.py`: 202,566 right, 0 wrong ALLOW, 0 wrong DENY, 2,375 not refereed (reasons in `referee.txt`: digests
of `expand`, and writes that were made once because they take over 2 s).

A restart of the container cut cell 9 (graph, Jira) at about 03:30Z. It ran again from nothing; its first records are
still in `R.jsonl.gz`, and the report and the referee leave them out.

Files: `summary.md` (every action with time and peak memory), `report.md` (all tables), `R.jsonl.gz` (records),
`V.jsonl.gz` and `referee.txt` (verdicts), `run.log.gz`, `list.txt`, `check.txt`.

## The figures in short (read from `R.jsonl.gz` and `summary.md`)

Median time. Answers: "sees" is a typical person's list of names by `lookup`; "who" is a typical page or task. Jira:
1,000,000 issues; team: 240,397 issues; Confluence: 600,800 pages with 50% or 5% of them restricted.

| site | engine | check | sees (answer size) | who | person joins 16 (team: small) group | big group in | big group out |
|---|---|---|---|---|---|---|---|
| Jira | set | 0.08 ms | 7.7 s (896,333) | 7.0 ms | 1.8 ms | 2.3 ms | 2.5 ms |
| Jira | roaring | 1.7 ms | 4.9 s | 7.9 ms | 7.8 ms | 8.0 ms | 7.1 ms |
| Jira | graph | 0.47 ms | 4.6 s | 6.4 ms | 32 s | 3,005 s | 3,661 s |
| team | set | 0.10 ms | 37 ms (5,482) | 2.7 ms | 2.0 ms | 2.4 ms | 2.5 ms |
| team | roaring | 1.4 ms | 35 ms | 2.7 ms | 7.3 ms | 7.5 ms | 7.2 ms |
| team | graph | 0.47 ms | 32 ms | 1.3 ms | 1.3 s | 58 s | 71 s |
| Confluence 50% | set | 0.14 ms | 6.9 s (23,914) | 6.7 ms | 2.1 ms | 2.4 ms | 2.6 ms |
| Confluence 50% | roaring | 2.9 ms | 307 ms (26,016) | 4.7 ms | 7.7 ms | 7.8 ms | 7.0 ms |
| Confluence 50% | graph | 0.46 ms | 169 ms (26,016) | 1.5 ms | 19 s | 245 s | 219 s |
| Confluence 5% | set | 0.20 ms | 6.3 s (94,417) | 8.4 ms | 2.4 ms | 2.7 ms | 2.7 ms |
| Confluence 5% | roaring | 3.3 ms | 1.4 s (97,720) | 7.1 ms | 7.6 ms | 7.5 ms | 6.8 ms |
| Confluence 5% | graph | 0.48 ms | 502 ms (97,720) | 1.7 ms | 25 s | 793 s | 781 s |

The set engine's `lookup_bitmap` with names is much faster than its `lookup` on Confluence: 132 ms and 530 ms.

Other writes, in / out:

| site | engine | one new issue or page | a page restricted (31,997 pages under it at 50%; 43,993 at 5%) |
|---|---|---|---|
| Jira | set, roaring, graph | 5 / 6, 22 / 20, 301 / 442 ms (graph: 147 of 200 in the time box) | - |
| team | set, roaring, graph | 5 / 6, 21 / 20, 193 / 162 ms | - |
| Confluence 50% | set, roaring, graph | 10 / 12, 329 / 314, 150 / 134 ms | 8 / 8 ms, 136 / 141 ms, 12.3 / 12.4 s |
| Confluence 5% | set, roaring, graph | 11 / 13, 420 / 415, 164 / 146 ms | 9 / 10 ms, 209 / 211 ms, 128 / 136 s |

Memory (MB) of the process, database file (MB), and build of the index from the tuples. "Most added": the largest extra
of any row of `summary.md`: many reads in one process, or one wide write.

| site | set: held, most added, file | roaring: held, most added, file, build | graph: held, most added, file, build |
|---|---|---|---|
| Jira | 4,528, 487, 374 | 77, 500, 809, 102 s | 4,465, 1,076, 4,830, 1,816 s |
| team | 1,093, 27, 87 | 76, 21, 182, 19 s | 1,079, 433, 1,017, 218 s |
| Confluence 50% | 4,153, 295, 456 | 78, 45, 894, 113 s | 4,084, 205, 1,848, 520 s |
| Confluence 5% | 4,117, 495, 454 | 77, 106, 907, 118 s | 4,053, 360, 1,874, 510 s |

The memory the graph cells hold is the set engine that `Store` loads beside the index (TK-410), not the index.

## A bigger SQLite cache does not help (from 08:05Z)

The four graph cells again with `--sqlite-cache-mb 1024` in the place of SQLite's 2 MB; all ended with exit 0, referee
55,762 right, 0 wrong (`cache-referee.txt`, `cache-R.jsonl.gz`, `cache-run.log.gz`).

| | 2 MB | 1 GB |
|---|---|---|
| check, Jira / Confluence 5% | 0.47 / 0.48 ms | 0.54 / 0.47 ms |
| sees, typical, names: Jira / Confluence 50% / 5% | 4.57 s / 169 / 502 ms | 4.30 s / 155 / 496 ms |
| one new issue / page: Jira / Confluence 5% | 301 / 164 ms | 312 / 169 ms |
| person joins 16: Jira / Confluence 50% / 5% | 32.4 / 19.0 / 25.4 s | 34.4 / 17.8 / 24.9 s |
| a big group gets a project, team | 58.2 s | 59.1 s |
| build: Jira / team / Confluence 50% / 5% | 1,816 / 218 / 520 / 510 s | 1,653 / 209 / 497 / 456 s |
| peak memory of the build, Jira | 1,186 MB | 2,244 MB |

Differences of writes and reads are within what two runs differ by; builds are 4 to 11% faster for about 1 GB more
memory. The time is computation, not disk. The widest writes of Jira and of both Confluence sites, and the page
restriction at 5%, were cut at 60 s on purpose, so nothing is known of the cache there.

## What this run does not say

* Nothing of an organization's lookup on Confluence (TK-384, not merged, not in this run).
* SQLite only. No whole `check_invariants` of the built stores was run here (asked for under DEC-47).
* The times of actions over 2 s are of one call each.
