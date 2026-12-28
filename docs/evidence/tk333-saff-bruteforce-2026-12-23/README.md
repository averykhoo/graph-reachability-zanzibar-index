# TK-333: oracle brute force of the affected-subject rule (design 6.3)

FROZEN 2026-12-28: copied out of the ignored scratch folder, never edited.

Provenance: `.scratch/wt-tk332/.scratch/probe-recheck/`, 2026-12-23, run by the "probe-recheck" verifier (an
agent); its report is in `../tk332-333-agent-reports-2026-12-23.md`. Not rerun at copy time (UNVERIFIED here).
The probe it checked is `benchmarks/bitmap_lookup_probe.py`, then on a branch.

TK-333 is closed; this folder is where its brute force now lives.

* `brute.py N`: N random writes per world (confluence, jira); truth is `tests/oracle.py`; checks that every
  subject whose answer changes is in the affected set, with three break controls.
* `run.sh` ran it at N=400; `run2.sh` derives `brute2.py` from it by `sed` (densities .08/.15/.85/.93, no break
  controls) and ran N=1500.
* `brute.txt`, `brute2.txt`: the two logs (renamed from `.log`, which is gitignored).

Clean runs: 0 violations and 0 differences from the design table. Over-approximation (`over` = affected-set
members whose answer did not change):

| run | writes | world | changed | over |
|---|---|---|---|---|
| brute | 400 | confluence | 61 | 932 |
| brute | 400 | jira | 78 | 1289 |
| brute2 | 1500 | confluence | 30 | 3465 |
| brute2 | 1500 | jira | 144 | 4603 |

`run.sh` also calls `extra.py` (not saved) and the probe benchmark itself.

Files are copied as they were, apart from line endings (LF). The scripts were not fixed or rerun;
hard-coded paths (`.scratch/...`, absolute repo paths) may be stale.
