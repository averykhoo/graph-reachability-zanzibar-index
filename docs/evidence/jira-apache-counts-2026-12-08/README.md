# Raw per-project issue counts from the public Apache Jira

FROZEN 2026-12-28: copied out of the ignored scratch folder, never edited.

Provenance: `.scratch/2026-12-08b/apache/`, fetched 2026-12-08 by an agent; the summary figures are in
`docs/jira-workload-distributions-2026-12-08.md` (which cites the old path). Not re-fetched (UNVERIFIED here).

* `counts.txt`: `KEY total created_last_365d`, one line per project (`NA` where the request failed).
* `keys.txt`: the project keys.
* `run.sh KEY`: prints one line of `counts.txt` through the public REST search API of `issues.apache.org`.
  Live counts will differ.

The downloaded project list (`projects.json`) was not kept.

Files are copied as they were, apart from line endings (LF). The scripts were not fixed or rerun;
hard-coded paths (`.scratch/...`, absolute repo paths) may be stale.
