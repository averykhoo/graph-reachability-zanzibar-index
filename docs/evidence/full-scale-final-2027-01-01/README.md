# Full-scale run of the three engines (TK-376), SQLite

ACTIVE-PLAN for TK-376, until the run has ended and its report is here.

Code under test: commit `da656ab`. Started 2027-01-01T01:08Z on the cloud machine (4 cores, 16 GB).

`records-partial.jsonl.gz` is a safety copy taken at 03:31Z: cells 1 to 8 of 12 (set and bitmap engine, all four
sites) ended with exit 0. It also holds the first records of cell 9 (graph, Jira), which a restart of the
container cut; that cell starts again from nothing. The copy is not checked by the referee yet and is no result.

Resume: `docs/evidence/final-run-rehearsal-2026-12-31/start.sh` with the same arguments; then `check.sh` beside it.
