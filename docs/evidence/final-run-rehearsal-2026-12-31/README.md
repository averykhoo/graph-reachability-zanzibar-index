# Rehearsal of the final full-size benchmark (TK-334)

FROZEN 2026-12-31. A rehearsal at scale 0.01 on a shared 4-core machine: its times are not results. Records are in
`/var/tmp/rehearse2-*` (not tracked). Labels: RUN (this rehearsal), READ (code or another doc), REASONED (estimate).

**Correction, 2026-12-31.** The eight damaged `.gz` files named under "Fixed" are repaired: each is now the original
`gzip -9` bytes of its raw file (that output with every CR LF turned into LF equals the damaged blob, and the
decompressed CRC and length equal the trailer). Sources: `/var/tmp/m2/*.jsonl`, and for `jira.jsonl.gz` a copy in the
session scratchpad. `/var/tmp/m2` need not be kept for them.

**Added 2026-12-31, after an independent check of the tools: use `start.sh` and `check.sh` here, not the commands
below.** The check found no way for a wrong answer to pass, but three for an incomplete run to look complete:

* the start command below loses the runner's exit code, and a resume with `>` erases the log;
* a cut write that only the Detail tables show ("one new issue", "a page is restricted") passes the exit codes and the
  grep below;
* `--list` exits 0 for a cell that a time limit ended (`exit 3` on its line).

```bash
bash docs/evidence/final-run-rehearsal-2026-12-31/start.sh /root/.venvs/zanzibar/bin/python /var/tmp/final
bash docs/evidence/final-run-rehearsal-2026-12-31/check.sh /root/.venvs/zanzibar/bin/python /var/tmp/final
```

"slow: n=1, stopped early" in the summary means that a call over 2 s was not repeated, not that it was cut.

## Verdict

GO, from a checkout that nobody edits during the run, detached from the shell, on a machine with no other heavy work,
after `wt/rehearse2` is merged. The conditions are under "Before the run".

## What ran (RUN)

* 07f91d2: the 12 cells at `--scale 0.01`, then `--list`, `report-full`, the referee. All 12 ended with exit 0 (one
  after the planned kill below). Referee exit 0: 195,773 right, 0 wrong ALLOW, 0 wrong DENY, 1,915 not refereed
  (`expand` keeps a digest; writes that a slow call made once).
* 83f4e84 (the tool fixes in): all of it again, `--list` exit 0 with 12 finished, referee 184,212 right, 0 wrong, and
  the grep under "After the run" printed nothing. Then the extra measurement with `--wide-call-cap 1` and
  `--sqlite-cache-mb 1024` on `jira graph`: the wide write was cut, rolled back, the store reopened, and the records say
  `cache_size -1048576`. The commit after it changes only the report's summary table.
* Every cell recorded check, "what can X see", "who can see Y", add one tuple, remove one tuple, and the wide group
  write in and out, each with a time and a peak memory. No number was missing.
* Slow paths, forced with `--slow-s 0.03 --wide-again-s 1` (jira and confluence-5 graph): memory "from the timed call"
  and single slow calls work; referee exit 0, report exit 0.

## Resume (RUN)

The cell process of `jira graph` was ended with SIGKILL in its writes stage. Its stage process died with it; its
directory under `--dbdir` stayed; the runner went on with the next cells. The same command again skipped 11 cells and
said `again: run ... started and did not end`, removed that directory and ran the cell whole. The referee called the
killed run's gaps "of a run that a later run of the cell replaces" and did not count them.

## Disk short (READ, `benchmarks/full_scale_run.py::room`, `benchmarks/full_scale.py::Cell.breach`)

* Before a cell: it is not run (`NOT RUN, no room`, exit 2) unless `NEEDS` x scale is free. Graph: 25,000 MB of disk
  and 12,000 MB of memory at full size; set 8,000 MB, roaring 10,000 MB.
* During a cell: under 10,000 MB free the stage is killed and recorded (`stopped ... free disk`). That is not a time
  limit, so the next run of the same command does the whole cell again.
* Database growth in the wide writes is megabytes and their WAL stayed at 26 MB (RUN, jira 0.05, 4.77 M pairs).
  VACUUM took 1.9 x the database on top (same run).

## Sabotage (RUN, copies of the `team graph` records)

| planted | referee | said |
|---|---|---|
| nothing | 0 | 10,660 right |
| one check answer turned | 1 | WRONG DENY, check |
| one bit of a wide write's answers turned | 1 | WRONG DENY, write, after |
| one sampled "who can see" name turned | 1 | WRONG DENY |
| the wide write's records removed | 2 | no answers of the write, and no reason |
| the "who can see" records removed | 2 | records the stages wrote are not here |
| the samples removed | 2 | no sample |
| every `mem` record removed | **0** | nothing: the referee does not judge memory |
| a whole cell's records removed | **0** | nothing: only `--list` knows the 12 cells |
| the record file absent | 1 before the fix (a traceback), 2 after | |

So the run is complete only if `--list` exits 0 AND the report's summary passes the grep under "After the run".

## Fixed on `wt/rehearse2`

* `.gitattributes`: `docs/evidence/** text eol=lf` made git drop CRs from `.gz` files. Eight committed record files do
  not decompress: `m1-roaring-trials`, `m1-second-trials`, `m1-set-trials`, `m2-confluence-graph-trial` (two),
  `m2-graph-trials-2026-12-28` (`confluence-50`, `jira`), `m2-graph-trials-2026-12-29` (`records`). Their originals
  look to be the `*.jsonl` files in `/var/tmp/m2` (same beginnings for set, roaring, rehearsal, graph4; the others
  not checked). **Keep those until the evidence is committed again.** `*.gz binary`;
  `tests/test_tk334_evidence_binary.py`.
* `--list` exits 1 unless every listed cell is finished without a failed check (it always exited 0).
* The runner removes what a cell ended by a signal left (only a cell it killed itself was cleaned after).
* A record file that is not there: the referee exits 2 (was 1, "wrong answer"); `report-full` exits 2 (was 0, an
  empty report).
* `--sqlite-cache-mb` for the extra measurement; the report says when it was set.
* The summary table says "taken from the timed call" on a wide write's memory too.

Seen and left: `graph_form` in `oracle_referee.ASKED` and `built.get('form')` in the report read a field nobody writes
any more (harmless). Nothing in `benchmarks/` reads the removed change log, its settings or the old row tables (grep,
and every `zanzibar`/`benchmarks`/`tests` import resolves).

Labels that need care in the tables: "add ONE tuple, expensive" IS the wide group write; the page restriction of
Confluence (4 tuples) is in the Detail tables only; `p50` of a call over 2 s is `n=1`; in jira the NAMES of a slow "what
can X see" are not refereed (the form that samples them is not asked, referee says "cut by time").

## Before the run

1. Merge, and make a checkout of that commit that no session edits: an edit under `src/` or `benchmarks/` changes the
   cell signature, finished cells run again, and a running cell imports the changed code.
2. The machine to itself. The runner refuses when others use over 0.5 cores (it waits `--busy-wait`, then STOPS the
   whole run), and a graph cell needs 12,000 of the 16,000 MB.
3. Disk: **free some first.** 27.9 GB were free at the start of the rehearsal and 23.3 GB at its end (other work on the
   machine; the session scratchpad grew from 13 to 17 GB). A graph cell needs 25,000 MB to start, and the four seeds
   take about 1,450 MB of it, so under 26,500 MB free before the run the graph cells are refused; at 27.9 GB the margin
   was 1.4 GB, and 2 GB over the 10 GB floor during jira's VACUUM. Aim for 32 GB free. Candidates:
   `/var/tmp/m2/db/seeds` (3.9 GB, rebuilt on demand), the session scratchpad (17 GB of other agents' files). The
   run reuses NOTHING old: a seed's key holds the code, so `/var/tmp/confl_full`, `/var/tmp/tk367full`,
   `/var/tmp/m2` and `/var/tmp/bulkspike_data` are not read.
4. Start it detached with `setsid`: the runner handles SIGHUP by stopping (it overrides `nohup`), and it runs longer
   than a tool call may (2 h).

## Commands

```bash
cd <checkout of the merged commit>; export PYTHONPATH=$PWD:$PWD/src
P=/root/.venvs/zanzibar/bin/python; F=/var/tmp/final; mkdir -p $F
setsid nohup $P -m benchmarks.full_scale_run --out $F/R.jsonl --dbdir $F/db --wide-call-cap 7200 --busy-wait 3600 > $F/run.log 2>&1 < /dev/null &
# the same command again resumes; when it has ended:
$P -m benchmarks.full_scale_run --out $F/R.jsonl --dbdir $F/db --wide-call-cap 7200 --list
$P -m benchmarks.atlassian_scale_bench --mode report-full --out $F/R.jsonl > $F/report.md
$P -m benchmarks.oracle_referee $F/R.jsonl --out $F/V.jsonl > $F/referee.log
```

Each must exit 0 (the runner: 3 means a time limit ended a stage; read `run.log`).

**A wide write cut at its cap is NOT seen by any exit code** (RUN): the cell exits 0, `--list` calls it finished, the
referee says "not refereed". Only the grep below shows it. To make such a cell again: `--only '<cell>' --again` with a
larger `--wide-call-cap`, into a new `--out` so that the two do not mix.

## After the run

```bash
sed -n '/^## Summary/,/^## Detail/p' $F/report.md | grep -E 'no record|no figure|not measured|not run|not built|at least|cut at'
```

Nothing should come out. Commit the records as `.gz` with a `gzip -t` of the committed blob.

## Plan

Order is the runner's. Hours and RAM from the trials of 28 and 29 December (older code, shared machine; READ), with the
graph index's wide writes scaled to the times measured without the change log (tk404 step 5; REASONED). Disk is the
database of the cell; the seed of a site (0.1 to 0.5 GB) stays.

| cells, in order | hours | peak RAM | database |
|---|---|---|---|
| 1 jira set (makes the jira seed) | 0.35 | 9.7 GB | 0.4 GB |
| 2 team set | 0.1 | 2.3 GB | 0.1 GB |
| 3 confluence-50 set | 0.55 | 10.3 GB | 0.5 GB |
| 4 confluence-5 set | 0.6 | 10.4 GB | 0.5 GB |
| 5 jira roaring | 0.15 | 0.6 GB | 0.8 GB |
| 6 team roaring | 0.05 | 0.2 GB | 0.2 GB |
| 7 confluence-50 roaring | 0.2 | 0.3 GB | 0.9 GB |
| 8 confluence-5 roaring | 0.2 | 0.3 GB | 0.9 GB |
| 9 jira graph | 2.3 (2 to 4) | 5 to 10 GB | 4.8 GB, plus 9 GB during VACUUM |
| 10 team graph | 0.35 | 2.3 GB | 1.4 GB |
| 11 confluence-50 graph | 1.0 | 4.4 to 10.3 GB | 2.5 GB |
| 12 confluence-5 graph | 1.0 | 4.4 to 10.4 GB | 1.9 GB |
| all | about 7; allow 12 | | |

Referee: about half a minute a cell plus building each world, under half an hour in all (REASONED). A stop or a
restart of the machine loses at most the cell that was running.

## The extra measurement: graph reads with a larger page cache

SQLite's default is 2 MB a connection. Same commit, same `--dbdir` (the seeds are used again), records of its OWN,
since a report takes the last run of a cell. The wide writes are cut at 60 s so that hours are not spent again; "no figure:
cut at 60 s" for them is expected (exit 0 all the same).

```bash
$P -m benchmarks.full_scale_run --out $F/cache.jsonl --dbdir $F/db --wide-call-cap 60 \
  --only 'jira graph' --only 'team graph' --only 'confluence-50 graph' --only 'confluence-5 graph' \
  -- --sqlite-cache-mb 1024
```

About 2 hours for the four (REASONED: jira's build is 25 minutes of it). Run it AFTER the final run has ended.
