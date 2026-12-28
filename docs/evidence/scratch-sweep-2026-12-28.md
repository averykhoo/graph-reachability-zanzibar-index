# Sweep of the ignored scratch folder, 2026-12-28

FROZEN 2026-12-28: a record of what was kept; never edited.

`.scratch/` of one laptop was audited on 2026-12-28 so that it can be cleared after this commit. Tracked docs and
rows that cite a `.scratch/` path from before that date may then point at files that are gone; their conclusions
are in the citing docs. Frozen docs were not edited to fix the citations.

## Saved

| what | from (under `.scratch/` unless noted) | to (under `docs/` unless noted) |
|---|---|---|
| TK-340 reproduction | `tk339/vb2/p6_head.py`, `p5_new.py` | `evidence/tk340-raise-repro-2026-12-23/` |
| TK-339 reports and fuzzers | `tk339/` | `evidence/tk339-verification-2026-12-23/` |
| TK-43 README draft | `s25a/tk43-drafts.md` | `tk43-readme-todo-drafts-2026-11-25.md` |
| Apache Jira issue counts | `2026-12-08b/apache/` | `evidence/jira-apache-counts-2026-12-08/` |
| gate timing scripts, ledger snapshot | `tk331/`; repo-root `.gate-runs/ledger.tsv` | `evidence/tk331-gate-tiers-2026-12-23/` |
| affected-subject brute force | `wt-tk332/.scratch/probe-recheck/` | `evidence/tk333-saff-bruteforce-2026-12-23/` |
| recursion fuzzer | `2026-12-08b/v1probe/probe_rec.py` | `evidence/tk312-recursion-fuzzer-2026-12-08/` |
| tenant distribution check | `wt-tk325/.scratch/vt/dist.py` | `evidence/tk325-distribution-check-2026-12-23/` |
| five open test and coverage gaps | the audit's findings | `latent-gaps.md` |

## Outcome by class

* SALVAGE: the rows above.
* SUPERSEDED: reports, notes and build drafts whose conclusions are in tracked docs, rows or tests.
* DERIVABLE: most of the bytes (databases, logs, caches, backups, tree copies).
* UNCLEAR: one interrupted fuzz run of TK-332 (`tk332/verdict/`), with a header line and no result; a later check of
  that engine ran its own fuzz (`evidence/tk332-check-2026-12-23/`).

The audit read many logs and edit scripts by name, producer and hash only, not line by line.
