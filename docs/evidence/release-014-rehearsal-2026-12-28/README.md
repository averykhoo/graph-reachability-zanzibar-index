# Release 0.1.4, rehearsed as a user (TK-344, TK-395)

**FROZEN 2026-12-28.** Run first-hand by a building agent on one Linux machine: Python 3.13,
SQLite, PostgreSQL 16.16 (`fsync=off`), a blank virtual environment for each version.

## The claims of the new user documentation

`claims.py` (under the 0.1.4 wheel), output in `claims.out`. It is the evidence for the WAL
figures, the three timeout bounds in `userdocs/how-to/postgresql.md`, and the check of a copy in
`userdocs/how-to/runtime-checks.md`. The lookup that "keeps changing" is made to by replacing
`WildcardIndex._position`. The sizes are one run on a small store, not a benchmark.
