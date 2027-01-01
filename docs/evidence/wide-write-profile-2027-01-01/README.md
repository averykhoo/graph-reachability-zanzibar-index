# Where the time of a very wide write goes, and why Jira costs more than Confluence

ACTIVE-PLAN for TK-411 (2027-01-01).

Measured on the reduced sites (scale 0.05) with the code of `da656ab`, SQLite: a group of 278 people gets the largest
project or space. `docs/evidence/tk403-small-speedups-2026-12-31/run.py` with py-spy (`runs.txt`), `split.py`
(`split.txt`), `pairs.py` (`pairs.txt`). One profiled run each, side by side: shares are good to a few points, the
seconds are not for quoting (the profiler and the second run slow them).

## Pairs written (measured)

| | tickets or pages | objects whose people changed | pairs | which relations |
|---|---|---|---|---|
| Jira | 6,368 | all | 4.77 M | `can_edit`, `edit_grantee`, `level_member.1`: about 1.56 M each |
| Confluence, 5% restricted | 5,951 | 2,865 pages | 0.59 M | `can_view` only |

So per object of the target Jira writes about 750 pairs and Confluence about 98. Confluence pages under a restricted
page gain nothing. At full size the time per pair is about the same (reasoned: pairs from the earlier scale series,
seconds from the full run): Jira 3,005 s over about 64 M; Confluence 5% 793 s over about 16 M; Confluence 50% 245 s
over about 3.6 M (47, 50 and 69 microseconds).

## Share of the time (measured, each sample counted once)

| | Jira | Confluence |
|---|---|---|
| a Python object per pair: make, look up, change | 36.5% | 31.7% |
| put changed pairs into the sets, one at a time | 16.9% | 12.4% |
| SQLAlchemy and node objects | 13.2% | 18.9% |
| pass the changes on to the next rule | 7.8% | 6.7% |
| gather operands, write results | 6.5% | 15.8% |
| pack and unpack: zlib bit strings / roaring sets | 6.4% / 2.6% | 0.9% / 0.9% |
| node upkeep | 4.6% | 6.5% |
| SQLite | 4.2% | 2.8% |
| work out the rules | 1.1% | 3.4% |

## The least it could cost (measured)

Every changed row unpacked (old and new) and packed once, in Python, no SQL: Jira 19,381 + 25,544 rows in 1.5 s,
Confluence 2,889 + 3,395 rows in 0.13 s. That is about 1% of the write. It leaves out working out the new sets, SQL and
the node rows, so it is a floor and not a forecast.

## The profiling steps, to run it again

1. Needs the reduced sites (`*.sqlite`, `*.plan.json`), which were in `/var/tmp/bulkspike_data` of the cloud
   container and are not in git; `docs/evidence/tk403-bulk-write-2026-12-30/` holds the scripts they came from. Every
   script here works on a copy.
2. `pip download py-spy` into an empty directory and unpack it (it is not a dependency); `export PYSPY=<its binary>`.
3. `PYTHONPATH=<checkout>:<checkout>/src python docs/evidence/tk403-small-speedups-2026-12-31/run.py jira0.05 'a big
   group gets a project' --halves 1 --keep prof --spy OUT`, and the same for `confluence0.05-r0.05 'a big group gets a
   space'`. 250 samples a second. It prints seconds, statements and a timer per phase, and keeps the changed copy.
4. `split.py OUT.insert`: each sample goes to one group, by the innermost frame that names one.
5. `pairs.py BEFORE AFTER`: pairs per relation, and the time to unpack and pack each changed row once.
6. `grants.py`: the next section.

## A grant of more than view on Confluence (measured, `grants.txt`, other work on the machine)

The benchmark gives the big group `perm_view` only. Giving it three more of the space permissions in turn, on the same
reduced site: view 0.58 M pairs and 24 CPU s; add page 0.58 M and 23 s; add restrictions 1.25 M and 37 s; delete
restrictions 0.63 M and 26 s. All four: 3.05 M pairs (5.2 times view alone), 109 s (4.6 times). Reasoned for full
size at 5% restricted: view and edit about 25 minutes, all four about an hour, against 13 minutes for view alone.
