# TK-331: the gate-timing analysis scripts and a ledger snapshot

FROZEN 2026-12-28: copied out of the ignored scratch folder, never edited.

Provenance: scripts from `.scratch/tk331/`, written and run 2026-12-23 by an agent; the figures they produced are
in `docs/tk331-gate-tiers-plan-2026-12-23.md` (sections 1.1 and 3.1), which cites the old paths. `ledger.tsv` is
a snapshot of the gitignored `.gate-runs/ledger.tsv` of one laptop, taken 2026-12-28, so it may hold rows newer
than the plan read. Its columns are start time, duration, phase, status, tree id, counts and log name.

TK-331 is closed; this folder is where its scripts and timing data now live.

* `led.py`: per-phase durations and daily totals. `camp.py`, `more.py`, `red2.py` load `led.py`'s reader.
* `imp.py`: static import closure of the test modules (AST only).

`camp.py`, `more.py` and `red2.py` `exec` `.scratch/tk331/led.py`; `led.py` reads `.gate-runs/ledger.tsv`; `more.py`
and `red2.py` also read per-run logs under `.gate-runs/`, which are not saved. To rerun, change those paths.

Files are copied as they were, apart from line endings (LF). The scripts were not fixed or rerun;
hard-coded paths (`.scratch/...`, absolute repo paths) may be stale.
