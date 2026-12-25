# Evidence for docs/tk350-full-size-plan-2026-12-25.md

FROZEN 2026-12-25 (session 2026-12-23a): raw output and scripts of one measurement, at `b15243b`. Nothing here is imported by the package or the tests.

- `sb.py`, `sinks.py`: the streaming builder prototype of another agent of the same session (its report was in scratch only), copied unchanged so the runs can be repeated.
- `u_sink.py`, `run.py`, `gen.py`, `full.sh`: build a world and write it as rows updated in place (`c_out`, `c_in`). Results: `jo.json` (Jira open, full size),
  `cf.json` (Confluence, full size), `jt.json` (team tenant), `j1.json` (Jira open, one tenth). Jira scoped was not run.
- `pgload.py`, `pg.sh`, `wr.py`: load the Jira open file into PostgreSQL 16, size it, then routine writes, a check and both lookups. Output: `wr-pg.log`
  (first half with full page writes on and a checkpoint before each write, second half with them off), `wr-sqlite.log`.
  The line "server cpu s" in `wr-pg.log` reads the wrong process and means nothing. The SQLite `log_bytes` is the size of the WAL file, which is reused, so only its first line means anything.
- `remap.py`, `remap-j1.json`: the same out rows of 40 people numbered object by object instead of relation by relation, with and without deflating the bit string.
- The scripts carry scratch paths of the machine they ran on (`py.sh`, `pg.sh`, `full.sh`); set them before a rerun. A full-size run needs about 380 CPU seconds, 640 MB of memory and 2 GB of disk.
