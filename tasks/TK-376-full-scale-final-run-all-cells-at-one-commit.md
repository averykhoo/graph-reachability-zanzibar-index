---
type: Task
id: TK-376
title: 'Full-scale final run: all cells at one commit'
brief: Row M3 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: [TK-374, TK-375, TK-373, TK-357, TK-349, TK-356, TK-384]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
---

The final run, all cells at one commit; the tables; the verdict; this doc frozen.

Row M3 of docs/tk334-breakdown-2026-12-26.md (size M, about 30 machine hours (REASONED)).

## Files
`benchmarks/results/`, `docs/tk334-full-scale-benchmark-2026-12-25.md`

## Acceptance
every cell has a column, none "not built", no WRONG, the oracle agrees, no figure marked as taken on a busy machine

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Owner asked 2026-12-26: "Do you really need 30 hours". Answer: no. REASONED from S/breakdown/run.md: a set-engine or graph cell opens the in-memory set engine in about 20 separate processes at about 2.5 min each, about 50 min per cell of pure reloading; over 12 such cells that is about 10 of the 30 hours. To do before the final run: share one load between the actions (a fork after the load, or several actions per process) where the figures stay true, and cut idle waits and measuring windows to what the spread needs. The independent check of the memory stage was asked whether a shared load spoils the peak figures. Aim, not measured: 10 to 15 hours for all cells.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "I think we don't need tiny error bars on a few minutes per task, running it once or twice is enough to confirm it's slower than a second or two / Once the data is loaded into one engine you can probably just read the tuples from there? But yes data loading shouldn't be a large part of it, and anyway if it's generated isn't that fast and deterministic maybe given a seed". (The slash marks a paragraph break.)
  Rule from it: an action that takes over about 2 seconds is run once or twice, and the report prints how many runs; repeats and percentiles are for fast actions only. The store is generated and loaded once per site and database, and one in-memory load serves all actions of a cell.
- 2026-12-26a (claude-code/cloud): The final run ends with the four commands of docs/tk362-oracle-referee-2026-12-27.md, all from one commit and with an absolute path for the records: the runner, its --list (all 12 cells must say finished), report-full (must exit 0) and the referee. Figures go out with the referee exit code: 0 as refereed, 3 with the parts cut by time beside them, 1 or 2 not as refereed.
- 2026-12-26a (claude-code/cloud): 2026-12-28, DEC-47: one whole check (check_invariants, or check_residue_hygiene where that is too slow) on each built store; optional PostgreSQL cells record log bytes per write under steady writes, no forced checkpoint; the check figure of kill rule 4 is measured again after TK-380.
- 2026-12-26a (claude-code/cloud): Full run started 2027-01-01 on da656ab (gate green), without TK-384: /var/tmp/final in the cloud container, log run.log, started by docs/evidence/final-run-rehearsal-2026-12-31/start.sh from the checkout /var/tmp/final-checkout. The same command resumes it; when it has ended run check.sh there, then commit the records as evidence. The organization lookup is not in it: run the Confluence graph cells again after TK-384.
- 2026-12-26a (claude-code/cloud): The full run was cut at cell 9 (graph, Jira) by a restart of the container and resumed 2027-01-01T03:31Z; cells 1 to 8 had ended with exit 0. Safety copy of their records, not checked by the referee yet: docs/evidence/full-scale-final-2027-01-01/. Next: when run.log says runner rc=0, run check.sh and replace the copy.
- 2026-12-26a (claude-code/cloud): The full run has ended on da656ab: 12 of 12 cells with exit 0, check.sh ok on all eight lines, referee 202,566 right and 0 wrong. Tables and records: docs/evidence/full-scale-final-2027-01-01/ (README.md, summary.md). Open: the cache extra (/var/tmp/final/cache.log, graph cells with a 1 GB SQLite cache), the two Confluence graph cells again after TK-384, and the whole check of each built store that DEC-47 asked for, which this run did not do.
- 2026-12-26a (claude-code/cloud): The cache extra has ended: the four graph cells with a 1 GB SQLite cache, exit 0, referee 55,762 right and 0 wrong. No gain in reads or writes, builds 4 to 11% faster for about 1 GB more memory; the time is computation, not disk. Widest writes were cut at 60 s on purpose. Evidence: docs/evidence/full-scale-final-2027-01-01/README.md. Next action: finish TK-384 (BTN-1), then the two Confluence graph cells again.
